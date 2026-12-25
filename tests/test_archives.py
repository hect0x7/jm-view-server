"""Comprehensive tests for ZIP/CBZ virtual read-only archives, ZipCrypto & WinZip AES
decryption, password memory/forget, AVIF support, security guards, get_next_dir, and blindbox.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import struct
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from PIL import Image

from jm_view_server.app import JmServer
from jm_view_server.archives import (
    ArchiveEntryTooLargeError,
    ArchiveManager,
    WINZIP_AES_COMPRESS_TYPE,
    WINZIP_AES_EXTRA_ID,
    archive_manager,
    join_virtual_path,
    split_virtual_path,
)
from jm_view_server.metadata import backfill_dir_metadata
from jm_view_server.thumbnail import thumbnail_cache


# ---------------------------------------------------------------------------
# Helpers: generate real images, ZipCrypto ZIPs, and WinZip AE-1/AE-2 AES ZIPs
# ---------------------------------------------------------------------------

def _make_image_bytes(fmt: str = 'PNG', color: tuple[int, int, int] = (80, 140, 220), size=(32, 48)) -> bytes:
    buf = io.BytesIO()
    img = Image.new('RGB', size, color=color)
    img.save(buf, format=fmt)
    return buf.getvalue()


def _build_zipcrypto_bytes(entries: dict[str, bytes], password: str) -> bytes:
    """Build a valid PKWARE traditional ZipCrypto-encrypted ZIP archive in memory."""
    pwd_bytes = password.encode('utf-8')
    crc_table = []
    for n in range(256):
        c = n
        for _ in range(8):
            c = (0xEDB88320 ^ (c >> 1)) if (c & 1) else (c >> 1)
        crc_table.append(c)

    def _update_keys(keys: list[int], byte_val: int) -> None:
        keys[0] = ((keys[0] >> 8) ^ crc_table[(keys[0] ^ byte_val) & 0xFF]) & 0xFFFFFFFF
        keys[1] = (keys[1] + (keys[0] & 0xFF)) & 0xFFFFFFFF
        keys[1] = (keys[1] * 134775813 + 1) & 0xFFFFFFFF
        keys[2] = ((keys[2] >> 8) ^ crc_table[(keys[2] ^ ((keys[1] >> 24) & 0xFF)) & 0xFF]) & 0xFFFFFFFF

    def _decrypt_byte(keys: list[int]) -> int:
        temp = (keys[2] | 2) & 0xFFFF
        return ((temp * (temp ^ 1)) >> 8) & 0xFF

    def _encrypt(plaintext: bytes, crc_val: int) -> bytes:
        keys = [0x12345678, 0x23456789, 0x34567890]
        for b in pwd_bytes:
            _update_keys(keys, b)
        # 12-byte encryption header; last byte is high byte of CRC32
        header = bytes([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, (crc_val >> 24) & 0xFF])
        out = bytearray()
        for b in header + plaintext:
            k = _decrypt_byte(keys)
            _update_keys(keys, b)
            out.append(b ^ k)
        return bytes(out)

    local_parts = bytearray()
    central_parts = bytearray()
    count = 0

    for name, raw in entries.items():
        name_bytes = name.encode('utf-8')
        crc_val = zlib.crc32(raw) & 0xFFFFFFFF
        compressor = zlib.compressobj(6, zlib.DEFLATED, -zlib.MAX_WBITS)
        deflated = compressor.compress(raw) + compressor.flush()
        encrypted = _encrypt(deflated, crc_val)
        flags = 0x0001 | 0x0800  # encrypted + UTF-8
        offset = len(local_parts)

        local_parts.extend(struct.pack(
            '<4sHHHHHIIIHH',
            b'PK\x03\x04', 20, flags, zipfile.ZIP_DEFLATED,
            0, 0x5421, crc_val, len(encrypted), len(raw), len(name_bytes), 0,
        ))
        local_parts.extend(name_bytes)
        local_parts.extend(encrypted)

        central_parts.extend(struct.pack(
            '<4sHHHHHHIIIHHHHHII',
            b'PK\x01\x02', 20, 20, flags, zipfile.ZIP_DEFLATED,
            0, 0x5421, crc_val, len(encrypted), len(raw),
            len(name_bytes), 0, 0, 0, 0, 0, offset,
        ))
        central_parts.extend(name_bytes)
        count += 1

    cd_offset = len(local_parts)
    eocd = struct.pack(
        '<4sHHHHIIH',
        b'PK\x05\x06', 0, 0, count, count, len(central_parts), cd_offset, 0,
    )
    return bytes(local_parts + central_parts + eocd)


def _build_winzip_aes_bytes(
    entries: dict[str, bytes],
    password: str,
    *,
    aes_strength: int = 3,
    ae_version: int = 2,
    compress_type: int = zipfile.ZIP_DEFLATED,
) -> bytes:
    """Build a spec-compliant WinZip AE-1/AE-2 AES-128/192/256 ZIP archive."""
    key_len, salt_len = {1: (16, 8), 2: (24, 12), 3: (32, 16)}[aes_strength]
    pwd_bytes = password.encode('utf-8')
    local_parts = bytearray()
    central_parts = bytearray()
    count = 0

    for idx, (name, raw) in enumerate(entries.items()):
        name_bytes = name.encode('utf-8')
        crc_val = (zlib.crc32(raw) & 0xFFFFFFFF) if ae_version == 1 else 0
        if compress_type == zipfile.ZIP_DEFLATED:
            comp = zlib.compressobj(6, zlib.DEFLATED, -zlib.MAX_WBITS)
            plain_payload = comp.compress(raw) + comp.flush()
        else:
            plain_payload = raw

        salt = bytes([(idx * 17 + i * 31 + 7) & 0xFF for i in range(salt_len)])
        derived = hashlib.pbkdf2_hmac('sha1', pwd_bytes, salt, 1000, dklen=2 * key_len + 2)
        enc_key = derived[:key_len]
        hmac_key = derived[key_len:2 * key_len]
        pwd_verify = derived[2 * key_len:2 * key_len + 2]

        if plain_payload:
            num_blocks = (len(plain_payload) + 15) // 16
            counters = b''.join(struct.pack('<Q8x', b) for b in range(1, num_blocks + 1))
            enc = Cipher(algorithms.AES(enc_key), modes.ECB()).encryptor()
            keystream = enc.update(counters) + enc.finalize()
            ciphertext = (
                int.from_bytes(plain_payload, 'little')
                ^ int.from_bytes(keystream[:len(plain_payload)], 'little')
            ).to_bytes(len(plain_payload), 'little')
        else:
            ciphertext = b''

        auth_code = hmac.new(hmac_key, ciphertext, hashlib.sha1).digest()[:10]
        aes_payload = salt + pwd_verify + ciphertext + auth_code
        aes_extra = struct.pack('<HHH2sBH', WINZIP_AES_EXTRA_ID, 7, ae_version, b'AE', aes_strength, compress_type)

        flags = 0x0001 | 0x0800
        offset = len(local_parts)
        local_parts.extend(struct.pack(
            '<4sHHHHHIIIHH',
            b'PK\x03\x04', 51, flags, WINZIP_AES_COMPRESS_TYPE,
            0, 0x5421, crc_val, len(aes_payload), len(raw), len(name_bytes), len(aes_extra),
        ))
        local_parts.extend(name_bytes)
        local_parts.extend(aes_extra)
        local_parts.extend(aes_payload)

        central_parts.extend(struct.pack(
            '<4sHHHHHHIIIHHHHHII',
            b'PK\x01\x02', 51, 51, flags, WINZIP_AES_COMPRESS_TYPE,
            0, 0x5421, crc_val, len(aes_payload), len(raw),
            len(name_bytes), len(aes_extra), 0, 0, 0, 0, offset,
        ))
        central_parts.extend(name_bytes)
        central_parts.extend(aes_extra)
        count += 1

    cd_offset = len(local_parts)
    eocd = struct.pack(
        '<4sHHHHIIH',
        b'PK\x05\x06', 0, 0, count, count, len(central_parts), cd_offset, 0,
    )
    return bytes(local_parts + central_parts + eocd)


def _build_raw_name_zip(entries: list[tuple[bytes, bytes]]) -> bytes:
    """Build a ZIP without UTF-8 flag (0x800) so legacy GBK/CP932 filename fallback is exercised."""
    local_parts = bytearray()
    central_parts = bytearray()
    for name_bytes, raw in entries:
        crc_val = zlib.crc32(raw) & 0xFFFFFFFF
        offset = len(local_parts)
        local_parts.extend(struct.pack(
            '<4sHHHHHIIIHH',
            b'PK\x03\x04', 20, 0, zipfile.ZIP_STORED,
            0, 0x5421, crc_val, len(raw), len(raw), len(name_bytes), 0,
        ))
        local_parts.extend(name_bytes)
        local_parts.extend(raw)

        central_parts.extend(struct.pack(
            '<4sHHHHHHIIIHHHHHII',
            b'PK\x01\x02', 20, 20, 0, zipfile.ZIP_STORED,
            0, 0x5421, crc_val, len(raw), len(raw),
            len(name_bytes), 0, 0, 0, 0, 0, offset,
        ))
        central_parts.extend(name_bytes)

    cd_offset = len(local_parts)
    eocd = struct.pack(
        '<4sHHHHIIH',
        b'PK\x05\x06', 0, 0, len(entries), len(entries), len(central_parts), cd_offset, 0,
    )
    return bytes(local_parts + central_parts + eocd)


@pytest.fixture
def env_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_home = tmp_path / 'data_home'
    data_home.mkdir()
    shelf = tmp_path / 'shelf'
    shelf.mkdir()
    monkeypatch.setenv('JMV_DATA_HOME', str(data_home))
    archive_manager.clear_caches()
    thumbnail_cache.clear()
    server = JmServer(str(shelf), password='')
    server.register_routes()
    client = server.app.test_client()
    yield server, client, shelf, data_home
    archive_manager.clear_caches()
    thumbnail_cache.clear()


# ---------------------------------------------------------------------------
# 1. Core unencrypted CBZ/ZIP browsing, metadata, thumbnails, AVIF, no lock
# ---------------------------------------------------------------------------

def test_cbz_browsing_metadata_avif_and_no_file_lock(env_server):
    server, client, shelf, _ = env_server
    png_bytes = _make_image_bytes('PNG', (200, 40, 40))
    avif_bytes = _make_image_bytes('AVIF', (40, 180, 90))
    comicinfo = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<ComicInfo><Title>星尘物语</Title><Writer>佐藤</Writer>'
        '<Tags>科幻,短篇</Tags><PageCount>2</PageCount></ComicInfo>'
    ).encode('utf-8')

    cbz_path = shelf / 'stardust.cbz'
    with zipfile.ZipFile(cbz_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('001.png', png_bytes)
        zf.writestr('002.avif', avif_bytes)
        zf.writestr('ComicInfo.xml', comicinfo)
        zf.writestr('__MACOSX/._001.png', b'junk')
        zf.writestr('.DS_Store', b'junk')

    # Parent listing surfaces CBZ as readable archive card with cover & ComicInfo metadata
    res = client.get('/api/list_files', query_string={'path': str(shelf)})
    assert res.status_code == 200
    payload = res.get_json()
    assert payload['isArchive'] is False
    items = {f['name']: f for f in payload['files']}
    card = items['stardust.cbz']
    assert card['is_archive'] is True
    assert card['is_archive_entry'] is False
    assert card['archive_format'] == 'CBZ'
    assert card['archive_locked'] is False
    assert card['jm_view'] is True
    assert card['local_image_count'] == 2
    assert card['cover_thumb'].startswith('/api/thumb?path=')
    assert card['meta']['display_title'] == '星尘物语'
    assert '佐藤' in card['meta']['authors']
    assert '科幻' in card['meta']['tags']

    # Listing inside archive ignores __MACOSX and .DS_Store, marks read-only
    inner_res = client.get('/api/list_files', query_string={'path': str(cbz_path)})
    assert inner_res.status_code == 200
    inner = inner_res.get_json()
    assert inner['isArchive'] is True
    assert inner['isReadOnly'] is True
    assert inner['archiveLocked'] is False
    inner_names = [f['name'] for f in inner['files']]
    assert '001.png' in inner_names
    assert '002.avif' in inner_names
    assert '.DS_Store' not in inner_names
    assert '__MACOSX' not in inner_names

    # Virtual image serving (including AVIF MIME) and in-memory thumbnail + ETag 304
    v_avif = join_virtual_path(str(cbz_path), '002.avif')
    raw_resp = client.get('/view_file', query_string={'path': v_avif})
    assert raw_resp.status_code == 200
    assert raw_resp.mimetype == 'image/avif'
    assert raw_resp.data == avif_bytes

    thumb_resp = client.get('/api/thumb', query_string={'path': v_avif, 'w': 120, 'h': 120})
    assert thumb_resp.status_code == 200
    assert thumb_resp.mimetype in ('image/webp', 'image/jpeg', 'image/avif')
    etag = thumb_resp.headers['ETag']
    assert client.get('/api/thumb', query_string={'path': v_avif, 'w': 120, 'h': 120},
                      headers={'If-None-Match': etag}).status_code == 304

    # Reader endpoint loads both PNG and AVIF pages
    jm_resp = client.get('/api/jm_images', query_string={'path': str(cbz_path)})
    assert jm_resp.status_code == 200
    jm_data = jm_resp.get_json()
    assert [img['filename'] for img in jm_data['images']] == ['001.png', '002.avif']

    # Archive handle is closed immediately: renaming the real archive file succeeds on Windows
    renamed = shelf / 'stardust_renamed.cbz'
    os.rename(cbz_path, renamed)
    assert renamed.exists()


def test_archive_nested_subdirs_and_metadata_json(env_server):
    _, client, shelf, _ = env_server
    img = _make_image_bytes('PNG')
    meta_json = json.dumps({
        'title': '合集漫画',
        'author': '作者甲',
        'tags': ['日常', '四格'],
        'pages': 12,
    }, ensure_ascii=False).encode('utf-8')

    zip_path = shelf / 'collection.zip'
    with zipfile.ZipFile(zip_path, 'w') as zf:
        zf.writestr('metadata.json', meta_json)
        zf.writestr('Vol.01/001.png', img)
        zf.writestr('Vol.02/001.png', img)

    parent_res = client.get('/api/list_files', query_string={'path': str(shelf)}).get_json()
    card = parent_res['files'][0]
    assert card['archive_format'] == 'ZIP'
    assert card['chapter_count'] == 2
    assert card['first_readable_path'].endswith('::Vol.01')
    assert card['meta']['display_title'] == '合集漫画'

    # Entering /jm_view directly on collection.zip resolves to Vol.01
    jm_res = client.get('/api/jm_images', query_string={'path': str(zip_path)}).get_json()
    assert jm_res['full_path'].endswith('::Vol.01')
    assert len(jm_res['images']) == 1

    # Step-by-step browsing into ::Vol.01 and legacy /.. navigation back to archive root
    vol1 = join_virtual_path(str(zip_path), 'Vol.01')
    sub_res = client.get('/api/list_files', query_string={'path': vol1}).get_json()
    assert [f['name'] for f in sub_res['files']] == ['001.png']
    back_res = client.get('/api/list_files', query_string={'path': vol1 + '/..'}).get_json()
    assert [f['name'] for f in back_res['files']] == ['Vol.01', 'Vol.02', 'metadata.json']


# ---------------------------------------------------------------------------
# 2. Legacy filename encoding fallback (GBK & CP932) + Zip Slip & Zip Bomb
# ---------------------------------------------------------------------------

def test_legacy_gbk_and_cp932_filename_decoding(env_server):
    _, client, shelf, _ = env_server
    img = _make_image_bytes('PNG')
    gbk_name = '第一章/封面.png'.encode('gbk')
    sjis_name = '巻02/ページ.png'.encode('cp932')

    gbk_zip = shelf / 'gbk_book.zip'
    gbk_zip.write_bytes(_build_raw_name_zip([(gbk_name, img)]))
    sjis_zip = shelf / 'sjis_book.zip'
    sjis_zip.write_bytes(_build_raw_name_zip([(sjis_name, img)]))

    res_gbk = client.get('/api/list_files', query_string={'path': str(gbk_zip)}).get_json()
    assert [f['name'] for f in res_gbk['files']] == ['第一章']
    v_gbk_img = join_virtual_path(str(gbk_zip), '第一章/封面.png')
    assert client.get('/view_file', query_string={'path': v_gbk_img}).data == img

    res_sjis = client.get('/api/list_files', query_string={'path': str(sjis_zip)}).get_json()
    assert [f['name'] for f in res_sjis['files']] == ['巻02']
    v_sjis_img = join_virtual_path(str(sjis_zip), '巻02/ページ.png')
    assert client.get('/view_file', query_string={'path': v_sjis_img}).data == img


def test_zip_slip_zip_bomb_and_readonly_guards(env_server, monkeypatch: pytest.MonkeyPatch):
    _, client, shelf, data_home = env_server
    img = _make_image_bytes('PNG')
    other_dir = shelf / 'target_dir'
    other_dir.mkdir()

    cbz_path = shelf / 'guarded.cbz'
    with zipfile.ZipFile(cbz_path, 'w') as zf:
        zf.writestr('../escape.png', img)
        zf.writestr('/abs_escape.png', img)
        zf.writestr('safe/001.png', img)

    # Zip Slip entries are stripped from index; traversal virtual path is rejected with 400
    root_res = client.get('/api/list_files', query_string={'path': str(cbz_path)}).get_json()
    assert [f['name'] for f in root_res['files']] == ['safe']
    assert client.get('/view_file', query_string={'path': f'{cbz_path}::../escape.png'}).status_code == 400
    assert client.get('/api/list_files', query_string={'path': f'{cbz_path}::safe/../../etc'}).status_code == 400

    # Protected data_home archive virtual path is denied
    secret_zip = data_home / 'secret.zip'
    with zipfile.ZipFile(secret_zip, 'w') as zf:
        zf.writestr('001.png', img)
    assert client.get('/api/list_files', query_string={'path': f'{secret_zip}::001.png'}).status_code == 403
    assert client.post('/api/archive/unlock', json={'path': str(secret_zip), 'password': 'x'}).status_code == 403

    # Zip Bomb entry size cap
    import jm_view_server.archives as archives_mod
    monkeypatch.setattr(archives_mod, 'MAX_ENTRY_BYTES', 16)
    v_safe_img = join_virtual_path(str(cbz_path), 'safe/001.png')
    with pytest.raises(ArchiveEntryTooLargeError):
        archive_manager.read_entry_bytes(str(cbz_path), 'safe/001.png', max_bytes=16)
    assert client.get('/view_file', query_string={'path': v_safe_img}).status_code == 413
    monkeypatch.undo()

    # Strict read-only inside archive for ALL write APIs
    v_dir = join_virtual_path(str(cbz_path), 'safe')
    assert client.post('/api/delete', data={'path': v_safe_img}).status_code == 403
    assert client.post('/api/batch_delete', data={'paths': json.dumps([v_safe_img])}).status_code == 403
    assert client.post('/api/rename', data={'path': v_safe_img, 'new_name': '002.png'}).status_code == 403
    assert client.post('/api/mkdir', data={'parent': str(cbz_path), 'name': 'newdir'}).status_code == 403
    assert client.post('/api/mkdir', data={'parent': v_dir, 'name': 'newdir'}).status_code == 403
    assert client.post('/api/move', data={'src': v_safe_img, 'dst_dir': str(other_dir)}).status_code == 403
    assert client.post('/api/move', data={'src': str(other_dir), 'dst_dir': str(cbz_path)}).status_code == 403
    with pytest.raises(ValueError, match='只读'):
        backfill_dir_metadata(v_dir)

    # Real archive file itself CAN be renamed, moved, and recycled
    ren = client.post('/api/rename', data={'path': str(cbz_path), 'new_name': 'renamed.cbz'})
    assert ren.status_code == 200
    renamed_path = shelf / 'renamed.cbz'
    assert renamed_path.exists()

    mv = client.post('/api/move', data={'src': str(renamed_path), 'dst_dir': str(other_dir)})
    assert mv.status_code == 200
    moved_path = other_dir / 'renamed.cbz'
    assert moved_path.exists()

    with patch('jm_view_server.routes.files.send2trash') as mock_trash:
        del_res = client.post('/api/delete', data={'path': str(moved_path)})
        assert del_res.status_code == 200
        mock_trash.assert_called_once()


# ---------------------------------------------------------------------------
# 3. ZipCrypto + WinZip AES-128/192/256 (AE-1 & AE-2) unlock / remember / forget
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    'label,builder',
    [
        ('zipcrypto', lambda e, p: _build_zipcrypto_bytes(e, p)),
        ('aes128_ae2_deflate', lambda e, p: _build_winzip_aes_bytes(e, p, aes_strength=1, ae_version=2)),
        ('aes192_ae1_stored', lambda e, p: _build_winzip_aes_bytes(e, p, aes_strength=2, ae_version=1, compress_type=zipfile.ZIP_STORED)),
        ('aes256_ae2_deflate', lambda e, p: _build_winzip_aes_bytes(e, p, aes_strength=3, ae_version=2)),
    ],
)
def test_encrypted_archive_unlock_remember_and_forget(env_server, label, builder):
    _, client, shelf, data_home = env_server
    img1 = _make_image_bytes('PNG', (255, 80, 0))
    img2 = _make_image_bytes('PNG', (0, 120, 255))
    meta_yml = 'name: 加密本子\nauthors:\n  - 秘密作者\ntags:\n  - 测试\n'.encode('utf-8')
    password = f'P@ss_{label}_中文'

    arc_path = shelf / f'{label}.cbz'
    arc_path.write_bytes(builder({
        '001.png': img1,
        '002.png': img2,
        'meta_jm.yml': meta_yml,
    }, password))

    # Locked state across parent listing, api_list_files, view_file, thumb, and jm_view
    parent_item = client.get('/api/list_files', query_string={'path': str(shelf)}).get_json()['files'][0]
    assert parent_item['archive_encrypted'] is True
    assert parent_item['archive_locked'] is True

    locked_list = client.get('/api/list_files', query_string={'path': str(arc_path)}).get_json()
    assert locked_list['isArchive'] is True
    assert locked_list['archiveLocked'] is True
    assert locked_list['files'] == []
    assert locked_list['archiveName'] == f'{label}.cbz'
    assert locked_list['archiveHasRememberedPassword'] is False

    v_img1 = join_virtual_path(str(arc_path), '001.png')
    assert client.get('/view_file', query_string={'path': v_img1}).status_code == 403
    assert client.get('/api/thumb', query_string={'path': v_img1}).status_code == 403

    # /jm_view renders locked context cleanly for reader-upgrade contract
    jm_html = client.get('/jm_view', query_string={'path': str(arc_path)})
    assert jm_html.status_code == 200

    # Wrong password -> 400 WRONG_PASSWORD
    bad = client.post('/api/archive/unlock', json={'path': str(arc_path), 'password': 'wrong', 'remember': True})
    assert bad.status_code == 400
    assert bad.get_json()['code'] == 'WRONG_PASSWORD'

    # Correct password with remember=True -> persists to data_home/archive_passwords.json
    ok = client.post('/api/archive/unlock', json={'path': str(arc_path), 'password': password, 'remember': True})
    assert ok.status_code == 200
    ok_body = ok.get_json()
    assert ok_body['status'] == 'ok'
    assert ok_body['remembered'] is True
    assert password not in json.dumps(ok_body, ensure_ascii=False)

    pwd_file = data_home / 'archive_passwords.json'
    assert pwd_file.exists()

    # Unlocked listing, metadata, and image bytes all work
    unlocked_list = client.get('/api/list_files', query_string={'path': str(arc_path)}).get_json()
    assert unlocked_list['archiveLocked'] is False
    assert unlocked_list['isReadOnly'] is True
    assert unlocked_list['archiveHasPassword'] is True
    assert unlocked_list['currentMeta']['name'] == '加密本子'
    assert password not in json.dumps(unlocked_list, ensure_ascii=False)
    assert client.get('/view_file', query_string={'path': v_img1}).data == img1
    assert client.get('/api/thumb', query_string={'path': v_img1}).status_code == 200

    # Simulate server restart (clear in-memory caches): persisted password auto-unlocks
    archive_manager.clear_caches()
    after_restart = client.get('/api/list_files', query_string={'path': str(arc_path)}).get_json()
    assert after_restart['archiveLocked'] is False
    assert client.get('/view_file', query_string={'path': v_img1}).data == img1

    # Forget password clears both session and persisted store -> re-locks archive
    forget = client.post('/api/archive/forget', json={'path': str(arc_path)})
    assert forget.status_code == 200
    relocked = client.get('/api/list_files', query_string={'path': str(arc_path)}).get_json()
    assert relocked['archiveLocked'] is True
    assert client.get('/view_file', query_string={'path': v_img1}).status_code == 403


def test_session_only_unlock_not_persisted(env_server):
    _, client, shelf, data_home = env_server
    img = _make_image_bytes('PNG')
    arc_path = shelf / 'session_only.cbz'
    arc_path.write_bytes(_build_winzip_aes_bytes({'001.png': img}, 'temp123', aes_strength=3))

    ok = client.post('/api/archive/unlock', json={'path': str(arc_path), 'password': 'temp123', 'remember': False})
    assert ok.status_code == 200
    assert ok.get_json()['remembered'] is False
    assert not (data_home / 'archive_passwords.json').exists()

    assert client.get('/view_file', query_string={'path': join_virtual_path(str(arc_path), '001.png')}).data == img

    # Clearing session memory re-locks it since nothing was persisted
    archive_manager.clear_caches()
    assert client.get('/api/list_files', query_string={'path': str(arc_path)}).get_json()['archiveLocked'] is True


# ---------------------------------------------------------------------------
# 4. get_next_dir & Blindbox seamless integration with archives
# ---------------------------------------------------------------------------

def test_get_next_dir_and_blindbox_include_archives(env_server):
    server, client, shelf, _ = env_server
    img1 = _make_image_bytes('PNG', (10, 20, 30))
    img2 = _make_image_bytes('PNG', (40, 50, 60))

    ch1 = shelf / 'Ch01'
    ch1.mkdir()
    (ch1 / '001.png').write_bytes(img1)

    ch2 = shelf / 'Ch02.cbz'
    with zipfile.ZipFile(ch2, 'w') as zf:
        zf.writestr('001.png', img1)
        zf.writestr('002.png', img2)
        zf.writestr('ComicInfo.xml', '<ComicInfo><Title>第二话压缩包</Title></ComicInfo>'.encode('utf-8'))

    ch3 = shelf / 'Ch03.zip'
    with zipfile.ZipFile(ch3, 'w') as zf:
        zf.writestr('Part1/001.png', img1)
        zf.writestr('Part1/002.png', img2)
        zf.writestr('Part2/001.png', img1)

    ch4 = shelf / 'Ch04'
    ch4.mkdir()
    (ch4 / '001.png').write_bytes(img1)

    # Locked archive should not break blindbox or get_next_dir
    locked = shelf / 'Ch05_locked.cbz'
    locked.write_bytes(_build_winzip_aes_bytes({'001.png': img1, '002.png': img2}, 'secret'))

    fm = server.file_manager
    nxt1 = fm.get_next_dir(str(ch1))
    assert os.path.normcase(os.path.abspath(nxt1)) == os.path.normcase(os.path.abspath(str(ch2)))

    nxt2 = fm.get_next_dir(nxt1)
    assert nxt2.endswith('Ch03.zip::Part1')

    nxt3 = fm.get_next_dir(nxt2)
    assert nxt3.endswith('Ch03.zip::Part2')

    nxt4 = fm.get_next_dir(nxt3)
    assert os.path.normcase(os.path.abspath(nxt4)) == os.path.normcase(os.path.abspath(str(ch4)))

    # Blindbox picks unlocked archives (with metadata) and skips locked archive cleanly
    bb = client.get('/api/blindbox', query_string={'path': str(shelf)})
    assert bb.status_code == 200
    albums = bb.get_json()['albums']
    paths = [a['path'] for a in albums]
    assert any(p.endswith('Ch02.cbz') for p in paths)
    assert any(p.endswith('Ch03.zip::Part1') for p in paths)
    assert not any('Ch05_locked.cbz' in p for p in paths)

    ch2_album = next(a for a in albums if a['path'].endswith('Ch02.cbz'))
    assert ch2_album['display_title'] == '第二话压缩包'

    # Blindbox refresh=1 works directly on a CBZ album
    refreshed = client.get('/api/blindbox', query_string={'path': ch2_album['path'], 'refresh': '1', 'exclude': '1'})
    assert refreshed.status_code == 200
    assert refreshed.get_json()['count'] == 2


def test_ssr_index_spa_jm_view_contract_and_corrupted_password_store(env_server):
    server, client, shelf, data_home = env_server
    img = _make_image_bytes('PNG')
    locked = shelf / 'secret.cbz'
    locked.write_bytes(_build_winzip_aes_bytes({'Vol.01/001.png': img}, 'open123', aes_strength=3))

    # 1. SSR /?path=<locked.cbz> shows inline unlock panel and hides write menus
    locked_page = client.get('/', query_string={'path': str(locked)})
    assert locked_page.status_code == 200
    html_locked = locked_page.get_data(as_text=True)
    assert 'archiveInlineUnlockForm' in html_locked
    assert '只读压缩包' in html_locked
    assert 'browserMoreBtn' not in html_locked

    # 2. /spa?path=<locked.cbz> renders 200 OK
    assert client.get('/spa', query_string={'path': str(locked)}).status_code == 200

    # 3. /jm_view?path=<locked.cbz> passes archive_locked / archive_path / archive_name / images=[]
    captured = {}

    from flask import template_rendered
    def _record(sender, template, context, **extra):
        if template.name == 'jm_view.html':
            captured.update(context.get('data', {}))

    template_rendered.connect(_record, server.app)
    try:
        resp = client.get('/jm_view', query_string={'path': str(locked)})
        assert resp.status_code == 200
    finally:
        template_rendered.disconnect(_record, server.app)

    assert captured['archive_locked'] is True
    assert captured['archive_name'] == 'secret.cbz'
    assert os.path.normcase(os.path.abspath(captured['archive_path'])) == os.path.normcase(os.path.abspath(str(locked)))
    assert captured['images'] == []

    # 4. Corrupted archive_passwords.json is preserved untouched and returns 500
    pwd_file = data_home / 'archive_passwords.json'
    corrupt_raw = '{not valid json'
    pwd_file.write_text(corrupt_raw, encoding='utf-8')
    err_resp = client.post('/api/archive/unlock', json={'path': str(locked), 'password': 'open123', 'remember': True})
    assert err_resp.status_code == 500
    assert err_resp.get_json()['code'] == 'PASSWORD_STORE_ERROR'
    assert pwd_file.read_text(encoding='utf-8') == corrupt_raw
    pwd_file.unlink()

    # 5. Unlock and verify SSR unlocked view shows forget button and breadcrumbs across ::
    assert client.post('/api/archive/unlock', json={'path': str(locked), 'password': 'open123', 'remember': True}).status_code == 200
    sub_page = client.get('/', query_string={'path': join_virtual_path(str(locked), 'Vol.01')})
    assert sub_page.status_code == 200
    html_sub = sub_page.get_data(as_text=True)
    assert 'archiveForgetBtn' in html_sub
    assert 'secret.cbz' in html_sub
    assert 'Vol.01' in html_sub
    assert 'browserMoreBtn' not in html_sub


def test_index_cache_mtime_invalidation_and_lru_bound(tmp_path: Path):
    mgr = ArchiveManager(max_entries=4)
    img = _make_image_bytes('PNG')

    # Create 6 archives -> LRU stays bounded at 4
    paths = []
    for i in range(6):
        p = tmp_path / f'book_{i}.cbz'
        with zipfile.ZipFile(p, 'w') as zf:
            zf.writestr('001.png', img)
        paths.append(p)
        mgr.get_index(str(p))
    assert len(mgr._index_cache) == 4

    # Modify book_5 on disk (new size & mtime) -> index refreshes automatically
    target = paths[-1]
    with zipfile.ZipFile(target, 'w') as zf:
        zf.writestr('001.png', img)
        zf.writestr('002.png', img)
    idx = mgr.get_index(str(target))
    assert sorted(idx.entries_by_path.keys()) == ['001.png', '002.png']


def test_download_zip_original_archive_and_large_dir_temp_cleanup(env_server, monkeypatch: pytest.MonkeyPatch):
    server, client, lib, _ = env_server
    img = _make_image_bytes('PNG', color=(10, 20, 30))

    cbz = lib / 'origin_pack.cbz'
    with zipfile.ZipFile(cbz, 'w', compression=zipfile.ZIP_STORED) as zf:
        zf.writestr('001.png', img)
    original_bytes = cbz.read_bytes()

    # 1. 原压缩包下载不得触发 UnboundLocalError: send_file
    resp = client.get('/api/download_zip', query_string={'path': str(cbz)})
    assert resp.status_code == 200
    assert resp.get_data() == original_bytes

    # 2. 大目录打包使用 TemporaryFile，流关闭后不残留临时文件
    big_dir = lib / 'big_folder'
    big_dir.mkdir()
    (big_dir / '001.png').write_bytes(img)
    (big_dir / '002.png').write_bytes(img)

    isolated_tmp = lib.parent / 'zip_tmp_check'
    isolated_tmp.mkdir()
    monkeypatch.setattr('tempfile.tempdir', str(isolated_tmp))
    monkeypatch.setattr(server, 'ZIP_MEMORY_THRESHOLD', 1)

    with client.get('/api/download_zip', query_string={'path': str(big_dir)}) as r_big:
        assert r_big.status_code == 200
        payload = r_big.get_data()
    with zipfile.ZipFile(io.BytesIO(payload), 'r') as zf:
        assert sorted(zf.namelist()) == ['001.png', '002.png']
    assert list(isolated_tmp.iterdir()) == []


def test_metadata_and_backfill_archive_guards(env_server):
    server, client, lib, _ = env_server
    img = _make_image_bytes('PNG')

    # 父目录已有 meta_jm.yml
    parent_meta = lib / 'meta_jm.yml'
    parent_meta_text = 'album_id: "999999"\nname: "ParentShelf"\n'
    parent_meta.write_text(parent_meta_text, encoding='utf-8')

    # 根层直接含图的 .cbz，自带包内 meta_jm.json
    cbz = lib / 'root_comic.cbz'
    with zipfile.ZipFile(cbz, 'w') as zf:
        zf.writestr('001.png', img)
        zf.writestr('002.png', img)
        zf.writestr('meta_jm.json', json.dumps({'album_id': '123456', 'name': 'InsideArchive'}))
        zf.writestr('Vol1/001.png', img)

    # /api/metadata 对 .cbz 保留压缩包路径，读取包内元数据而非父目录
    meta_resp = client.get('/api/metadata', query_string={'path': str(cbz)})
    assert meta_resp.status_code == 200
    meta_json = meta_resp.get_json()
    assert meta_json['metadata']['name'] == 'InsideArchive'
    assert meta_json['dir_image_count'] == 2

    # /api/metadata/backfill 拦截根层 .cbz 与虚拟路径，返回 403 且绝不覆盖父目录 meta_jm.yml
    for target in (str(cbz), join_virtual_path(str(cbz), 'Vol1')):
        bf = client.post('/api/metadata/backfill', json={'path': target, 'jm_id': '123456'})
        assert bf.status_code == 403
        assert '只读' in bf.get_json()['error']
    assert parent_meta.read_text(encoding='utf-8') == parent_meta_text


@pytest.mark.parametrize('payload', [
    b'\xff\xfe\x00not-utf8',
    b'{"version": 2, "passwords": {}}',
    b'{"legacy_path": "pwd"}',
    b'{"version": 1, "passwords": ["not-a-dict"]}',
    b'{"version": 1, "passwords": {"k": 123}}',
    b'{"version": true, "passwords": {}}',
])
def test_corrupted_archive_passwords_schema_and_non_utf8_preserved(env_server, payload: bytes):
    server, client, lib, data_home = env_server
    img = _make_image_bytes('PNG')

    locked = lib / 'schema_guard.cbz'
    locked.write_bytes(_build_zipcrypto_bytes({'001.png': img}, 'secret'))

    pwd_file = data_home / 'archive_passwords.json'
    pwd_file.write_bytes(payload)

    resp = client.post('/api/archive/unlock', json={'path': str(locked), 'password': 'secret', 'remember': True})
    assert resp.status_code == 500
    assert resp.get_json()['code'] == 'PASSWORD_STORE_ERROR'
    assert pwd_file.read_bytes() == payload


def test_decode_zip_filename_fallback_preserves_cp437_without_collision():
    from jm_view_server.archives import decode_zip_filename

    # 两组在 UTF-8 / GBK / CP932 均无法解码的 CP437 字节（lead byte 后接 0x21 < 0x40），
    # 回退时保留原 zinfo.filename，不产生 \ufffd 碰撞
    raw_a = b'\x81!_a.png'
    raw_b = b'\x82!_b.png'
    zi_a = zipfile.ZipInfo(raw_a.decode('cp437'))
    zi_b = zipfile.ZipInfo(raw_b.decode('cp437'))
    zi_a.flag_bits = 0
    zi_b.flag_bits = 0

    dec_a = decode_zip_filename(zi_a)
    dec_b = decode_zip_filename(zi_b)
    assert dec_a == zi_a.filename
    assert dec_b == zi_b.filename
    assert '\ufffd' not in dec_a
    assert dec_a != dec_b


def test_unencrypted_archive_listing_skips_password_store_reads(env_server, monkeypatch: pytest.MonkeyPatch):
    server, _, lib, _ = env_server
    img = _make_image_bytes('PNG')

    for i in range(4):
        p = lib / f'plain_{i}.cbz'
        with zipfile.ZipFile(p, 'w') as zf:
            zf.writestr('001.png', img)
            zf.writestr('002.png', img)

    reads = {'count': 0}
    orig_read = archive_manager.password_store._read_persisted_unlocked

    def _counting_read():
        reads['count'] += 1
        return orig_read()

    monkeypatch.setattr(archive_manager.password_store, '_read_persisted_unlocked', _counting_read)

    items = server.file_manager.get_files_data(str(lib))
    assert len(items) == 4
    assert reads['count'] == 0

    inner_items = server.file_manager.get_files_data(str(lib / 'plain_0.cbz'))
    assert len(inner_items) == 2
    assert reads['count'] == 0

    # 加密压缩包内多条目枚举：单次列举仅读盘一次（复用缓存，而非 2N 次）
    enc = lib / 'enc_multi.cbz'
    enc.write_bytes(_build_zipcrypto_bytes({
        '001.png': img,
        '002.png': img,
        '003.png': img,
    }, 'pw123'))
    archive_manager.unlock_archive(str(enc), 'pw123', remember=True)
    reads['count'] = 0

    enc_items = server.file_manager.get_files_data(str(enc))
    assert len(enc_items) == 3
    assert all(it['archive_has_password'] and it['archive_has_remembered_password'] for it in enc_items)
    assert reads['count'] <= 1


def test_get_next_dir_nested_multi_volume_archive_and_corrupt_blindbox(env_server):
    server, client, lib, _ = env_server
    img = _make_image_bytes('PNG')

    nested = lib / '01_series.cbz'
    with zipfile.ZipFile(nested, 'w') as zf:
        zf.writestr('Vol1/Ch1/01.png', img)
        zf.writestr('Vol1/Ch2/01.png', img)
        zf.writestr('Vol2/Empty/readme.txt', b'no images')
        zf.writestr('Vol2/Ch1/01.png', img)
        zf.writestr('Vol3/01.png', img)

    next_book = lib / '02_next_book'
    next_book.mkdir()
    (next_book / '01.png').write_bytes(img)

    fm = server.file_manager
    v1c1 = join_virtual_path(str(nested), 'Vol1/Ch1')
    v1c2 = join_virtual_path(str(nested), 'Vol1/Ch2')
    v2c1 = join_virtual_path(str(nested), 'Vol2/Ch1')
    v3 = join_virtual_path(str(nested), 'Vol3')

    assert fm.get_next_dir(v1c1) == v1c2
    assert fm.get_next_dir(v1c2) == v2c1
    assert fm.get_next_dir(v2c1) == v3
    assert os.path.normcase(os.path.abspath(fm.get_next_dir(v3))) == os.path.normcase(os.path.abspath(str(next_book)))

    # 损坏压缩包请求盲盒不得 500，应安全返回 404
    corrupt = lib / 'broken.cbz'
    corrupt.write_bytes(b'not a valid zip file')
    bb_resp = client.get('/api/blindbox', query_string={'path': str(corrupt)})
    assert bb_resp.status_code == 404


def test_file_taxonomy_item_kind_cover_kind_and_shortcuts(env_server, monkeypatch: pytest.MonkeyPatch):
    server, client, lib, _ = env_server
    fm = server.file_manager
    img = _make_image_bytes('PNG')

    # 1. folder / comic_dir / series_dir
    plain_folder = lib / '01_plain_folder'
    plain_folder.mkdir()
    (plain_folder / 'note.txt').write_text('hello', encoding='utf-8')

    comic_dir = lib / '02_single_comic'
    comic_dir.mkdir()
    (comic_dir / '001.png').write_bytes(img)

    meta_comic_dir = lib / '02b_meta_comic'
    meta_comic_dir.mkdir()
    (meta_comic_dir / '001.png').write_bytes(img)
    (meta_comic_dir / 'ComicInfo.xml').write_text('<ComicInfo><Title>带元数据单本</Title></ComicInfo>', encoding='utf-8')

    series_dir = lib / '03_multi_series'
    (series_dir / 'Ch01').mkdir(parents=True)
    (series_dir / 'Ch02').mkdir(parents=True)
    (series_dir / 'Ch01' / '001.png').write_bytes(img)
    (series_dir / 'Ch02' / '001.png').write_bytes(img)

    # 2. archive (plain) & archive_encrypted (locked -> unlocked)
    plain_cbz = lib / '04_plain.cbz'
    with zipfile.ZipFile(plain_cbz, 'w') as zf:
        zf.writestr('001.png', img)
        zf.writestr('ComicInfo.xml', '<ComicInfo><Title>Arch</Title></ComicInfo>')
        zf.writestr('clip.mp4', b'fake-mp4')
        zf.writestr('readme.txt', b'plain')
        zf.writestr('EmptySub/readme.txt', b'empty')
        zf.writestr('NestedSeries/Ep1/001.png', img)
        zf.writestr('NestedSeries/Ep2/001.png', img)

    enc_cbz = lib / '05_secret.cbz'
    enc_cbz.write_bytes(_build_zipcrypto_bytes({'001.png': img}, 'pw789'))

    # 3. image / video / metadata (all 5 canonical names) / plain file
    img_file = lib / '06_cover.png'
    img_file.write_bytes(img)
    video_file = lib / '07_clip.mkv'
    video_file.write_bytes(b'not-real-mkv-still-video-by-ext')
    meta_names = ['ComicInfo.xml', 'meta_jm.yml', 'meta_jm.json', 'metadata.json', 'metadata.opf']
    for mname in meta_names:
        (lib / mname).write_text('{}', encoding='utf-8')
    plain_file = lib / '08_notes.txt'
    plain_file.write_text('plain', encoding='utf-8')

    # 4. Shortcuts (.lnk) pointing to comic_dir, locked archive, video, and missing target
    lnk_comic = lib / '09_to_comic.lnk'
    lnk_locked = lib / '10_to_locked.lnk'
    lnk_video = lib / '11_to_video.lnk'
    lnk_broken = lib / '12_broken.lnk'
    for p in (lnk_comic, lnk_locked, lnk_video, lnk_broken):
        p.write_bytes(b'stub-lnk')

    target_map = {
        os.path.normcase(os.path.abspath(str(lnk_comic))): str(meta_comic_dir),
        os.path.normcase(os.path.abspath(str(lnk_locked))): str(enc_cbz),
        os.path.normcase(os.path.abspath(str(lnk_video))): str(video_file),
        os.path.normcase(os.path.abspath(str(lnk_broken))): str(lib / 'does_not_exist_target'),
    }
    monkeypatch.setattr(
        fm,
        'get_target_path',
        lambda p: target_map.get(os.path.normcase(os.path.abspath(p)), ''),
    )

    items = {it['name']: it for it in fm.get_files_data(str(lib))}

    assert items['01_plain_folder']['item_kind'] == 'folder'
    assert items['01_plain_folder']['cover_kind'] == 'none'
    assert items['01_plain_folder']['shortcut_target_kind'] == ''
    assert items['01_plain_folder']['content_size'] == '5 B'
    assert items['03_multi_series']['content_size'] != ''

    # 普通无元数据含图目录归为 folder，仍保留封面与直接图片总大小（方案 A）
    assert items['02_single_comic']['item_kind'] == 'folder'
    assert items['02_single_comic']['cover_kind'] == 'comic'
    assert items['02_single_comic']['content_size'] != ''

    # 带元数据的含图目录归为 comic_dir，并暴露直接文件总大小
    assert items['02b_meta_comic']['item_kind'] == 'comic_dir'
    assert items['02b_meta_comic']['cover_kind'] == 'comic'
    assert items['02b_meta_comic']['content_size'] != ''

    assert items['03_multi_series']['item_kind'] == 'series_dir'
    assert items['03_multi_series']['cover_kind'] == 'comic'
    assert items['03_multi_series']['chapter_count'] == 2

    assert items['04_plain.cbz']['item_kind'] == 'archive'
    assert items['04_plain.cbz']['cover_kind'] == 'comic'
    assert items['04_plain.cbz']['archive_is_encrypted'] is False
    assert items['04_plain.cbz']['content_size'] == items['04_plain.cbz']['size']
    assert items['04_plain.cbz']['content_size'] != ''

    assert items['05_secret.cbz']['item_kind'] == 'archive_encrypted'
    assert items['05_secret.cbz']['cover_kind'] == 'none'
    assert items['05_secret.cbz']['archive_is_encrypted'] is True
    assert items['05_secret.cbz']['content_size'] == items['05_secret.cbz']['size']

    assert items['06_cover.png']['item_kind'] == 'image'
    assert items['06_cover.png']['cover_kind'] == 'image'

    assert items['07_clip.mkv']['item_kind'] == 'video'
    assert items['07_clip.mkv']['cover_kind'] == 'video'

    for mname in meta_names:
        assert items[mname]['item_kind'] == 'metadata'
        assert items[mname]['cover_kind'] == 'none'

    assert items['08_notes.txt']['item_kind'] == 'file'
    assert items['08_notes.txt']['cover_kind'] == 'none'

    # Shortcuts retain target item_kind/cover_kind and expose shortcut_target_kind
    assert items['09_to_comic.lnk']['is_link'] is True
    assert items['09_to_comic.lnk']['link_broken'] is False
    assert items['09_to_comic.lnk']['item_kind'] == 'comic_dir'
    assert items['09_to_comic.lnk']['cover_kind'] == 'comic'
    assert items['09_to_comic.lnk']['shortcut_target_kind'] == 'comic_dir'

    assert items['10_to_locked.lnk']['is_link'] is True
    assert items['10_to_locked.lnk']['item_kind'] == 'archive_encrypted'
    assert items['10_to_locked.lnk']['cover_kind'] == 'none'
    assert items['10_to_locked.lnk']['shortcut_target_kind'] == 'archive_encrypted'

    assert items['11_to_video.lnk']['is_link'] is True
    assert items['11_to_video.lnk']['item_kind'] == 'video'
    assert items['11_to_video.lnk']['cover_kind'] == 'video'
    assert items['11_to_video.lnk']['shortcut_target_kind'] == 'video'

    assert items['12_broken.lnk']['is_link'] is True
    assert items['12_broken.lnk']['link_broken'] is True
    assert items['12_broken.lnk']['item_kind'] == 'file'
    assert items['12_broken.lnk']['cover_kind'] == 'none'
    assert items['12_broken.lnk']['shortcut_target_kind'] == 'missing'

    # Virtual archive entries carry matching item_kind/cover_kind
    inner = {it['name']: it for it in fm.get_files_data(str(plain_cbz))}
    assert inner['001.png']['item_kind'] == 'image'
    assert inner['001.png']['cover_kind'] == 'image'
    assert inner['001.png']['content_size'] == inner['001.png']['size']
    assert inner['ComicInfo.xml']['item_kind'] == 'metadata'
    assert inner['clip.mp4']['item_kind'] == 'video'
    assert inner['clip.mp4']['cover_kind'] == 'none'
    assert inner['readme.txt']['item_kind'] == 'file'
    assert inner['EmptySub']['item_kind'] == 'folder'
    assert inner['NestedSeries']['item_kind'] == 'series_dir'
    assert inner['NestedSeries']['cover_kind'] == 'comic'

    # SSR page exposes data-item-kind / data-cover-kind / data-is-link and merged locked badge
    root_html = client.get('/', query_string={'path': str(lib)}).get_data(as_text=True)
    for kind in ('folder', 'comic_dir', 'series_dir', 'archive', 'archive_encrypted', 'image', 'video', 'metadata', 'file'):
        assert f'data-item-kind="{kind}"' in root_html
    assert 'data-cover-kind="video"' in root_html
    assert 'data-is-link="1"' in root_html
    assert 'archive-lock-badge' not in root_html
    assert 'card-format-badge card-archive-badge is-locked' in root_html
    assert 'card-format-badge card-meta-badge is-meta' in root_html
    assert 'card-format-badge is-neutral' in root_html
    assert 'chapter-stack-ico' in root_html

    # Unlock encrypted archive -> item_kind becomes 'archive' while archive_is_encrypted stays True
    assert client.post('/api/archive/unlock', json={'path': str(enc_cbz), 'password': 'pw789', 'remember': True}).status_code == 200
    unlocked_info = fm.build_one_path_info(str(enc_cbz))
    assert unlocked_info['item_kind'] == 'archive'
    assert unlocked_info['cover_kind'] == 'comic'
    assert unlocked_info['archive_locked'] is False
    assert unlocked_info['archive_is_encrypted'] is True

    # Inside archive: standalone #archiveStatusBar banner is removed; compact breadcrumb badge + forget button shown
    inside_html = client.get('/', query_string={'path': str(enc_cbz)}).get_data(as_text=True)
    assert 'archiveStatusBar' not in inside_html
    assert 'archiveCrumbStatus' in inside_html
    assert '只读 CBZ' in inside_html
    assert 'archiveForgetBtn' in inside_html


