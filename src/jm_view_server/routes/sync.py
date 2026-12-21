"""Authenticated sync APIs; only a loopback client may change server policy."""
import os
from flask import jsonify, request
from ..sync import MAX_BODY_BYTES, SyncConflictError, SyncDisabledError, SyncDataError, validate_entry


def _is_path_within_root(path_str: str, root_dir: str) -> bool:
    if not path_str or not root_dir:
        return False
    try:
        norm_root = os.path.normcase(os.path.realpath(os.path.abspath(root_dir)))
        norm_cand = os.path.normcase(os.path.realpath(os.path.abspath(path_str)))
        return os.path.commonpath([norm_root, norm_cand]) == norm_root
    except (ValueError, OSError):
        return False


class SyncRoutesMixin:
    def _sync_root_dir(self):
        return self.app.config.get('ROOT_DIR') or self.file_manager.default_path

    def _entry_within_root(self, key: str, entry, root_dir: str) -> bool:
        if not isinstance(key, str) or ':' not in key:
            return True
        kind, identity = key.split(':', 1)
        if kind == 'preference':
            return True
        if kind not in ('bookmark', 'progress', 'sequence'):
            return True
        if not _is_path_within_root(identity, root_dir):
            return False
        value = entry.get('value') if isinstance(entry, dict) else None
        if not isinstance(value, dict):
            return True
        if kind == 'bookmark':
            return _is_path_within_root(value.get('path', ''), root_dir)
        if kind == 'progress':
            return _is_path_within_root(value.get('image', ''), root_dir)
        if kind == 'sequence':
            items = value.get('items')
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get('type') == 'page':
                        if not _is_path_within_root(item.get('path', ''), root_dir):
                            return False
        return True

    def _filter_sync_state(self, state):
        """过滤掉不在当前共享根目录（ROOT_DIR）内的路径类同步条目，防止跨库路径泄漏。"""
        root_dir = self._sync_root_dir()
        if not root_dir or not isinstance(state, dict) or not isinstance(state.get('entries'), dict):
            return state
        filtered = {
            key: entry
            for key, entry in state['entries'].items()
            if self._entry_within_root(key, entry, root_dir)
        }
        return {**state, 'entries': filtered}

    @staticmethod
    def _sync_editable():
        return request.remote_addr in ('127.0.0.1', '::1')

    def _sync_body(self):
        # A bound read also limits chunked requests lacking Content-Length.
        if request.content_length is not None and request.content_length > MAX_BODY_BYTES:
            raise ValueError('同步请求过大')
        raw = request.stream.read(MAX_BODY_BYTES + 1)
        if len(raw) > MAX_BODY_BYTES:
            raise ValueError('同步请求过大')
        import json
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeError):
            raise ValueError('需要有效的 JSON 请求') from None
        if not isinstance(body, dict):
            raise ValueError('需要有效的 JSON 对象')
        return body

    def _sync_response(self, operation):
        if not self.verify():
            return jsonify({'error': 'Unauthorized'}), 401
        try:
            response = jsonify(operation())
            response.headers['Cache-Control'] = 'no-store'
            return response
        except SyncDisabledError as error:
            return jsonify({'error': str(error)}), 403
        except SyncConflictError as error:
            return jsonify({'error': str(error), 'conflicts': error.conflicts}), 409
        except SyncDataError as error:
            return jsonify({'error': str(error)}), 500
        except ValueError as error:
            # Request validation errors are raised before touching persistence.
            return jsonify({'error': str(error)}), 400
        except OSError:
            return jsonify({'error': '无法读写同步资料，请检查资料文件与访问权限'}), 500

    def api_sync_config(self):
        def operation():
            editable = self._sync_editable()
            if request.method == 'PUT':
                if not editable:
                    raise SyncDisabledError('只能在服务器电脑上修改同步范围')
                config = self.sync_manager.set_config(self._sync_body())
            else:
                config = self.sync_manager.get_config()
            return {**config, 'editable': editable}
        return self._sync_response(operation)

    def _filter_sync_changes(self, changes):
        """
        在写入 patch_state 前剔除不在当前共享根目录（ROOT_DIR）内的路径类变更，
        避免越界记录落盘并在下次同步时触发 409 冲突。
        返回 (allowed_changes, dropped_scopes)。格式/数量非法时原样交回 patch_state 报 400。
        """
        root_dir = self._sync_root_dir()
        if not root_dir or not isinstance(changes, list) or not 1 <= len(changes) <= 100:
            return changes, []
        allowed = []
        dropped_scopes = []
        seen_keys = set()
        for change in changes:
            if not isinstance(change, dict) or set(change) != {'key', 'value', 'base_revision'}:
                return changes, []
            base = change['base_revision']
            if type(base) is not int or base < 0:
                return changes, []
            canonical_key, scope, canonical_value = validate_entry(change['key'], change['value'])
            if canonical_key in seen_keys:
                return changes, []
            seen_keys.add(canonical_key)
            if self._entry_within_root(canonical_key, {'value': canonical_value}, root_dir):
                allowed.append(change)
            else:
                dropped_scopes.append(scope)
        return allowed, dropped_scopes

    def api_sync_state(self):
        def operation():
            if request.method == 'POST':
                body = self._sync_body()
                if set(body) != {'changes'}:
                    raise ValueError('需要 changes 同步变更列表')
                allowed_changes, dropped_scopes = self._filter_sync_changes(body['changes'])
                if dropped_scopes:
                    config = self.sync_manager.get_config()
                    if not config['enabled']:
                        raise SyncDisabledError('服务器未开启跨设备同步')
                    if any(not config['scopes'].get(scope, False) for scope in dropped_scopes):
                        raise SyncDisabledError('服务器未允许同步该范围')
                    if not allowed_changes:
                        return self._filter_sync_state(self.sync_manager.get_state())
                return self._filter_sync_state(self.sync_manager.patch_state(allowed_changes))
            return self._filter_sync_state(self.sync_manager.get_state())
        return self._sync_response(operation)
