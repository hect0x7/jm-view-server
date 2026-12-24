"""Request-level and filesystem guards shared by privileged routes."""
import os

from flask import abort, request

from . import runtime

LOOPBACK_ADDRS = ('127.0.0.1', '::1')


def is_loopback_request() -> bool:
    """True when the current Flask request comes from this machine."""
    return request.remote_addr in LOOPBACK_ADDRS


def require_loopback() -> None:
    """Abort with 403 unless the current request is same-site loopback."""
    if not is_loopback_request():
        abort(403)
    fetch_site = (request.headers.get('Sec-Fetch-Site') or '').strip().lower()
    if fetch_site == 'cross-site':
        abort(403)


def is_within_data_home(path) -> bool:
    """True when ``path`` resolves to ``runtime.data_home()`` or inside it."""
    if not path:
        return False
    try:
        raw = os.fspath(path)
    except TypeError:
        return False
    if isinstance(raw, bytes):
        raw = os.fsdecode(raw)
    if not isinstance(raw, str) or not raw:
        return False
    home = str(runtime.data_home())
    for resolver in (os.path.realpath, os.path.abspath):
        try:
            norm_home = os.path.normcase(resolver(os.path.abspath(home)))
            norm_cand = os.path.normcase(resolver(os.path.abspath(raw)))
            if os.path.commonpath([norm_home, norm_cand]) == norm_home:
                return True
        except (ValueError, OSError):
            continue
    return False
