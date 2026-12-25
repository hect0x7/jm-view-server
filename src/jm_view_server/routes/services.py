import os
from urllib.parse import quote
from flask import abort
from flask import render_template, send_from_directory
from flask import jsonify, redirect, request

from ..driver import get_lan_ip


class ServiceRoutesMixin:
    def api_copy_favorites(self):
        if not self.verify():
            return jsonify({'error': 'Unauthorized'}), 401
        body = request.get_json(silent=True)
        destination = body.get('destination') if isinstance(body, dict) else None
        clear = body.get('clear', False) if isinstance(body, dict) else False
        mode = body.get('mode') if isinstance(body, dict) else None
        if mode is not None and mode not in ('copy', 'copy_clear', 'move'):
            return jsonify({'error': '请选择有效的导出方式'}), 400
        if not isinstance(clear, bool):
            return jsonify({'error': 'clear 必须为布尔值'}), 400
        if (not isinstance(destination, str) or not destination.strip()
                or '\x00' in destination or not os.path.isabs(destination)):
            return jsonify({'error': '请输入服务器电脑上的完整文件夹路径'}), 400
        try:
            return jsonify(self.favorite_manager.copy_images(os.path.abspath(destination.strip()), clear=clear,
                                                            mode=mode, guard=self._guard_dangerous_path))
        except (OSError, ValueError):
            return jsonify({'error': '无法复制，请检查收藏记录、目标路径与读写权限'}), 500

    def api_favorites(self):
        if not self.verify():
            return jsonify({'error': 'Unauthorized'}), 401
        try:
            if request.method == 'GET':
                response = jsonify({'images': self.favorite_manager.list_images()})
                response.headers['Cache-Control'] = 'no-store'
                return response
            body = request.get_json(silent=True)
            path = body.get('path') if isinstance(body, dict) else None
            if not isinstance(path, str) or not path or '\x00' in path or not os.path.isabs(path):
                return jsonify({'error': '需要有效的图片路径'}), 400
            path = os.path.abspath(path)
            favorite = request.method == 'PUT'
            if favorite and (not os.path.isfile(path) or not self.file_manager.is_image_file(path)):
                return jsonify({'error': '图片不存在或格式不支持'}), 400
            self.favorite_manager.set_image(path, favorite)
            return jsonify({'favorite': favorite})
        except (OSError, ValueError):
            return jsonify({'error': '无法读写收藏记录，请检查收藏文件与访问权限'}), 500

    def favorites_page(self):
        if not self.verify():
            return redirect('/login')
        try:
            images = []
            for item in self.favorite_manager.list_images():
                image = {**item, 'name': os.path.basename(item['path']), 'available': False,
                         'parent': os.path.dirname(item['path']),
                         'modified_at': None, 'size_label': '不可用'}
                try:
                    if os.path.isfile(item['path']):
                        stat = os.stat(item['path'])
                        image.update(available=True, modified_at=stat.st_mtime,
                                     size_label=self.file_manager.file_size_format(stat.st_size, 'file') or f'{stat.st_size} B')
                except OSError:
                    pass
                images.append(image)
        except (OSError, ValueError):
            return render_template('favorites.html', images=[], error='无法读取收藏记录',
                                   randomArg=self.url_random_arg()), 500
        return render_template('favorites.html', images=images,
                               available_count=sum(image['available'] for image in images),
                               randomArg=self.url_random_arg())

    def pwa_service_worker(self):
        """从根路径提供 service worker，使其作用域可覆盖整站（/）。"""
        resp = send_from_directory(self.app.static_folder, 'sw.js', mimetype='text/javascript')
        # 允许 sw 控制根作用域（默认作用域受脚本所在路径限制）
        resp.headers['Service-Worker-Allowed'] = '/'
        resp.headers['Cache-Control'] = 'no-cache'
        return resp

    def pwa_manifest(self):
        """从根路径提供 manifest（start_url=/，作用域根），方便安装到主屏。"""
        return send_from_directory(self.app.static_folder, 'manifest.webmanifest',
                                   mimetype='application/manifest+json')

    # ===== 消息功能 =====

    def settings_page(self):
        """浏览器本地设置中心（PC/移动端共用响应式模板）。"""
        if not self.verify():
            return redirect('/login')

        return render_template(
            self.url_format(self.mobile_check(), 'settings.html'),
            randomArg=self.url_random_arg()
        )

    def message_page(self):
        """
        消息页面（支持 PC/移动端自适应）
        """
        if not self.verify():
            return redirect('/login')

        # 获取客户端IP，默认本机是 server，其他设备是局域网IP
        client_ip = request.remote_addr or ''
        is_local = client_ip in ('127.0.0.1', '::1', 'localhost')
        default_nickname = 'server' if is_local else client_ip

        display_host = self.get_display_host(get_lan_ip)
        port = self.extra.get("port", self.DEFAULT_PORT)
        return render_template(
            self.url_format(self.mobile_check(), 'message.html'),
            server_addr=self.format_server_addr(display_host, port),
            default_nickname=default_nickname,
            is_local=is_local,
            randomArg=self.url_random_arg()
        )

    def api_get_messages(self):
        """
        API: 获取消息列表（支持增量拉取）
        """
        if not self.verify():
            return abort(403)

        since_id = request.args.get('since_id', 0, type=int)
        limit = request.args.get('limit', 50, type=int)

        messages = self.message_manager.get_messages(since_id=since_id, limit=limit)
        # 获取所有有效消息的 ID 列表
        all_messages = self.message_manager.get_all_messages()
        active_ids = [m['id'] for m in all_messages]

        return jsonify({
            'messages': messages,
            'active_ids': active_ids
        })

    def api_send_message(self):
        """
        API: 发送消息
        """
        if not self.verify():
            return abort(403)

        data = request.get_json(silent=True)
        if not data or not data.get('content'):
            return jsonify({'error': '消息内容不能为空'}), 400

        sender_ip = request.remote_addr or ''
        is_local = sender_ip in ('127.0.0.1', '::1', 'localhost')
        default_sender = 'server' if is_local else sender_ip

        sender = data.get('sender', '').strip() or default_sender
        content = data.get('content', '').strip()

        # 判断是否为服务器本机发送
        if is_local and sender in ('server', '服务器'):
            msg = self.message_manager.send_server_message(content)
        else:
            msg = self.message_manager.send_message(sender, content, sender_ip)

        if msg:
            return jsonify({'status': 'ok', 'message': msg})
        else:
            return jsonify({'error': '发送失败'}), 400

    def api_delete_message(self):
        """
        API: 删除消息（仅限服务器本机执行）
        """
        if not self.verify():
            return abort(403)

        # 校验是否为服务器本机请求
        sender_ip = request.remote_addr or ''
        is_local = sender_ip in ('127.0.0.1', '::1', 'localhost')
        if not is_local:
            return jsonify({'error': '只有服务器本机有权删除消息'}), 403

        msg_id = request.args.get('id', 0, type=int)
        if not msg_id:
            return jsonify({'error': '缺少消息 ID'}), 400

        success = self.message_manager.delete_message(msg_id)
        if success:
            return jsonify({'status': 'ok'})
        else:
            return jsonify({'error': '未找到该消息或已删除'}), 404

    # ===== 自定义背景图 =====

    # 允许的背景图扩展名（小写，不含点）
    BG_ALLOWED_EXT = ('jpg', 'jpeg', 'png', 'gif', 'webp')
    # 背景图大小上限（20MB）
    BG_MAX_SIZE = 20 * 1024 * 1024

    def _bg_dir(self):
        """背景图持久化目录：~/.jm_view_server（不存在则创建）。"""
        d = os.path.join(os.path.expanduser('~'), '.jm_view_server')
        os.makedirs(d, exist_ok=True)
        return d

    def _find_bg_file(self):
        """返回当前背景图文件的绝对路径；不存在返回 None。"""
        import glob
        matches = glob.glob(os.path.join(self._bg_dir(), 'background.*'))
        return matches[0] if matches else None

    def api_upload_bg(self):
        """[New] API: 上传自定义背景图。multipart/form-data，字段名 file。"""
        if not self.verify():
            return abort(403)

        upload_file = request.files.get('file')
        if upload_file is None or not upload_file.filename:
            return jsonify({'error': 'file required'}), 400

        ext = upload_file.filename.rsplit('.', 1)[-1].lower() if '.' in upload_file.filename else ''
        if ext not in self.BG_ALLOWED_EXT:
            return jsonify({'error': 'Only image files (jpg/jpeg/png/gif/webp) are allowed'}), 400

        # 校验大小（读到内存再落盘，便于精确控制上限）
        data = upload_file.read()
        if len(data) > self.BG_MAX_SIZE:
            return jsonify({'error': 'File too large (max 20MB)'}), 400
        if not data:
            return jsonify({'error': 'Empty file'}), 400

        # 先删除旧背景图，避免多扩展名残留
        old = self._find_bg_file()
        if old:
            try:
                os.remove(old)
            except OSError:
                pass

        # 文件名固定，防止路径穿越
        dst = os.path.join(self._bg_dir(), f'background.{ext}')
        try:
            with open(dst, 'wb') as f:
                f.write(data)
        except OSError as e:
            return jsonify({'error': f'Save failed: {e}'}), 500

        mtime = int(os.path.getmtime(dst))
        return jsonify({'status': 'ok', 'url': f'/api/background?t={mtime}'})

    def api_background(self):
        """[New] API: 返回当前背景图文件；不存在返回 404。"""
        bg = self._find_bg_file()
        if not bg:
            return abort(404)
        from flask import send_file
        return send_file(bg)

    def api_background_clear(self):
        """[New] API: 删除背景图，恢复无背景。"""
        if not self.verify():
            return abort(403)

        bg = self._find_bg_file()
        if bg:
            try:
                os.remove(bg)
            except OSError as e:
                return jsonify({'error': f'Clear failed: {e}'}), 500
        return jsonify({'status': 'ok'})

    # ===== 漫画元数据读取与补写 =====

    def api_metadata(self):
        """API: 获取指定漫画目录的完整元数据与推断 JM ID。"""
        if not self.verify():
            return jsonify({'error': 'Unauthorized'}), 401

        path = request.args.get('path', None)
        if not isinstance(path, str) or not path.strip() or '\x00' in path:
            return jsonify({'error': '需要有效的目录路径'}), 400

        from ..archives import (
            ArchiveError,
            InvalidArchivePathError,
            archive_manager,
            is_virtual_archive_path,
            join_virtual_path,
            parse_archive_path,
        )
        from ..metadata import attach_episode_local_paths, infer_jm_id_from_dirname, summarize_metadata

        try:
            parsed_archive = parse_archive_path(path)
        except InvalidArchivePathError:
            return jsonify({'error': '无效的压缩包路径'}), 400

        if parsed_archive is not None:
            archive_path, inner_path = parsed_archive
            try:
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                return jsonify({'error': '目录不存在'}), 404
            if inner_path in index.dirs:
                inner_dir = inner_path
            elif inner_path in index.entries_by_path:
                inner_dir = index.entries_by_path[inner_path].parent_dir
            else:
                return jsonify({'error': '目录不存在'}), 404
            target_path = join_virtual_path(archive_path, inner_dir)
            dirname_label = (
                inner_dir.rsplit('/', 1)[-1]
                if inner_dir
                else os.path.splitext(os.path.basename(archive_path))[0]
            )
        else:
            if is_virtual_archive_path(path):
                return jsonify({'error': '目录不存在'}), 404
            abs_path = os.path.abspath(path)
            if os.path.isfile(abs_path):
                abs_path = os.path.dirname(abs_path)
            if not os.path.isdir(abs_path):
                return jsonify({'error': '目录不存在'}), 404
            target_path = abs_path
            dirname_label = os.path.basename(abs_path)

        raw_meta = self.file_manager.metadata_store.read_dir_metadata(target_path)
        meta = attach_episode_local_paths(raw_meta, target_path, metadata_store=self.file_manager.metadata_store)
        dir_image_count = self.file_manager.count_dir_images(target_path)
        return jsonify({
            'status': 'ok',
            'path': target_path,
            'metadata': meta,
            'summary': summarize_metadata(
                meta,
                dirname=dirname_label,
                local_image_count=dir_image_count,
            ),
            'inferred_jm_id': infer_jm_id_from_dirname(dirname_label),
            'dir_image_count': dir_image_count,
        })

    def api_metadata_raw(self):
        """API: 只读预览已知漫画元数据文件原文（UTF-8 / UTF-16 安全解码）。"""
        if not self.verify():
            return jsonify({'error': 'Unauthorized'}), 401

        path = request.args.get('path', None)
        if not isinstance(path, str) or not path.strip() or '\x00' in path:
            return jsonify({'error': '需要有效的文件路径'}), 400

        abs_path = os.path.abspath(path)
        basename = os.path.basename(abs_path)

        from ..metadata import METADATA_FILENAME_TO_FMT, decode_metadata_bytes, is_metadata_filename
        if not is_metadata_filename(basename):
            return jsonify({'error': '仅支持预览已知漫画元数据文件'}), 400

        if not os.path.isfile(abs_path):
            return jsonify({'error': '元数据文件不存在'}), 404

        try:
            with open(abs_path, 'rb') as handle:
                raw_bytes = handle.read(5 * 1024 * 1024)
        except OSError as e:
            return jsonify({'error': f'读取元数据文件失败: {e}'}), 500

        fmt = METADATA_FILENAME_TO_FMT.get(basename.lower(), '')
        text = decode_metadata_bytes(raw_bytes)
        dir_path = os.path.dirname(abs_path).replace('\\', '/')
        download_url = f'/download_file/{quote(basename)}?dir={quote(dir_path)}&download=1'
        return jsonify({
            'status': 'ok',
            'filename': basename,
            'format': fmt,
            'content': text,
            'download_url': download_url,
        })

    def api_metadata_backfill(self):
        """API: 按目录名推断或用户提供的 JM ID 在线拉取并补写元数据文件。"""
        if not self.verify():
            return jsonify({'error': 'Unauthorized'}), 401

        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({'error': '请求体须为 JSON 对象'}), 400

        path = body.get('path')
        if not isinstance(path, str) or not path.strip() or '\x00' in path:
            return jsonify({'error': '需要有效的目录路径'}), 400

        recursive = body.get('recursive', False)
        if not isinstance(recursive, bool):
            return jsonify({'error': 'recursive 须为布尔值'}), 400

        dry_run = body.get('dry_run', False)
        if not isinstance(dry_run, bool):
            return jsonify({'error': 'dry_run 须为布尔值'}), 400

        is_batch = ('recursive' in body) or ('dry_run' in body)

        from ..archives import ARCHIVE_READONLY_ERROR, is_archive_file, is_virtual_archive_path
        if is_virtual_archive_path(path):
            return jsonify({'error': ARCHIVE_READONLY_ERROR}), 403
        abs_path = os.path.abspath(path)
        if is_archive_file(abs_path):
            return jsonify({'error': ARCHIVE_READONLY_ERROR}), 403
        if os.path.isfile(abs_path):
            if is_batch:
                return jsonify({'error': '批量补全需要目录路径，不能传入单个文件'}), 400
            abs_path = os.path.dirname(abs_path)
        if not os.path.isdir(abs_path):
            return jsonify({'error': '目录不存在'}), 404

        jm_id = body.get('jm_id')
        if jm_id is not None and not isinstance(jm_id, (str, int)):
            return jsonify({'error': 'jm_id 须为字符串或数字'}), 400
        jm_id_str = str(jm_id).strip() if jm_id is not None else None

        if 'targets' in body and body['targets'] is not None:
            targets = body['targets']
            if isinstance(targets, str):
                targets = [targets]
            if not isinstance(targets, list) or not targets or not all(isinstance(t, str) for t in targets):
                return jsonify({'error': 'targets 须为非空目标名称列表（可选: jms, comicinfo, calibre）'}), 400
        else:
            targets = ['jms']

        default_overwrite = False if is_batch else True
        overwrite = body.get('overwrite', default_overwrite)
        if not isinstance(overwrite, bool):
            return jsonify({'error': 'overwrite 须为布尔值'}), 400

        from ..metadata import backfill_dir_metadata, backfill_tree_metadata
        try:
            if is_batch:
                report = backfill_tree_metadata(
                    abs_path,
                    recursive=recursive,
                    overwrite=overwrite,
                    dry_run=dry_run,
                    targets=targets,
                    jm_option=self.jm_option,
                    metadata_store=self.file_manager.metadata_store,
                )
                return jsonify({'status': 'ok', **report})
            result = backfill_dir_metadata(
                abs_path,
                jm_id=jm_id_str,
                jm_option=self.jm_option,
                targets=targets,
                overwrite=overwrite,
                metadata_store=self.file_manager.metadata_store,
            )
            return jsonify(result)
        except ValueError as e:
            return jsonify({'error': str(e)}), 400
        except FileNotFoundError as e:
            return jsonify({'error': str(e)}), 404
        except Exception as e:
            return jsonify({'error': f'补全漫画信息失败: {e}'}), 500
