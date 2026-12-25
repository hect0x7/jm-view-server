import os
from urllib.parse import quote

from .. import common
from flask import abort, jsonify, redirect, render_template, request, Response, send_file
from send2trash import send2trash

from ..archives import (
    ARCHIVE_READONLY_ERROR,
    ArchiveError,
    ArchiveInvalidError,
    ArchivePasswordRequiredError,
    ArchivePasswordStoreError,
    ArchiveWrongPasswordError,
    InvalidArchivePathError,
    archive_manager,
    is_archive_file,
    is_virtual_archive_path,
    join_virtual_path,
    parse_archive_path,
    resolve_archive_navigation_path,
    split_virtual_path,
)
from ..driver import get_lan_ip
from ..metadata import attach_episode_local_paths


def _win_strip_trailing_dots_spaces(path_str: str) -> str:
    drive, tail = os.path.splitdrive(path_str)
    parts = [seg.rstrip(' .') or seg for seg in tail.replace('/', '\\').split('\\')]
    return drive + '\\'.join(parts)


def is_protected_data_path(path_str) -> bool:
    """判断路径是否指向应用内部数据目录（``runtime.data_home()``）或其子路径。

    阻断局域网或未授权文件接口读/写/上传/删除 ``desktop.json``、``instance.json``、
    ``update_settings.json``、``update_cache.json`` 与 ``updates/`` 等信任状态文件。
    """
    if not isinstance(path_str, str) or not path_str.strip() or '\x00' in path_str:
        return False
    data_env = os.environ.get('JMV_DATA_HOME', '').strip()
    data_dir = os.path.expanduser(data_env) if data_env else os.path.join(os.path.expanduser('~'), '.jm_view_server')
    data_abs = os.path.abspath(data_dir)
    data_roots = {
        os.path.normcase(data_abs),
        os.path.normcase(os.path.realpath(data_abs)),
    }
    raw_path = path_str.split('::', 1)[0] if '::' in path_str else path_str
    raw_variants = [raw_path, os.path.expanduser(raw_path)]
    if os.name == 'nt':
        raw_variants.append(_win_strip_trailing_dots_spaces(raw_path))
    candidates = set()
    for item in raw_variants:
        abs_item = os.path.abspath(item)
        candidates.add(os.path.normcase(abs_item))
        candidates.add(os.path.normcase(os.path.realpath(abs_item)))
    for root in data_roots:
        for cand in candidates:
            try:
                if os.path.commonpath([root, cand]) == root:
                    return True
            except ValueError:
                continue
    return False


_DATA_DIR_DENIED = 'Permission denied: Cannot access internal application data directory.'


class FileRoutesMixin:
    def spa_view(self):
        """
        [New] V2 SPA Interface (PC Only)
        """
        if not self.verify():
            return redirect('/login')

        # 获取路径参数，如果为空则使用默认路径
        path = request.args.get('path', None)
        if path is None:
            path = self.file_manager.default_path
        path = resolve_archive_navigation_path(path)
        if is_protected_data_path(path):
            return abort(403)

        try:
            parsed_archive = parse_archive_path(path)
        except InvalidArchivePathError:
            return abort(400)

        if parsed_archive is not None:
            archive_path, inner_path = parsed_archive
            if is_protected_data_path(archive_path):
                return abort(403)
            path = join_virtual_path(archive_path, inner_path)
        else:
            if is_virtual_archive_path(path):
                return abort(404)
            path = os.path.abspath(path)
            if is_protected_data_path(path):
                return abort(403)
            path = common.fix_filepath(path)

            if common.file_not_exists(path):
                return abort(404)

        display_host = self.get_display_host(get_lan_ip)
        port = self.extra.get('port', self.DEFAULT_PORT)
        return render_template('index_spa.html',
                               data={
                                   'currentPath': path,
                                   'defaultPath': self.file_manager.default_path,
                                   'drivers': self.file_manager.DRIVERS_LIST,
                                   'lan_ip': display_host,
                                   'port': port,
                                   'server_addr': self.format_server_addr(display_host, port),
                                   'lan_url': self.format_http_url(display_host, port),
                               },
                               randomArg=self.url_random_arg())

    def api_list_files(self):
        """
        [New] API: List files in directory
        """
        if not self.verify():
            return abort(403)

        raw_path = request.args.get('path', self.file_manager.default_path)
        raw_path = resolve_archive_navigation_path(raw_path)
        if is_protected_data_path(raw_path):
            return jsonify({'error': _DATA_DIR_DENIED}), 403

        try:
            parsed_archive = parse_archive_path(raw_path)
        except InvalidArchivePathError:
            return jsonify({'error': '无效的压缩包路径'}), 400

        if parsed_archive is not None:
            archive_path, inner_path = parsed_archive
            if is_protected_data_path(archive_path):
                return jsonify({'error': _DATA_DIR_DENIED}), 403
            canonical_path = join_virtual_path(archive_path, inner_path)
            archive_name = os.path.basename(archive_path)
            try:
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                return jsonify({'error': '无法读取压缩包，文件可能已损坏'}), 400

            locked = archive_manager.is_locked(archive_path)
            if locked:
                return jsonify({
                    'currentPath': canonical_path,
                    'files': [],
                    'default_sort_field': 'name',
                    'default_sort_dir': 'asc',
                    'currentMeta': None,
                    'currentCanJmView': False,
                    'currentDirImageCount': 0,
                    'isArchive': True,
                    'isReadOnly': True,
                    'archiveLocked': True,
                    'archivePath': archive_path,
                    'archiveName': archive_name,
                    'archiveHasPassword': False,
                    'archiveHasRememberedPassword': False,
                })

            if inner_path not in index.dirs:
                return jsonify({'error': 'Path not found'}), 404

            files_data, default_sort_field, default_sort_dir = self.file_manager.get_files_data_with_sort(
                canonical_path, update_current=False
            )
            current_meta = attach_episode_local_paths(
                self.file_manager.metadata_store.read_dir_metadata(canonical_path),
                canonical_path,
                metadata_store=self.file_manager.metadata_store,
            )
            return jsonify({
                'currentPath': canonical_path,
                'files': files_data,
                'default_sort_field': default_sort_field,
                'default_sort_dir': default_sort_dir,
                'currentMeta': current_meta,
                'currentCanJmView': self.file_manager.check_dir_can_open_jm_view(canonical_path),
                'currentDirImageCount': self.file_manager.count_dir_images(canonical_path),
                'isArchive': True,
                'isReadOnly': True,
                'archiveLocked': False,
                'archivePath': archive_path,
                'archiveName': archive_name,
                'archiveHasPassword': archive_manager.has_password(archive_path),
                'archiveHasRememberedPassword': archive_manager.has_remembered_password(archive_path),
            })

        if is_virtual_archive_path(raw_path):
            return jsonify({'error': 'Path not found'}), 404

        path = os.path.abspath(raw_path)
        if is_protected_data_path(path):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        path = common.fix_filepath(path)

        if common.file_not_exists(path):
            return jsonify({'error': 'Path not found'}), 404

        files_data, default_sort_field, default_sort_dir = self.file_manager.get_files_data_with_sort(
            path, update_current=False
        )
        current_meta = attach_episode_local_paths(
            self.file_manager.metadata_store.read_dir_metadata(path),
            path,
            metadata_store=self.file_manager.metadata_store,
        )
        return jsonify({
            'currentPath': path,
            'files': files_data,
            'default_sort_field': default_sort_field,
            'default_sort_dir': default_sort_dir,
            'currentMeta': current_meta,
            'currentCanJmView': self.file_manager.check_dir_can_open_jm_view(path),
            'currentDirImageCount': self.file_manager.count_dir_images(path),
            'isArchive': False,
            'isReadOnly': False,
            'archiveLocked': False,
            'archivePath': '',
            'archiveName': '',
            'archiveHasPassword': False,
            'archiveHasRememberedPassword': False,
        })

    def api_album_images(self):
        """
        [New] API: Get images for an album
        """
        if not self.verify():
            return abort(403)

        path = request.args.get('path', None)
        if not path:
            return jsonify({'error': 'Path required'}), 400
        if is_protected_data_path(path):
            return jsonify({'error': _DATA_DIR_DENIED}), 403

        try:
            parsed_archive = parse_archive_path(path)
        except InvalidArchivePathError:
            return jsonify({'error': '无效的压缩包路径'}), 400

        if parsed_archive is not None:
            archive_path, inner_path = parsed_archive
            if is_protected_data_path(archive_path):
                return jsonify({'error': _DATA_DIR_DENIED}), 403
            archive_name = os.path.basename(archive_path)
            try:
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                return jsonify({'error': '无法读取压缩包'}), 400
            if archive_manager.is_locked(archive_path):
                return jsonify({
                    'error': '压缩包已加密，请先解锁',
                    'code': 'ARCHIVE_LOCKED',
                    'archivePath': archive_path,
                    'archiveName': archive_name,
                }), 403
            if inner_path in index.entries_by_path:
                inner_path = index.entries_by_path[inner_path].parent_dir
            if inner_path not in index.dirs:
                return jsonify({'error': 'Path not found'}), 404
            target_path = join_virtual_path(archive_path, inner_path)
            if not self.file_manager.check_dir_can_open_jm_view(target_path):
                first_readable = self.file_manager.find_first_readable_archive_dir(archive_path, inner_path)
                if first_readable:
                    target_path = first_readable
            images = self.file_manager.get_jm_view_images(target_path)
            return jsonify({
                'title': self.file_manager._entry_basename(target_path),
                'images': images,
                'metadata': self.file_manager.metadata_store.read_dir_metadata(target_path),
            })

        if is_virtual_archive_path(path):
            return jsonify({'error': 'Path not found'}), 404

        path = os.path.abspath(path)
        if is_protected_data_path(path):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if common.file_not_exists(path):
            return jsonify({'error': 'Path not found'}), 404

        images = self.file_manager.get_jm_view_images(path)
        return jsonify({
            'title': common.of_file_name(path),
            'images': images,
            'metadata': self.file_manager.metadata_store.read_dir_metadata(path),
        })

    def api_open_file(self):
        """
        [New] API: Open file/folder in Explorer
        """
        if not self.verify():
            return abort(403)

        path = request.args.get('path', None)
        if not path:
           return jsonify({'error': 'Path required'}), 400
        if is_protected_data_path(path):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if is_virtual_archive_path(path):
            return jsonify({'error': ARCHIVE_READONLY_ERROR}), 400

        return self.open_directory(path) or jsonify({'status': 'ok'})

    def api_archive_unlock(self):
        """API: 校验密码并解锁加密压缩包，按需持久化记忆。"""
        if not self.verify():
            return abort(403)

        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            body = {
                'path': request.values.get('path'),
                'password': request.values.get('password'),
                'remember': request.values.get('remember', 'true'),
            }

        raw_path = body.get('path')
        password = body.get('password')
        raw_remember = body.get('remember', True)
        if isinstance(raw_remember, str):
            remember = raw_remember.strip().lower() not in ('0', 'false', 'no', 'off', '')
        else:
            remember = bool(raw_remember)

        if not isinstance(raw_path, str) or not raw_path.strip() or '\x00' in raw_path:
            return jsonify({'error': '需要有效的压缩包路径'}), 400
        if is_protected_data_path(raw_path):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if not isinstance(password, str) or password == '':
            return jsonify({'error': '请输入解压密码', 'code': 'PASSWORD_REQUIRED'}), 400

        try:
            parsed = parse_archive_path(raw_path)
        except InvalidArchivePathError:
            return jsonify({'error': '无效的压缩包路径'}), 400
        if parsed is None:
            return jsonify({'error': '压缩包不存在'}), 404

        archive_path, _ = parsed
        if is_protected_data_path(archive_path):
            return jsonify({'error': _DATA_DIR_DENIED}), 403

        try:
            remembered = archive_manager.unlock_archive(archive_path, password, remember=remember)
        except ArchiveWrongPasswordError:
            return jsonify({'error': '密码错误，请重试', 'code': 'WRONG_PASSWORD'}), 400
        except (ArchiveInvalidError, ArchiveError) as exc:
            if isinstance(exc, ArchivePasswordStoreError):
                return jsonify({'error': str(exc), 'code': 'PASSWORD_STORE_ERROR'}), 500
            return jsonify({'error': f'无法解锁压缩包: {exc}', 'code': 'INVALID_ARCHIVE'}), 400

        self.file_manager.metadata_store.invalidate(archive_path)
        return jsonify({
            'status': 'ok',
            'remembered': remembered,
            'archivePath': archive_path,
        })

    def api_archive_forget(self):
        """API: 清除指定压缩包的记忆密码与会话解锁态。"""
        if not self.verify():
            return abort(403)

        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            body = {'path': request.values.get('path')}

        raw_path = body.get('path')
        if not isinstance(raw_path, str) or not raw_path.strip() or '\x00' in raw_path:
            return jsonify({'error': '需要有效的压缩包路径'}), 400
        if is_protected_data_path(raw_path):
            return jsonify({'error': _DATA_DIR_DENIED}), 403

        try:
            archive_path, _, _ = split_virtual_path(raw_path)
        except InvalidArchivePathError:
            return jsonify({'error': '无效的压缩包路径'}), 400
        archive_path = os.path.abspath(archive_path).replace('\\', '/')
        if is_protected_data_path(archive_path):
            return jsonify({'error': _DATA_DIR_DENIED}), 403

        try:
            archive_manager.forget_password(archive_path)
        except ArchivePasswordStoreError as exc:
            return jsonify({'error': str(exc), 'code': 'PASSWORD_STORE_ERROR'}), 500

        self.file_manager.metadata_store.invalidate(archive_path)
        return jsonify({'status': 'ok', 'archivePath': archive_path})

    # ===== 安全护栏（写操作复用） =====

    def _guard_dangerous_path(self, path):
        """
        写操作（删除/重命名/移动/新建）通用安全护栏。
        返回规范化后的绝对路径；若命中危险规则则返回 (None, (错误消息, 状态码))。
        护栏：禁压缩包内部虚拟路径、禁盘符根、禁默认共享根本身、禁 Windows 关键系统目录。
        """
        if is_virtual_archive_path(path):
            return None, (ARCHIVE_READONLY_ERROR, 403)

        path_abs = os.path.realpath(os.path.abspath(path))
        path_norm = os.path.normcase(path_abs)

        # 1. 绝对禁止操作盘符根目录（如 C:\, D:\, 或 unix 根 /），防止毁灭整盘数据
        drive, tail = os.path.splitdrive(path_abs)
        if not tail or tail.strip(r'\/') == '':
            return None, ('Permission denied: Cannot operate on drive root directory.', 403)

        # 2. 禁止操作默认共享根目录本身
        default_root_norm = os.path.normcase(os.path.realpath(os.path.abspath(self.file_manager.default_path)))
        if path_norm == default_root_norm:
            return None, ('Permission denied: Cannot operate on default shared root folder.', 403)

        # 2.5 绝对禁止触碰应用内部数据目录（~/.jm_view_server / JMV_DATA_HOME）
        if is_protected_data_path(path) or is_protected_data_path(path_abs):
            return None, (_DATA_DIR_DENIED, 403)

        # 3. 绝对防线，严禁触碰任何 Windows 关键系统盘敏感目录
        system_roots = [
            os.path.normcase(r'C:\Windows'),
            os.path.normcase(r'C:\Program Files'),
            os.path.normcase(r'C:\Program Files (x86)'),
            os.path.normcase(r'C:\Users'),
        ]
        if any(path_norm.startswith(sys_root) for sys_root in system_roots):
            return None, ('Permission denied: Cannot operate on critical system directories.', 403)

        # 4. Android 关键根挂载点/系统根精确保护（允许操作 /storage/emulated/0/... 下的子目录）
        if os.name != 'nt':
            android_protected_roots = {
                '/storage', '/storage/emulated', '/storage/emulated/0',
                '/sdcard', '/system', '/vendor', '/data', '/proc', '/dev',
            }
            normalized_unix = path_norm.replace('\\', '/').rstrip('/') or '/'
            if normalized_unix in android_protected_roots:
                return None, ('Permission denied: Cannot operate on critical system directories.', 403)

        return path_abs, None

    def _recycle_path(self, path_abs):
        """将文件/目录移入系统回收站；Android 存储层报错时降级到 .jm_trash。"""
        try:
            send2trash(path_abs)
        except OSError:
            from ..driver import is_android, android_move_to_trash
            if not is_android():
                raise
            android_move_to_trash(path_abs, self.file_manager.default_path)

    @staticmethod
    def _valid_name(name):
        """校验文件名/文件夹名：非空、不含路径分隔符、不是 . / .."""
        if not name or name in ('.', '..'):
            return False
        if '/' in name or '\\' in name:
            return False
        return True

    def api_delete_path(self):
        """
        API: Move a file or folder to the server computer's recycle bin.
        """
        if not self.verify():
            return abort(403)

        path = request.values.get('path', None)
        if not path:
            return jsonify({'error': 'Path required'}), 400

        path_abs, err = self._guard_dangerous_path(path)
        if err:
            return jsonify({'error': err[0]}), err[1]

        # 安全校验解析目标路径，但回收时保留用户选择的链接本身。
        path_abs = os.path.abspath(path)
        if not os.path.lexists(path_abs):
            return jsonify({'error': 'Path not found'}), 404

        try:
            self._recycle_path(path_abs)
            if path_abs.lower().endswith(('.zip', '.cbz')):
                archive_manager.invalidate(path_abs)
                self.file_manager.metadata_store.invalidate(path_abs)
            return jsonify({'status': 'ok'})
        except Exception as e:
            return jsonify({'error': f'移入回收站失败: {e}'}), 500

    # ===== 打包下载 / 文件管理 / 批量操作 =====

    # 打包下载阈值：累计图片小于此值走内存 BytesIO，否则写临时文件。
    # 做成类常量便于测试临时调低以覆盖“大目录走临时文件”分支。
    ZIP_MEMORY_THRESHOLD = 200 * 1024 * 1024  # 200MB

    def api_download_zip(self):
        """
        [New] API: 把目录下的图片打包成 zip 流式下载。
        小目录（<ZIP_MEMORY_THRESHOLD）内存打包，大目录写临时文件后 send_file 并在响应后清理。
        """
        if not self.verify():
            return abort(403)

        path = request.args.get('path', None)
        if not path:
            return jsonify({'error': 'Path required'}), 400
        if is_protected_data_path(path):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if is_virtual_archive_path(path):
            return jsonify({'error': ARCHIVE_READONLY_ERROR}), 400
        if is_archive_file(path):
            archive_abs = os.path.realpath(os.path.abspath(path))
            if is_protected_data_path(archive_abs):
                return jsonify({'error': _DATA_DIR_DENIED}), 403
            return send_file(
                archive_abs,
                mimetype='application/zip',
                as_attachment=True,
                download_name=os.path.basename(archive_abs),
            )

        path_abs = os.path.realpath(os.path.abspath(path))
        if is_protected_data_path(path_abs):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if common.file_not_exists(path_abs) or not os.path.isdir(path_abs):
            return jsonify({'error': 'Directory not found'}), 404

        # 收集目录下的图片文件（仅当前层，与看本一致），并附带目录内已识别的元数据文件
        images = []
        total = 0
        for f in self.file_manager.files_of_dir_safe(path_abs):
            if not self.file_manager.is_image_file(f):
                continue
            try:
                total += os.path.getsize(f)
            except OSError:
                continue
            images.append(f)

        if not images:
            return jsonify({'error': 'No image files in directory'}), 404

        meta_files = self.file_manager.metadata_store.find_metadata_files(path_abs)
        for mf in meta_files:
            try:
                total += os.path.getsize(mf)
            except OSError:
                continue

        import zipfile
        zip_name = common.of_file_name(path_abs) + '.zip'

        # 逐个写入并跳过读不了的文件（权限/损坏），避免单个坏文件让整个打包 500。
        def _write_images(zf):
            added = 0
            for f in images:
                try:
                    zf.write(f, arcname=common.of_file_name(f))
                    added += 1
                except (OSError, PermissionError):
                    continue
            if added:
                for mf in meta_files:
                    try:
                        zf.write(mf, arcname=common.of_file_name(mf))
                    except (OSError, PermissionError):
                        continue
            return added

        if total < self.ZIP_MEMORY_THRESHOLD:
            # 小目录：内存打包
            import io
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
                added = _write_images(zf)
            if not added:
                return jsonify({'error': '没有可读取的图片（可能无权限或文件损坏）'}), 422
            buf.seek(0)
            return Response(
                buf.getvalue(),
                mimetype='application/zip',
                headers={'Content-Disposition': f'attachment; filename="{quote(zip_name)}"'},
            )

        # 大目录：写匿名临时文件，流关闭后自动释放删除（避免 Windows 句柄占用导致残留）
        import tempfile
        tmp_file = tempfile.TemporaryFile()
        try:
            with zipfile.ZipFile(tmp_file, 'w', zipfile.ZIP_DEFLATED) as zf:
                added = _write_images(zf)
        except Exception:
            tmp_file.close()
            raise
        if not added:
            tmp_file.close()
            return jsonify({'error': '没有可读取的图片（可能无权限或文件损坏）'}), 422

        tmp_file.seek(0)
        return send_file(
            tmp_file,
            mimetype='application/zip',
            as_attachment=True,
            download_name=zip_name,
            conditional=False,
        )

    def api_rename(self):
        """[New] API: 同目录重命名。body: path, new_name"""
        if not self.verify():
            return abort(403)

        path = request.values.get('path', None)
        new_name = request.values.get('new_name', None)
        if not path or new_name is None:
            return jsonify({'error': 'path and new_name required'}), 400
        if not self._valid_name(new_name):
            return jsonify({'error': 'Invalid new_name'}), 400

        path_abs, err = self._guard_dangerous_path(path)
        if err:
            return jsonify({'error': err[0]}), err[1]
        if not os.path.exists(path_abs):
            return jsonify({'error': 'Path not found'}), 404

        dst = os.path.join(os.path.dirname(path_abs), new_name)
        if is_protected_data_path(dst):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if os.path.exists(dst):
            return jsonify({'error': 'Target name already exists'}), 409
        try:
            os.rename(path_abs, dst)
            if path_abs.lower().endswith(('.zip', '.cbz')) or dst.lower().endswith(('.zip', '.cbz')):
                archive_manager.invalidate(path_abs)
                archive_manager.invalidate(dst)
                self.file_manager.metadata_store.invalidate(path_abs)
            return jsonify({'status': 'ok', 'path': dst})
        except Exception as e:
            return jsonify({'error': f'Rename failed: {e}'}), 500

    def api_mkdir(self):
        """[New] API: 新建文件夹。body: parent, name"""
        if not self.verify():
            return abort(403)

        parent = request.values.get('parent', None)
        name = request.values.get('name', None)
        if not parent or name is None:
            return jsonify({'error': 'parent and name required'}), 400
        if not self._valid_name(name):
            return jsonify({'error': 'Invalid name'}), 400

        if is_protected_data_path(parent):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if is_virtual_archive_path(parent) or is_archive_file(parent):
            return jsonify({'error': ARCHIVE_READONLY_ERROR}), 403
        parent_abs = os.path.realpath(os.path.abspath(parent))
        if is_protected_data_path(parent_abs):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if not os.path.isdir(parent_abs):
            return jsonify({'error': 'Parent directory not found'}), 404

        target = os.path.join(parent_abs, name)
        if is_protected_data_path(target):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if os.path.exists(target):
            return jsonify({'error': 'Directory already exists'}), 409
        try:
            os.makedirs(target)
            return jsonify({'status': 'ok', 'path': target})
        except Exception as e:
            return jsonify({'error': f'Mkdir failed: {e}'}), 500

    def api_move(self):
        """[New] API: 移动到目标目录。body: src, dst_dir"""
        if not self.verify():
            return abort(403)

        src = request.values.get('src', None)
        dst_dir = request.values.get('dst_dir', None)
        if not src or not dst_dir:
            return jsonify({'error': 'src and dst_dir required'}), 400

        src_abs, err = self._guard_dangerous_path(src)
        if err:
            return jsonify({'error': err[0]}), err[1]
        if is_protected_data_path(dst_dir):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if is_virtual_archive_path(dst_dir) or is_archive_file(dst_dir):
            return jsonify({'error': ARCHIVE_READONLY_ERROR}), 403
        dst_dir_abs = os.path.realpath(os.path.abspath(dst_dir))
        dst_target = os.path.join(dst_dir_abs, os.path.basename(src_abs))
        if is_protected_data_path(dst_dir_abs) or is_protected_data_path(dst_target):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if not os.path.exists(src_abs):
            return jsonify({'error': 'Source not found'}), 404
        if not os.path.isdir(dst_dir_abs):
            return jsonify({'error': 'Target directory not found'}), 404

        try:
            import shutil
            shutil.move(src_abs, dst_dir_abs)
            if src_abs.lower().endswith(('.zip', '.cbz')):
                archive_manager.invalidate(src_abs)
                self.file_manager.metadata_store.invalidate(src_abs)
            return jsonify({'status': 'ok',
                            'path': os.path.join(dst_dir_abs, os.path.basename(src_abs))})
        except Exception as e:
            return jsonify({'error': f'Move failed: {e}'}), 500

    def api_batch_delete(self):
        """[New] API: 批量删除。body: paths（换行分隔或 JSON 数组）。逐个应用危险路径护栏后移入服务器电脑的回收站。"""
        if not self.verify():
            return abort(403)

        raw = request.values.get('paths', None)
        if not raw:
            return jsonify({'error': 'paths required'}), 400

        # 兼容 JSON 数组或换行分隔的多路径
        paths = None
        try:
            import json
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                paths = [str(p) for p in parsed]
        except (ValueError, TypeError):
            pass
        if paths is None:
            paths = [line.strip() for line in raw.splitlines() if line.strip()]
        if any(is_protected_data_path(p) for p in paths):
            return jsonify({'error': _DATA_DIR_DENIED}), 403
        if any(is_virtual_archive_path(p) for p in paths):
            return jsonify({'error': ARCHIVE_READONLY_ERROR}), 403

        succeeded, failed = [], []
        for p in paths:
            path_abs, err = self._guard_dangerous_path(p)
            if err:
                failed.append({'path': p, 'error': err[0]})
                continue
            # 与单项回收一致：不将符号链接的目标移入回收站。
            path_abs = os.path.abspath(p)
            if not os.path.lexists(path_abs):
                failed.append({'path': p, 'error': 'Path not found'})
                continue
            try:
                self._recycle_path(path_abs)
                succeeded.append(p)
            except Exception as e:
                failed.append({'path': p, 'error': f'移入回收站失败: {e}'})

        return jsonify({'status': 'ok', 'succeeded': succeeded, 'failed': failed})
