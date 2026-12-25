"""Pure-memory read-only ZIP/CBZ archive engine with ZipCrypto & WinZip AES decryption.

Design invariants:
- Never extract archive entries to disk; read single entries on demand and close file
  handles immediately so Windows never locks the underlying archive file.
- Cache only immutable directory indices (bounded LRU, invalidated by mtime_ns + size).
- Support both traditional ZipCrypto and WinZip AE-1/AE-2 AES-128/192/256 using only
  the Python standard library and the existing ``cryptography`` dependency.
- Enforce Zip Slip path validation, Zip Bomb per-entry byte caps, and protected data_home
  isolation.
"""
from __future__ import annotations

import bz2
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import hmac
import json
import lzma
import mimetypes
import os
import struct
import tempfile
import threading
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from . import runtime

# Ensure modern comic image formats have explicit MIME mappings on all Python versions.
mimetypes.add_type('image/avif', '.avif')
mimetypes.add_type('image/webp', '.webp')

ARCHIVE_EXTENSIONS = frozenset({'zip', 'cbz'})
VIRTUAL_PATH_SEP = '::'
WINZIP_AES_COMPRESS_TYPE = 99
WINZIP_AES_EXTRA_ID = 0x9901
MAX_CACHED_ARCHIVES = 32
MAX_ENTRY_BYTES = 80 * 1024 * 1024  # 80 MiB per entry Zip Bomb guard
ARCHIVE_READONLY_ERROR = '压缩包内为只读视图，不支持此操作'

_AES_STRENGTH_SPEC: dict[int, tuple[int, int]] = {
    1: (16, 8),   # AES-128: 16-byte key, 8-byte salt
    2: (24, 12),  # AES-192: 24-byte key, 12-byte salt
    3: (32, 16),  # AES-256: 32-byte key, 16-byte salt
}

_IMAGE_MIME_BY_EXT: dict[str, str] = {
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.png': 'image/png',
    '.gif': 'image/gif',
    '.bmp': 'image/bmp',
    '.webp': 'image/webp',
    '.avif': 'image/avif',
    '.tiff': 'image/tiff',
    '.tif': 'image/tiff',
}

_LOCAL_HEADER_STRUCT = struct.Struct('<4sHHHHHIIIHH')
_EXTRA_HEADER_STRUCT = struct.Struct('<HH')
_AES_EXTRA_STRUCT = struct.Struct('<H2sBH')
_LE_COUNTER_STRUCT = struct.Struct('<Q8x')


class ArchiveError(Exception):
    """Base error for virtual archive operations."""


class InvalidArchivePathError(ArchiveError, ValueError):
    """Raised when a virtual archive inner path attempts traversal or uses invalid syntax."""


class ArchiveInvalidError(ArchiveError):
    """Raised when an archive file is corrupted or unsupported."""


class ArchiveEntryNotFoundError(ArchiveError, FileNotFoundError):
    """Raised when an inner archive entry or directory does not exist."""


class ArchivePasswordRequiredError(ArchiveError):
    """Raised when an encrypted archive has not been unlocked."""


class ArchiveWrongPasswordError(ArchiveError):
    """Raised when the supplied password fails to decrypt an archive entry."""


class ArchiveEntryTooLargeError(ArchiveError):
    """Raised when an entry exceeds MAX_ENTRY_BYTES (Zip Bomb protection)."""


class ArchivePasswordStoreError(ArchiveError):
    """Raised when persisted password storage cannot be read or written safely."""


def is_archive_extension(name: str) -> bool:
    if not isinstance(name, str) or not name:
        return False
    base = name.rsplit(VIRTUAL_PATH_SEP, 1)[0] if VIRTUAL_PATH_SEP in name else name
    _, ext = os.path.splitext(base)
    return ext.lstrip('.').lower() in ARCHIVE_EXTENSIONS


def normalize_inner_path(inner: str) -> str:
    """Validate and normalize a virtual inner archive path to POSIX form without leading slash."""
    if not isinstance(inner, str):
        raise InvalidArchivePathError('无效的压缩包内部路径')
    if '\x00' in inner:
        raise InvalidArchivePathError('压缩包内部路径包含非法字符')
    cleaned = inner.replace('\\', '/').strip()
    if not cleaned:
        return ''
    if cleaned.startswith('/') or (len(cleaned) >= 2 and cleaned[1] == ':'):
        raise InvalidArchivePathError('压缩包内部路径不允许绝对路径')
    parts = [p for p in cleaned.split('/') if p != '']
    for part in parts:
        if part in ('.', '..'):
            raise InvalidArchivePathError('压缩包内部路径包含非法越界段')
    return '/'.join(parts)


def _normalize_zip_entry_name(raw_name: str) -> tuple[str, bool] | None:
    """Normalize a raw entry name from a ZIP central directory.

    Returns ``(normalized_inner_path, is_dir)`` or ``None`` if the entry should be ignored
    (Zip Slip attempt, ``__MACOSX``, or hidden dotfile/dotdir).
    """
    if not raw_name or '\x00' in raw_name:
        return None
    cleaned = raw_name.replace('\\', '/')
    is_dir = cleaned.endswith('/')
    if cleaned.startswith('/') or (len(cleaned) >= 2 and cleaned[1] == ':'):
        return None
    # Strip harmless leading "./" segments created by `zip -r out.zip .`
    while cleaned.startswith('./'):
        cleaned = cleaned[2:]
    cleaned = cleaned.rstrip('/')
    if not cleaned:
        return None
    parts = [p for p in cleaned.split('/') if p != '']
    if not parts:
        return None
    if parts[0] == '__MACOSX':
        return None
    for part in parts:
        if part in ('.', '..') or part.startswith('.'):
            return None
    return '/'.join(parts), is_dir


def _has_japanese_kana(text: str) -> bool:
    return any('\u3040' <= ch <= '\u30ff' for ch in text)


def decode_zip_filename(zinfo: zipfile.ZipInfo) -> str:
    """Decode ZIP entry filename with UTF-8 -> GBK -> CP932 fallback when UTF-8 flag is absent."""
    if zinfo.flag_bits & 0x800:
        return zinfo.filename
    try:
        raw_bytes = zinfo.filename.encode('cp437')
    except UnicodeEncodeError:
        return zinfo.filename
    try:
        return raw_bytes.decode('utf-8')
    except UnicodeDecodeError:
        pass

    # Common Simplified Chinese (GB2312) uses 0xA1-0xF7; Shift-JIS Kana uses 0x82-0x83 which
    # overlaps GBK's rare extension range. Prefer CP932 when bytes are not GB2312 and decode
    # to genuine Japanese Kana, otherwise keep UTF-8 -> GBK -> CP932 order.
    gbk_text: str | None = None
    cp932_text: str | None = None
    try:
        gbk_text = raw_bytes.decode('gbk')
    except UnicodeDecodeError:
        pass
    try:
        cp932_text = raw_bytes.decode('cp932')
    except UnicodeDecodeError:
        pass

    if gbk_text is not None and cp932_text is not None:
        try:
            raw_bytes.decode('gb2312')
            return gbk_text
        except UnicodeDecodeError:
            if _has_japanese_kana(cp932_text) and not _has_japanese_kana(gbk_text):
                return cp932_text
            return gbk_text
    if gbk_text is not None:
        return gbk_text
    if cp932_text is not None:
        return cp932_text
    return zinfo.filename


def split_virtual_path(path: str) -> tuple[str, str, bool]:
    """Split ``<archive>::<inner>`` into ``(archive_abs, inner_norm, is_virtual)``.

    If ``path`` contains ``::``, validates the inner path (raising ``InvalidArchivePathError``
    on traversal or NUL bytes) and returns the canonical archive path plus normalized inner path.
    If ``path`` has no ``::``, returns ``(path, '', False)``.
    """
    if not isinstance(path, str) or VIRTUAL_PATH_SEP not in path:
        return path, '', False
    left, right = path.split(VIRTUAL_PATH_SEP, 1)
    if not left.strip() or '\x00' in left:
        raise InvalidArchivePathError('无效的压缩包路径')
    archive_abs = os.path.abspath(left).replace('\\', '/')
    inner_norm = normalize_inner_path(right)
    return archive_abs, inner_norm, True


def is_virtual_archive_path(path: str) -> bool:
    return isinstance(path, str) and VIRTUAL_PATH_SEP in path


def is_archive_file(path: str) -> bool:
    if not isinstance(path, str) or not path or VIRTUAL_PATH_SEP in path or '\x00' in path:
        return False
    return is_archive_extension(path) and os.path.isfile(path)


def join_virtual_path(archive_path: str, inner_path: str = '') -> str:
    archive_abs = os.path.abspath(archive_path).replace('\\', '/')
    inner_norm = normalize_inner_path(inner_path) if inner_path else ''
    return f'{archive_abs}{VIRTUAL_PATH_SEP}{inner_norm}' if inner_norm else archive_abs


def parent_of_virtual_path(path: str) -> str:
    """Compute the logical parent directory for an archive or virtual inner path."""
    if not isinstance(path, str) or not path:
        return ''
    if VIRTUAL_PATH_SEP in path:
        archive_abs, inner_norm, _ = split_virtual_path(path)
        if not inner_norm:
            return os.path.dirname(archive_abs).replace('\\', '/')
        if '/' in inner_norm:
            return join_virtual_path(archive_abs, inner_norm.rsplit('/', 1)[0])
        return archive_abs
    return os.path.dirname(os.path.abspath(path)).replace('\\', '/')


def resolve_archive_navigation_path(raw_path: str) -> str:
    """Resolve legacy ``<virtual_path>/..`` back-navigation produced by older scripts."""
    if not isinstance(raw_path, str) or VIRTUAL_PATH_SEP not in raw_path:
        return raw_path
    stripped = raw_path.replace('\\', '/')
    if stripped.endswith('/..'):
        base = stripped[:-3]
        if VIRTUAL_PATH_SEP in base:
            return parent_of_virtual_path(base)
        return os.path.dirname(os.path.abspath(base)).replace('\\', '/')
    return raw_path


def parse_archive_path(path: str) -> tuple[str, str] | None:
    """Return ``(archive_abs, inner_norm)`` if ``path`` refers to an existing archive or virtual entry.

    Raises ``InvalidArchivePathError`` if ``path`` uses ``::`` with an invalid/traversing inner path.
    Returns ``None`` if ``path`` is not an existing ``.zip``/``.cbz`` file (or virtual path into one).
    """
    if not isinstance(path, str) or not path.strip() or '\x00' in path:
        return None
    if VIRTUAL_PATH_SEP in path:
        archive_abs, inner_norm, _ = split_virtual_path(path)
        if is_archive_file(archive_abs):
            return archive_abs, inner_norm
        return None
    if is_archive_extension(path):
        archive_abs = os.path.abspath(path).replace('\\', '/')
        if os.path.isfile(archive_abs):
            return archive_abs, ''
    return None


def guess_image_mimetype(filename: str) -> str:
    base = filename.rsplit(VIRTUAL_PATH_SEP, 1)[-1] if VIRTUAL_PATH_SEP in filename else filename
    _, ext = os.path.splitext(base)
    ext_lower = ext.lower()
    if ext_lower in _IMAGE_MIME_BY_EXT:
        return _IMAGE_MIME_BY_EXT[ext_lower]
    guessed, _ = mimetypes.guess_type(base)
    return guessed or 'application/octet-stream'


def _normalize_archive_key(archive_path: str) -> str:
    return os.path.normcase(os.path.abspath(archive_path))


def _zip_datetime_to_ts(dt: tuple[int, int, int, int, int, int], fallback: float) -> float:
    try:
        return time.mktime((dt[0], dt[1], dt[2], dt[3], dt[4], dt[5], 0, 0, -1))
    except (ValueError, OverflowError, OSError):
        return fallback


def _parse_aes_extra(extra: bytes) -> tuple[int, int, int] | None:
    """Extract ``(ae_version, aes_strength, actual_compress_type)`` from ZIP extra field 0x9901."""
    pos = 0
    end = len(extra)
    while pos + 4 <= end:
        header_id, data_size = _EXTRA_HEADER_STRUCT.unpack_from(extra, pos)
        pos += 4
        if pos + data_size > end:
            break
        if header_id == WINZIP_AES_EXTRA_ID and data_size >= 7:
            ae_version, vendor_id, aes_strength, actual_compress = _AES_EXTRA_STRUCT.unpack_from(extra, pos)
            if vendor_id == b'AE' and ae_version in (1, 2) and aes_strength in _AES_STRENGTH_SPEC:
                return ae_version, aes_strength, actual_compress
        pos += data_size
    return None


def _xor_bytes(data: bytes, keystream: bytes) -> bytes:
    n = len(data)
    if n == 0:
        return b''
    return (
        int.from_bytes(data, 'little') ^ int.from_bytes(keystream[:n], 'little')
    ).to_bytes(n, 'little')


def _decompress_bounded(raw: bytes, compress_type: int, max_bytes: int) -> bytes:
    """Decompress decrypted payload while enforcing ``max_bytes`` Zip Bomb ceiling."""
    if compress_type == zipfile.ZIP_STORED:
        if len(raw) > max_bytes:
            raise ArchiveEntryTooLargeError(f'压缩包条目超过大小上限 ({max_bytes} bytes)')
        return raw

    if compress_type == zipfile.ZIP_DEFLATED:
        decomp = zlib.decompressobj(-zlib.MAX_WBITS)
        out = decomp.decompress(raw, max_bytes + 1)
        if len(out) > max_bytes or decomp.unconsumed_tail:
            raise ArchiveEntryTooLargeError(f'压缩包条目超过大小上限 ({max_bytes} bytes)')
        tail = decomp.flush(max_bytes - len(out) + 1)
        if len(out) + len(tail) > max_bytes:
            raise ArchiveEntryTooLargeError(f'压缩包条目超过大小上限 ({max_bytes} bytes)')
        return out + tail

    if compress_type == zipfile.ZIP_BZIP2:
        decomp = bz2.BZ2Decompressor()
        out = decomp.decompress(raw, max_length=max_bytes + 1)
        if len(out) > max_bytes or not decomp.eof:
            raise ArchiveEntryTooLargeError(f'压缩包条目超过大小上限 ({max_bytes} bytes)')
        return out

    if compress_type == zipfile.ZIP_LZMA:
        if len(raw) < 4:
            raise ArchiveInvalidError('损坏的 LZMA 压缩数据')
        props_size = struct.unpack_from('<H', raw, 2)[0]
        if len(raw) < 4 + props_size:
            raise ArchiveInvalidError('损坏的 LZMA 属性头')
        props = raw[4:4 + props_size]
        filters = [lzma._decode_filter_properties(lzma.FILTER_LZMA1, props)]
        decomp = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=filters)
        out = decomp.decompress(raw[4 + props_size:], max_length=max_bytes + 1)
        if len(out) > max_bytes:
            raise ArchiveEntryTooLargeError(f'压缩包条目超过大小上限 ({max_bytes} bytes)')
        return out

    raise ArchiveInvalidError(f'不支持的压缩方式: {compress_type}')


@dataclass(frozen=True)
class ArchiveEntry:
    inner_path: str
    name: str
    parent_dir: str
    raw_zip_name: str
    size: int
    compress_size: int
    compress_type: int
    mtime: float
    encrypted: bool
    is_aes: bool
    header_offset: int
    crc: int
    extra: bytes


@dataclass(frozen=True)
class ArchiveIndex:
    archive_path: str
    mtime_ns: int
    size: int
    is_encrypted: bool
    first_encrypted_entry: ArchiveEntry | None
    entries_by_path: dict[str, ArchiveEntry]
    dirs: frozenset[str]
    children_dirs: dict[str, tuple[str, ...]]
    children_files: dict[str, tuple[ArchiveEntry, ...]]
    dir_mtime: dict[str, float]


def _decrypt_winzip_aes(
    archive_path: str,
    entry: ArchiveEntry,
    password_bytes: bytes,
    max_bytes: int,
) -> bytes:
    """Decrypt a WinZip AE-1/AE-2 AES-128/192/256 entry in pure memory."""
    aes_info = _parse_aes_extra(entry.extra)
    if aes_info is None:
        raise ArchiveInvalidError('缺少有效的 WinZip AES 扩展头')
    ae_version, aes_strength, actual_compress = aes_info
    key_len, salt_len = _AES_STRENGTH_SPEC[aes_strength]

    if entry.size > max_bytes:
        raise ArchiveEntryTooLargeError(f'压缩包条目超过大小上限 ({max_bytes} bytes)')

    # Open read-only handle on demand and close immediately to avoid locking the archive.
    with open(archive_path, 'rb') as fp:
        fp.seek(entry.header_offset)
        header_raw = fp.read(_LOCAL_HEADER_STRUCT.size)
        if len(header_raw) != _LOCAL_HEADER_STRUCT.size:
            raise ArchiveInvalidError('压缩包本地文件头不完整')
        fields = _LOCAL_HEADER_STRUCT.unpack(header_raw)
        if fields[0] != b'PK\x03\x04':
            raise ArchiveInvalidError('无效的 ZIP 本地文件头签名')
        fname_len, extra_len = fields[9], fields[10]
        fp.seek(entry.header_offset + _LOCAL_HEADER_STRUCT.size + fname_len + extra_len)
        payload = fp.read(entry.compress_size)

    min_payload = salt_len + 2 + 10
    if len(payload) < min_payload:
        raise ArchiveInvalidError('WinZip AES 密文载荷不完整')

    salt = payload[:salt_len]
    pwd_verify = payload[salt_len:salt_len + 2]
    ciphertext = payload[salt_len + 2:-10]
    auth_code = payload[-10:]

    derived = hashlib.pbkdf2_hmac('sha1', password_bytes, salt, 1000, dklen=2 * key_len + 2)
    enc_key = derived[:key_len]
    hmac_key = derived[key_len:2 * key_len]
    derived_verify = derived[2 * key_len:2 * key_len + 2]

    if not hmac.compare_digest(derived_verify, pwd_verify):
        raise ArchiveWrongPasswordError('密码错误，请重试')

    expected_mac = hmac.new(hmac_key, ciphertext, hashlib.sha1).digest()[:10]
    if not hmac.compare_digest(expected_mac, auth_code):
        raise ArchiveWrongPasswordError('密码错误，请重试')

    # WinZip AES uses CTR mode with a 128-bit little-endian counter starting at 1.
    if ciphertext:
        num_blocks = (len(ciphertext) + 15) // 16
        counter_blocks = b''.join(map(_LE_COUNTER_STRUCT.pack, range(1, num_blocks + 1)))
        encryptor = Cipher(algorithms.AES(enc_key), modes.ECB()).encryptor()
        keystream = encryptor.update(counter_blocks) + encryptor.finalize()
        plaintext = _xor_bytes(ciphertext, keystream)
    else:
        plaintext = b''

    try:
        data = _decompress_bounded(plaintext, actual_compress, max_bytes)
    except (zlib.error, EOFError, lzma.LZMAError, OSError) as exc:
        raise ArchiveInvalidError(f'解压 AES 条目失败: {exc}') from exc

    if ae_version == 1 and entry.crc != 0:
        if (zlib.crc32(data) & 0xFFFFFFFF) != entry.crc:
            raise ArchiveInvalidError('压缩包条目 CRC 校验失败')

    return data


def _read_standard_zip_entry(
    archive_path: str,
    entry: ArchiveEntry,
    password_bytes: bytes | None,
    max_bytes: int,
) -> bytes:
    """Read an unencrypted or ZipCrypto-encrypted ZIP entry in pure memory."""
    if entry.size > max_bytes:
        raise ArchiveEntryTooLargeError(f'压缩包条目超过大小上限 ({max_bytes} bytes)')

    try:
        with zipfile.ZipFile(archive_path, 'r') as zf:
            zinfo = zf.getinfo(entry.raw_zip_name)
            with zf.open(zinfo, 'r', pwd=password_bytes) as fp:
                data = fp.read(max_bytes + 1)
    except RuntimeError as exc:
        if entry.encrypted:
            raise ArchiveWrongPasswordError('密码错误，请重试') from exc
        raise ArchiveInvalidError(f'读取压缩包条目失败: {exc}') from exc
    except (zlib.error, zipfile.BadZipFile, EOFError, lzma.LZMAError) as exc:
        if entry.encrypted:
            # ZipCrypto has a 1/256 false-positive header check rate; wrong password often
            # surfaces here as corrupt deflate stream or CRC mismatch.
            raise ArchiveWrongPasswordError('密码错误，请重试') from exc
        raise ArchiveInvalidError(f'压缩包条目已损坏: {exc}') from exc

    if len(data) > max_bytes:
        raise ArchiveEntryTooLargeError(f'压缩包条目超过大小上限 ({max_bytes} bytes)')
    return data


class ArchivePasswordStore:
    """Thread-safe session + persistent password store at ``data_home()/archive_passwords.json``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._session_passwords: dict[str, str] = {}

    @staticmethod
    def store_path() -> Path:
        return runtime.data_home() / 'archive_passwords.json'

    def _read_persisted_unlocked(self) -> dict[str, str]:
        path = self.store_path()
        if not path.exists():
            return {}
        try:
            raw = path.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError) as exc:
            raise ArchivePasswordStoreError(
                f'无法读取压缩包密码记录（已保留原文件未覆盖）: {exc}'
            ) from exc
        if not raw.strip():
            return {}
        try:
            parsed = json.loads(raw)
        except ValueError as exc:
            raise ArchivePasswordStoreError(
                'archive_passwords.json 数据已损坏，已保留原文件未覆盖'
            ) from exc
        if (
            not isinstance(parsed, dict)
            or type(parsed.get('version')) is not int
            or parsed.get('version') != 1
            or not isinstance(parsed.get('passwords'), dict)
        ):
            raise ArchivePasswordStoreError(
                'archive_passwords.json 格式无效，已保留原文件未覆盖'
            )
        mapping = parsed['passwords']
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in mapping.items()):
            raise ArchivePasswordStoreError(
                'archive_passwords.json 密码条目格式无效，已保留原文件未覆盖'
            )
        return dict(mapping)

    def _write_persisted_unlocked(self, passwords: dict[str, str]) -> None:
        path = self.store_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({'version': 1, 'passwords': passwords}, ensure_ascii=False, indent=2) + '\n'
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode='w',
                encoding='utf-8',
                newline='\n',
                dir=str(path.parent),
                prefix='.tmp_archive_pwd_',
                delete=False,
            ) as handle:
                tmp_path = handle.name
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, str(path))
            tmp_path = None
        except OSError as exc:
            raise ArchivePasswordStoreError(f'保存压缩包密码记录失败: {exc}') from exc
        finally:
            if tmp_path:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def get_password(self, archive_path: str) -> str | None:
        key = _normalize_archive_key(archive_path)
        with self._lock:
            if key in self._session_passwords:
                return self._session_passwords[key]
            try:
                persisted = self._read_persisted_unlocked()
            except ArchivePasswordStoreError:
                return None
            return persisted.get(key)

    def has_password(self, archive_path: str) -> bool:
        return self.get_password(archive_path) is not None

    def has_remembered_password(self, archive_path: str) -> bool:
        key = _normalize_archive_key(archive_path)
        with self._lock:
            try:
                persisted = self._read_persisted_unlocked()
            except ArchivePasswordStoreError:
                return False
            return key in persisted

    def get_password_status(self, archive_path: str) -> tuple[bool, bool]:
        """Return ``(has_password, has_remembered_password)`` with at most one disk read."""
        key = _normalize_archive_key(archive_path)
        with self._lock:
            in_session = key in self._session_passwords
            try:
                persisted = self._read_persisted_unlocked()
            except ArchivePasswordStoreError:
                return in_session, False
            remembered = key in persisted
            return (in_session or remembered), remembered

    def set_password(self, archive_path: str, password: str, remember: bool = True) -> None:
        key = _normalize_archive_key(archive_path)
        with self._lock:
            if remember:
                persisted = self._read_persisted_unlocked()
                persisted[key] = password
                self._write_persisted_unlocked(persisted)
            self._session_passwords[key] = password

    def forget_password(self, archive_path: str) -> None:
        key = _normalize_archive_key(archive_path)
        with self._lock:
            self._session_passwords.pop(key, None)
            if self.store_path().exists():
                persisted = self._read_persisted_unlocked()
                if key in persisted:
                    persisted.pop(key, None)
                    self._write_persisted_unlocked(persisted)

    def clear_session(self) -> None:
        with self._lock:
            self._session_passwords.clear()


class ArchiveManager:
    """Bounded LRU archive index cache + on-demand pure-memory reader + password coordinator."""

    def __init__(self, max_entries: int = MAX_CACHED_ARCHIVES) -> None:
        self.max_entries = max(4, int(max_entries))
        self.password_store = ArchivePasswordStore()
        self._lock = threading.Lock()
        self._index_cache: OrderedDict[str, tuple[tuple[int, int], ArchiveIndex]] = OrderedDict()
        self._verified_passwords: dict[tuple[str, int, int], str] = {}

    def get_index(self, archive_path: str) -> ArchiveIndex:
        archive_abs = os.path.abspath(archive_path).replace('\\', '/')
        try:
            st = os.stat(archive_abs)
        except OSError as exc:
            raise ArchiveEntryNotFoundError(f'压缩包不存在: {archive_abs}') from exc
        if not os.path.isfile(archive_abs):
            raise ArchiveEntryNotFoundError(f'压缩包不存在: {archive_abs}')

        key = _normalize_archive_key(archive_abs)
        stamp = (st.st_mtime_ns, st.st_size)

        with self._lock:
            cached = self._index_cache.get(key)
            if cached is not None and cached[0] == stamp:
                self._index_cache.move_to_end(key)
                return cached[1]

        index = self._build_index(archive_abs, st)

        with self._lock:
            self._index_cache[key] = (stamp, index)
            self._index_cache.move_to_end(key)
            while len(self._index_cache) > self.max_entries:
                self._index_cache.popitem(last=False)

        return index

    @staticmethod
    def _build_index(archive_abs: str, st: os.stat_result) -> ArchiveIndex:
        entries_by_path: dict[str, ArchiveEntry] = {}
        dirs: set[str] = {''}
        dir_mtime: dict[str, float] = {'': st.st_mtime}

        try:
            with zipfile.ZipFile(archive_abs, 'r') as zf:
                for zinfo in zf.infolist():
                    decoded = decode_zip_filename(zinfo)
                    normalized = _normalize_zip_entry_name(decoded)
                    if normalized is None:
                        continue
                    inner_path, is_dir = normalized
                    entry_mtime = _zip_datetime_to_ts(zinfo.date_time, st.st_mtime)

                    if is_dir or zinfo.is_dir():
                        parts = inner_path.split('/')
                        for i in range(1, len(parts) + 1):
                            ancestor = '/'.join(parts[:i])
                            dirs.add(ancestor)
                            dir_mtime.setdefault(ancestor, entry_mtime)
                        dir_mtime[inner_path] = entry_mtime
                        continue

                    parent_dir = inner_path.rsplit('/', 1)[0] if '/' in inner_path else ''
                    name = inner_path.rsplit('/', 1)[-1]
                    if parent_dir:
                        parts = parent_dir.split('/')
                        for i in range(1, len(parts) + 1):
                            ancestor = '/'.join(parts[:i])
                            dirs.add(ancestor)
                            dir_mtime.setdefault(ancestor, entry_mtime)

                    entry = ArchiveEntry(
                        inner_path=inner_path,
                        name=name,
                        parent_dir=parent_dir,
                        raw_zip_name=zinfo.filename,
                        size=zinfo.file_size,
                        compress_size=zinfo.compress_size,
                        compress_type=zinfo.compress_type,
                        mtime=entry_mtime,
                        encrypted=bool(zinfo.flag_bits & 0x1),
                        is_aes=(zinfo.compress_type == WINZIP_AES_COMPRESS_TYPE),
                        header_offset=zinfo.header_offset,
                        crc=zinfo.CRC,
                        extra=zinfo.extra or b'',
                    )
                    entries_by_path[inner_path] = entry
        except (zipfile.BadZipFile, OSError, struct.error, ValueError) as exc:
            raise ArchiveInvalidError(f'无法解析压缩包: {exc}') from exc

        child_dirs_map: dict[str, list[str]] = {d: [] for d in dirs}
        for d in dirs:
            if not d:
                continue
            parent = d.rsplit('/', 1)[0] if '/' in d else ''
            child_dirs_map.setdefault(parent, []).append(d)

        child_files_map: dict[str, list[ArchiveEntry]] = {d: [] for d in dirs}
        encrypted_entries: list[ArchiveEntry] = []
        for entry in entries_by_path.values():
            child_files_map.setdefault(entry.parent_dir, []).append(entry)
            if entry.encrypted:
                encrypted_entries.append(entry)

        # Pick the smallest encrypted entry (within size limit) for fast unlock validation.
        first_encrypted: ArchiveEntry | None = None
        if encrypted_entries:
            first_encrypted = min(encrypted_entries, key=lambda e: (e.size, e.inner_path))

        return ArchiveIndex(
            archive_path=archive_abs,
            mtime_ns=st.st_mtime_ns,
            size=st.st_size,
            is_encrypted=bool(encrypted_entries),
            first_encrypted_entry=first_encrypted,
            entries_by_path=entries_by_path,
            dirs=frozenset(dirs),
            children_dirs={k: tuple(sorted(v)) for k, v in child_dirs_map.items()},
            children_files={k: tuple(sorted(v, key=lambda e: e.name)) for k, v in child_files_map.items()},
            dir_mtime=dir_mtime,
        )

    def invalidate(self, archive_path: str) -> None:
        key = _normalize_archive_key(archive_path)
        with self._lock:
            self._index_cache.pop(key, None)
            stale = [vk for vk in self._verified_passwords if vk[0] == key]
            for vk in stale:
                self._verified_passwords.pop(vk, None)

    def clear_caches(self) -> None:
        with self._lock:
            self._index_cache.clear()
            self._verified_passwords.clear()
        self.password_store.clear_session()

    def _verified_key(self, index: ArchiveIndex) -> tuple[str, int, int]:
        return (_normalize_archive_key(index.archive_path), index.mtime_ns, index.size)

    def is_locked(self, archive_path: str) -> bool:
        """Return True if ``archive_path`` is encrypted and currently lacks a valid password."""
        index = self.get_index(archive_path)
        if not index.is_encrypted:
            return False

        password = self.password_store.get_password(index.archive_path)
        if password is None:
            return True

        vkey = self._verified_key(index)
        with self._lock:
            if self._verified_passwords.get(vkey) == password:
                return False

        # Verify persisted password once against the archive's first encrypted entry.
        entry = index.first_encrypted_entry
        if entry is None:
            return False
        try:
            self._read_entry_with_password(index.archive_path, entry, password, MAX_ENTRY_BYTES)
        except ArchiveWrongPasswordError:
            return True
        with self._lock:
            self._verified_passwords[vkey] = password
        return False

    def unlock_archive(self, archive_path: str, password: str, remember: bool = True) -> bool:
        """Verify ``password`` against the archive's first encrypted entry and store it."""
        index = self.get_index(archive_path)
        if not index.is_encrypted:
            return False

        entry = index.first_encrypted_entry
        if entry is not None:
            self._read_entry_with_password(index.archive_path, entry, password, MAX_ENTRY_BYTES)

        self.password_store.set_password(index.archive_path, password, remember=remember)
        vkey = self._verified_key(index)
        with self._lock:
            self._verified_passwords[vkey] = password
        return bool(remember)

    def forget_password(self, archive_path: str) -> None:
        key = _normalize_archive_key(archive_path)
        self.password_store.forget_password(archive_path)
        with self._lock:
            stale = [vk for vk in self._verified_passwords if vk[0] == key]
            for vk in stale:
                self._verified_passwords.pop(vk, None)

    def has_password(self, archive_path: str) -> bool:
        return self.password_store.has_password(archive_path)

    def has_remembered_password(self, archive_path: str) -> bool:
        return self.password_store.has_remembered_password(archive_path)

    def get_password_status(self, archive_path: str, *, is_encrypted: bool | None = None) -> tuple[bool, bool]:
        """Return ``(has_password, has_remembered_password)``, short-circuiting unencrypted archives."""
        if is_encrypted is False:
            return False, False
        if is_encrypted is None:
            try:
                if not self.get_index(archive_path).is_encrypted:
                    return False, False
            except ArchiveError:
                pass
        return self.password_store.get_password_status(archive_path)

    @staticmethod
    def _read_entry_with_password(
        archive_path: str,
        entry: ArchiveEntry,
        password: str | None,
        max_bytes: int,
    ) -> bytes:
        if entry.encrypted:
            if password is None:
                raise ArchivePasswordRequiredError('压缩包已加密，请先输入密码解锁')
            pwd_bytes = password.encode('utf-8')
            if entry.is_aes:
                return _decrypt_winzip_aes(archive_path, entry, pwd_bytes, max_bytes)
            return _read_standard_zip_entry(archive_path, entry, pwd_bytes, max_bytes)

        if entry.is_aes:
            raise ArchiveInvalidError('非加密条目不允许使用 AES 压缩方式')
        return _read_standard_zip_entry(archive_path, entry, None, max_bytes)

    def read_entry_bytes(
        self,
        archive_path: str,
        inner_path: str,
        password: str | None = None,
        max_bytes: int | None = None,
    ) -> bytes:
        """Read a single entry from ``archive_path`` into memory without touching disk."""
        limit = MAX_ENTRY_BYTES if max_bytes is None else max_bytes
        inner_norm = normalize_inner_path(inner_path)
        index = self.get_index(archive_path)
        entry = index.entries_by_path.get(inner_norm)
        if entry is None:
            raise ArchiveEntryNotFoundError(f'压缩包内找不到条目: {inner_norm}')

        effective_pwd = password
        if entry.encrypted and effective_pwd is None:
            effective_pwd = self.password_store.get_password(index.archive_path)

        data = self._read_entry_with_password(index.archive_path, entry, effective_pwd, limit)
        if entry.encrypted and effective_pwd is not None:
            vkey = self._verified_key(index)
            with self._lock:
                self._verified_passwords[vkey] = effective_pwd
        return data


# Global singleton shared by FileManager, ThumbnailCache, MetadataStore, and routes.
archive_manager = ArchiveManager()
