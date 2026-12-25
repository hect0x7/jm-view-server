from __future__ import annotations

import os
from urllib.parse import quote

from .. import common
from flask import abort, Response
from flask import render_template, send_from_directory
from flask import request, session, redirect, flash, jsonify

from ..archives import (
    ArchiveEntryNotFoundError,
    ArchiveEntryTooLargeError,
    ArchiveError,
    ArchivePasswordRequiredError,
    ArchiveWrongPasswordError,
    InvalidArchivePathError,
    archive_manager,
    guess_image_mimetype,
    is_virtual_archive_path,
    join_virtual_path,
    parent_of_virtual_path,
    parse_archive_path,
    resolve_archive_navigation_path,
    split_virtual_path,
)
from ..driver import get_lan_ip
from ..metadata import attach_episode_local_paths, infer_jm_id_from_dirname
from .files import is_protected_data_path


def _build_archive_breadcrumbs(archive_path: str, inner_path: str) -> list[dict[str, str]]:
    """Build clickable breadcrumb segments for ``<parent> / <archive> :: <sub1> / <sub2>``."""
    parent_dir = os.path.dirname(archive_path).replace('\\', '/')
    crumbs = []
    if parent_dir and parent_dir != archive_path:
        crumbs.append({
            'label': os.path.basename(parent_dir.rstrip('/')) or parent_dir,
            'path': parent_dir,
            'kind': 'parent',
        })
    crumbs.append({
        'label': os.path.basename(archive_path),
        'path': archive_path,
        'kind': 'archive',
    })
    if inner_path:
        parts = inner_path.split('/')
        for i, part in enumerate(parts):
            sub = '/'.join(parts[:i + 1])
            crumbs.append({
                'label': part,
                'path': join_virtual_path(archive_path, sub),
                'kind': 'inner',
            })
    return crumbs


class PageRoutesMixin:
    def explore(self):
        if not self.verify():
            return redirect('/login')
        # 兼容旧书签，目录始终作为文件浏览页的查询参数。
        path = request.args.get('path')
        return redirect('/?path=' + quote(path) if path else '/')

    def jm_view(self):
        """
        以禁漫章节的模式观看指定文件夹下的图片
        """
        if not self.verify():
            return redirect('/login')

        if 'cut' in request.args:
            return self._cut_reader(request.args['cut'])

        if request.args.get('favorites') == '1':
            try:
                records = self.favorite_manager.list_images()
            except (OSError, ValueError):
                return jsonify({'error': '无法读取收藏记录'}), 500
            images = [{'filename': os.path.basename(item['path']),
                       'data_original': '/view_file?path=' + quote(item['path']),
                       'data_thumb': '/api/thumb?path=' + quote(item['path'])}
                      for item in records if os.path.isfile(item['path'])]
            if not images:
                return redirect('/favorites')
            return render_template('jm_view.html', data={
                'title': '收藏图片', 'full_path': '收藏图片', 'images': images,
                'openFromDir': '', 'next_dir_path': '', 'favorites': True,
            }, randomArg=self.url_random_arg())

        # path是要阅读的文件夹
        path = request.args.get('path', None)
        # 从哪个文件夹打开的
        openFromDir = request.args.get(
            'openFromDir', self.file_manager.get_current_path())

        if path is None:
            return redirect('/')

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
            archive_name = os.path.basename(archive_path)
            try:
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                return abort(404)

            if archive_manager.is_locked(archive_path):
                locked_path = join_virtual_path(archive_path, inner_path)
                return render_template(
                    self.url_format(self.mobile_check(), "jm_view.html"),
                    data={
                        'title': archive_name,
                        'full_path': locked_path,
                        'images': [],
                        'dir_image_count': 0,
                        'openFromDir': quote(openFromDir),
                        'next_dir_path': '',
                        'os_type': self._os_type(),
                        'metadata': None,
                        'inferred_jm_id': infer_jm_id_from_dirname(os.path.splitext(archive_name)[0]),
                        'archive_locked': True,
                        'archive_path': archive_path,
                        'archive_name': archive_name,
                        'is_archive': True,
                    },
                    randomArg=self.url_random_arg(),
                )

            if inner_path in index.entries_by_path:
                inner_path = index.entries_by_path[inner_path].parent_dir
            if inner_path not in index.dirs:
                return abort(404)

            target_path = join_virtual_path(archive_path, inner_path)
            if not self.file_manager.check_dir_can_open_jm_view(target_path):
                first_readable = self.file_manager.find_first_readable_archive_dir(archive_path, inner_path)
                if first_readable:
                    target_path = first_readable

            print(f'jm_view: {target_path}')
            images = self.file_manager.get_jm_view_images(target_path)
            next_dir = self.file_manager.get_next_dir(target_path)
            next_dir_path = quote(next_dir) if next_dir else ''
            metadata = attach_episode_local_paths(
                self.file_manager.metadata_store.read_dir_metadata(target_path),
                target_path,
                metadata_store=self.file_manager.metadata_store,
            )
            title = self.file_manager._entry_basename(target_path)
            inferred_jm_id = infer_jm_id_from_dirname(os.path.splitext(title)[0])
            return render_template(
                self.url_format(self.mobile_check(), "jm_view.html"),
                data={
                    'title': title,
                    'full_path': target_path,
                    'images': images,
                    'dir_image_count': len(images),
                    'openFromDir': quote(openFromDir),
                    'next_dir_path': next_dir_path,
                    'os_type': self._os_type(),
                    'metadata': metadata,
                    'inferred_jm_id': inferred_jm_id,
                    'archive_locked': False,
                    'archive_path': archive_path,
                    'archive_name': archive_name,
                    'is_archive': True,
                },
                randomArg=self.url_random_arg(),
            )

        if is_virtual_archive_path(path):
            return abort(404)

        path = os.path.abspath(path)
        if os.path.isfile(path):
            path = common.of_dir_path(path)

        # 文件不存在
        if common.file_not_exists(path):
            return abort(404)

        print(f'jm_view: {path}')
        images = self.file_manager.get_jm_view_images(path)
        next_dir = self.file_manager.get_next_dir(path)
        next_dir_path = quote(next_dir) if next_dir else ''
        metadata = attach_episode_local_paths(
            self.file_manager.metadata_store.read_dir_metadata(path),
            path,
            metadata_store=self.file_manager.metadata_store,
        )
        inferred_jm_id = infer_jm_id_from_dirname(common.of_file_name(path))

        return render_template(self.url_format(self.mobile_check(), "jm_view.html"),
                               data={
                                   'title': common.of_file_name(path),
                                   'full_path': path,
                                   'images': images,
                                   'dir_image_count': len(images),
                                   'openFromDir': quote(openFromDir),
                                   'next_dir_path': next_dir_path,
                                   'os_type': self._os_type(),
                                   'metadata': metadata,
                                   'inferred_jm_id': inferred_jm_id,
                                   'archive_locked': False,
                                   'archive_path': '',
                                   'archive_name': '',
                                   'is_archive': False,
                               },
                               randomArg=self.url_random_arg())

    def view_file(self):
        """
        获取单个文件
        """
        # 判断是否已经在登录状态上
        if not self.verify():
            # 之前没有登录过,返回登录页
            return redirect('/login')

        # 已经登录了，返回文件夹内文件信息（此时为默认路径）
        path = request.args.get('path', None)
        if path is None:
            return abort(403)
        if is_protected_data_path(path):
            return abort(403)

        if is_virtual_archive_path(path):
            try:
                archive_path, inner_path, _ = split_virtual_path(path)
            except InvalidArchivePathError:
                return abort(400)
            if is_protected_data_path(archive_path):
                return abort(403)
            if not inner_path or not os.path.isfile(archive_path):
                return abort(404)
            try:
                index = archive_manager.get_index(archive_path)
                entry = index.entries_by_path.get(inner_path)
                if entry is None:
                    return abort(404)
                etag = f'"arc_{index.mtime_ns}_{entry.crc}_{entry.size}"'
                if request.headers.get('If-None-Match') == etag and not archive_manager.is_locked(archive_path):
                    return Response(status=304)
                data = archive_manager.read_entry_bytes(archive_path, inner_path)
            except ArchiveEntryNotFoundError:
                return abort(404)
            except (ArchivePasswordRequiredError, ArchiveWrongPasswordError):
                return jsonify({'error': '压缩包已加密，请先解锁', 'code': 'ARCHIVE_LOCKED'}), 403
            except ArchiveEntryTooLargeError as exc:
                return jsonify({'error': str(exc)}), 413
            except ArchiveError:
                return abort(400)

            mime = guess_image_mimetype(inner_path)
            resp = Response(data, mimetype=mime)
            resp.headers['ETag'] = etag
            resp.headers['Cache-Control'] = (
                'private, max-age=3600' if index.is_encrypted else 'public, max-age=86400'
            )
            return resp

        return send_from_directory(os.path.dirname(path),
                                   os.path.basename(path),
                                   )

    def api_thumbnail(self):
        """
        API: 图片内存缩略图，或 source=system 的 Windows 视频缩略图。
        系统缩略图缺失时不发送原视频，提取繁忙时允许客户端有界重试。
        支持 HTTP ETag / If-None-Match / Cache-Control 协商缓存
        """
        if not self.verify():
            return abort(403)

        raw_path = request.args.get('path', None)
        if not raw_path:
            return jsonify({'error': 'Path required'}), 400
        if is_protected_data_path(raw_path):
            return abort(403)

        from ..thumbnail import thumbnail_cache, system_video_thumbnail_cache, ThumbnailBusyError
        from ..windows_thumbnail import is_video_file
        width = request.args.get('w', 300, type=int)
        height = request.args.get('h', 400, type=int)

        source = request.args.get('source', 'image')
        if source not in ('image', 'system'):
            return jsonify({'error': 'Unsupported thumbnail source'}), 400

        if is_virtual_archive_path(raw_path):
            if source != 'image':
                return abort(404)
            try:
                archive_path, inner_path, _ = split_virtual_path(raw_path)
            except InvalidArchivePathError:
                return abort(400)
            if is_protected_data_path(archive_path):
                return abort(403)
            if not inner_path or not os.path.isfile(archive_path):
                return abort(404)
            virtual_path = join_virtual_path(archive_path, inner_path)
            try:
                index = archive_manager.get_index(archive_path)
                if inner_path not in index.entries_by_path:
                    return abort(404)
                thumb_res = thumbnail_cache.get_thumbnail(virtual_path, max_width=width, max_height=height)
            except (ArchivePasswordRequiredError, ArchiveWrongPasswordError):
                return Response(status=403, headers={'Cache-Control': 'no-store'})
            except ArchiveError:
                return abort(404)

            if thumb_res:
                data, mime_type, mtime, etag = thumb_res
                if_none_match = request.headers.get('If-None-Match')
                if if_none_match and if_none_match == etag:
                    return Response(status=304)
                response = Response(data, mimetype=mime_type)
                response.headers['Cache-Control'] = (
                    'private, max-age=3600' if index.is_encrypted else 'public, max-age=86400'
                )
                response.headers['ETag'] = etag
                return response

            if request.args.get('strict') == '1':
                return abort(404)
            try:
                raw_data = archive_manager.read_entry_bytes(archive_path, inner_path)
            except (ArchivePasswordRequiredError, ArchiveWrongPasswordError):
                return Response(status=403, headers={'Cache-Control': 'no-store'})
            except ArchiveError:
                return abort(404)
            return Response(raw_data, mimetype=guess_image_mimetype(inner_path))

        path = os.path.abspath(raw_path)

        if not os.path.isfile(path):
            return abort(404)

        system_source = source == 'system'
        if system_source and not is_video_file(path):
            return abort(404)
        if not system_source and is_video_file(path):
            return abort(404)
        cache = system_video_thumbnail_cache if system_source else thumbnail_cache
        try:
            thumb_res = cache.get_thumbnail(path, max_width=width, max_height=height)
        except ThumbnailBusyError:
            return Response(status=503, headers={'Retry-After': '1', 'Cache-Control': 'no-store'})
        if thumb_res:
            data, mime_type, mtime, etag = thumb_res

            # 协商缓存检查
            if_none_match = request.headers.get('If-None-Match')
            if if_none_match and if_none_match == etag:
                return Response(status=304)

            response = Response(data, mimetype=mime_type)
            response.headers['Cache-Control'] = 'public, max-age=86400'
            response.headers['ETag'] = etag
            return response
        else:
            if system_source or request.args.get('strict') == '1':
                return abort(404)
            # 降级：未安装 Pillow 或缩放失败时回退到原图发送
            return send_from_directory(os.path.dirname(path), os.path.basename(path))

    def api_jm_images(self):
        """
        获取指定文件夹的图片列表（供无缝连播使用）
        """
        if not self.verify():
            return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401

        path = request.args.get('path', None)
        if not path:
            return jsonify({'status': 'error', 'message': 'Path is required'}), 400
        if is_protected_data_path(path):
            return jsonify({'status': 'error', 'message': 'Forbidden'}), 403

        try:
            parsed_archive = parse_archive_path(path)
        except InvalidArchivePathError:
            return jsonify({'status': 'error', 'message': 'Invalid archive path'}), 400

        if parsed_archive is not None:
            archive_path, inner_path = parsed_archive
            if is_protected_data_path(archive_path):
                return jsonify({'status': 'error', 'message': 'Forbidden'}), 403
            archive_name = os.path.basename(archive_path)
            try:
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                return jsonify({'status': 'error', 'message': 'Invalid archive'}), 400
            if archive_manager.is_locked(archive_path):
                return jsonify({
                    'status': 'error',
                    'code': 'ARCHIVE_LOCKED',
                    'message': '压缩包已加密，请先解锁',
                    'archive_path': archive_path,
                    'archive_name': archive_name,
                }), 403
            if inner_path in index.entries_by_path:
                inner_path = index.entries_by_path[inner_path].parent_dir
            if inner_path not in index.dirs:
                return jsonify({'status': 'error', 'message': 'Path not found'}), 404
            target_path = join_virtual_path(archive_path, inner_path)
            if not self.file_manager.check_dir_can_open_jm_view(target_path):
                first_readable = self.file_manager.find_first_readable_archive_dir(archive_path, inner_path)
                if first_readable:
                    target_path = first_readable
            next_dir = self.file_manager.get_next_dir(target_path)
            next_dir_path = quote(next_dir) if next_dir else ''
            images = self.file_manager.get_jm_view_images(target_path)
            metadata = attach_episode_local_paths(
                self.file_manager.metadata_store.read_dir_metadata(target_path),
                target_path,
                metadata_store=self.file_manager.metadata_store,
            )
            title = self.file_manager._entry_basename(target_path)
            return jsonify({
                'status': 'ok',
                'title': title,
                'full_path': target_path,
                'images': images,
                'dir_image_count': len(images),
                'next_dir_path': next_dir_path,
                'metadata': metadata,
                'inferred_jm_id': infer_jm_id_from_dirname(os.path.splitext(title)[0]) or '',
            })

        if is_virtual_archive_path(path):
            return jsonify({'status': 'error', 'message': 'Path not found'}), 404

        path = os.path.abspath(path)

        if not os.path.exists(path):
            return jsonify({'status': 'error', 'message': 'Path not found'}), 404

        next_dir = self.file_manager.get_next_dir(path)
        next_dir_path = quote(next_dir) if next_dir else ''

        images = self.file_manager.get_jm_view_images(path)
        metadata = attach_episode_local_paths(
            self.file_manager.metadata_store.read_dir_metadata(path),
            path,
            metadata_store=self.file_manager.metadata_store,
        )
        title = common.of_file_name(path)

        return jsonify({
            'status': 'ok',
            'title': title,
            'full_path': path,
            'images': images,
            'dir_image_count': len(images),
            'next_dir_path': next_dir_path,
            'metadata': metadata,
            'inferred_jm_id': infer_jm_id_from_dirname(title) or '',
        })

    def index(self):
        """
        共享文件主页
        """
        # 判断是否已经在登录状态上
        if not self.verify():
            # 之前没有登录过,返回登录页
            return redirect('/login')

        # 已经登录了，返回文件夹内文件信息（此时为默认路径）
        raw_path = request.args.get('path', self.file_manager.default_path)
        raw_path = resolve_archive_navigation_path(raw_path)
        if is_protected_data_path(raw_path):
            return abort(403)

        try:
            parsed_archive = parse_archive_path(raw_path)
        except InvalidArchivePathError:
            return render_template(
                self.url_format(self.mobile_check(), "download_error.html"),
                filename=raw_path, randomArg=self.url_random_arg()), 400

        display_host = self.get_display_host(get_lan_ip)
        port = self.extra.get('port', self.DEFAULT_PORT)

        if parsed_archive is not None:
            archive_path, inner_path = parsed_archive
            if is_protected_data_path(archive_path):
                return abort(403)
            canonical_path = join_virtual_path(archive_path, inner_path)
            archive_name = os.path.basename(archive_path)
            try:
                index = archive_manager.get_index(archive_path)
            except ArchiveError:
                if request.args.get('resume') == '1':
                    return redirect('/?home=1')
                return render_template(
                    self.url_format(self.mobile_check(), "download_error.html"),
                    filename=canonical_path, randomArg=self.url_random_arg()), 404

            locked = archive_manager.is_locked(archive_path)
            if not locked and inner_path not in index.dirs:
                if request.args.get('resume') == '1':
                    return redirect('/?home=1')
                return render_template(
                    self.url_format(self.mobile_check(), "download_error.html"),
                    filename=canonical_path, randomArg=self.url_random_arg()), 404

            if locked:
                files_data, default_sort_field, default_sort_dir = [], 'name', 'asc'
                current_meta = None
                can_jm_view = False
                dir_img_count = 0
            else:
                files_data, default_sort_field, default_sort_dir = self.file_manager.get_files_data_with_sort(canonical_path)
                current_meta = attach_episode_local_paths(
                    self.file_manager.metadata_store.read_dir_metadata(canonical_path),
                    canonical_path,
                    metadata_store=self.file_manager.metadata_store,
                )
                can_jm_view = self.file_manager.check_dir_can_open_jm_view(canonical_path)
                dir_img_count = self.file_manager.count_dir_images(canonical_path)

            return render_template(
                self.url_format(self.mobile_check(), "index.html"),
                data={
                    "files": files_data,
                    "drivers": self.file_manager.DRIVERS_LIST,
                    "currentPath": canonical_path,
                    "defaultPath": self.file_manager.default_path,
                    "lan_ip": display_host,
                    "port": port,
                    "server_addr": self.format_server_addr(display_host, port),
                    "lan_url": self.format_http_url(display_host, port),
                    "os_type": self._os_type(),
                    "default_sort_field": default_sort_field,
                    "default_sort_dir": default_sort_dir,
                    "auth_enabled": bool(self.password),
                    "currentMeta": current_meta,
                    "currentCanJmView": can_jm_view,
                    "currentDirImageCount": dir_img_count,
                    "isArchive": True,
                    "isReadOnly": True,
                    "archiveLocked": locked,
                    "archivePath": archive_path,
                    "archiveName": archive_name,
                    "archiveHasPassword": (not locked) and archive_manager.has_password(archive_path),
                    "archiveHasRememberedPassword": (not locked) and archive_manager.has_remembered_password(archive_path),
                    "archiveParentPath": parent_of_virtual_path(canonical_path),
                    "archiveBreadcrumbs": _build_archive_breadcrumbs(archive_path, inner_path),
                },
                randomArg=self.url_random_arg(),
            )

        if is_virtual_archive_path(raw_path):
            if request.args.get('resume') == '1':
                return redirect('/?home=1')
            return render_template(
                self.url_format(self.mobile_check(), "download_error.html"),
                filename=raw_path, randomArg=self.url_random_arg()), 404

        path = os.path.abspath(raw_path)
        path = common.fix_filepath(path)

        # 自动恢复的目录可能已移动、被删除或变成普通文件。显式路径仍保留原有错误提示。
        if request.args.get('resume') == '1' and not os.path.isdir(path):
            return redirect('/?home=1')

        # 路径不存在（含手动输入越权/不存在目录）时，渲染友好错误页而非浏览器默认 404/持续 loading。
        #      注意：本项目设计上允许自由浏览文件系统（驱动器/盘符），故不在此加“越权”硬拦截，
        #      仅把“打不开的路径”统一导向友好空态页。
        if common.file_not_exists(path):
            return render_template(
                self.url_format(self.mobile_check(), "download_error.html"),
                filename=path, randomArg=self.url_random_arg()), 404

        files_data, default_sort_field, default_sort_dir = self.file_manager.get_files_data_with_sort(path)
        current_meta = attach_episode_local_paths(
            self.file_manager.metadata_store.read_dir_metadata(path),
            path,
            metadata_store=self.file_manager.metadata_store,
        )
        return render_template(self.url_format(self.mobile_check(), "index.html"),
                               data={
                                   "files": files_data,
                                   "drivers": self.file_manager.DRIVERS_LIST,
                                   "currentPath": path,
                                   "defaultPath": self.file_manager.default_path,
                                   "lan_ip": display_host,
                                   "port": port,
                                   "server_addr": self.format_server_addr(display_host, port),
                                   "lan_url": self.format_http_url(display_host, port),
                                   "os_type": self._os_type(),
                                   "default_sort_field": default_sort_field,
                                   "default_sort_dir": default_sort_dir,
                                   "auth_enabled": bool(self.password),
                                   "currentMeta": current_meta,
                                   "currentCanJmView": self.file_manager.check_dir_can_open_jm_view(path),
                                   "currentDirImageCount": self.file_manager.count_dir_images(path),
                                   "isArchive": False,
                                   "isReadOnly": False,
                                   "archiveLocked": False,
                                   "archivePath": "",
                                   "archiveName": "",
                                   "archiveHasPassword": False,
                                   "archiveHasRememberedPassword": False,
                                   "archiveParentPath": "",
                                   "archiveBreadcrumbs": [],
                               },
                               randomArg=self.url_random_arg())

    @staticmethod
    def _os_type():
        """返回前端用于文案适配的 OS 类型：mac / windows / other"""
        import sys
        if sys.platform == 'darwin':
            return 'mac'
        if sys.platform.startswith('win'):
            return 'windows'
        return 'other'

    def login(self):
        """
        登录页
        """
        device_isMobile = self.mobile_check()
        if request.method == 'GET':
            if self.verify():
                return redirect('/')
            else:
                # 之前没有登录过,返回一个登录页
                return render_template(self.url_format(device_isMobile, 'login.html'),
                                       randomArg=self.url_random_arg())
        else:
            # 先保存才能验证
            password = request.form.get('password')
            session['password'] = password
            if self.verify():
                # 重定向到首页
                return redirect('/')
            else:
                # 登录失败的情况
                flash("密码错误！")
                return redirect('/login')

    def logout(self):
        """
        注销
        """
        if self.verify():
            # 声明重定向对象
            resp = redirect('/')
            # 删除值
            resp.delete_cookie('password')
            session.pop('password', None)
            return resp
        else:
            # 没有登录过,返回登录页
            return redirect('/login')

    def file_content(self, filename):
        """
        下载文件
        """
        if self.verify():
            # 优先从 url 参数获取文件夹路径，若没有则回落到 get_current_path()
            directory = (request.args.get('dir') or
                         self.file_manager.get_current_path())

            directory = os.path.abspath(directory)
            # 确保目录存在且文件在该目录下
            if os.path.exists(directory) and filename in os.listdir(directory):
                # 发送文件 参数：路径，文件名
                as_attachment = request.args.get('download') == '1'
                return send_from_directory(directory, filename, as_attachment=as_attachment)
            else:
                # 否则返回错误页面
                device_isMobile = self.mobile_check()
                return render_template(self.url_format(device_isMobile, "download_error.html"),
                                       filename=filename,
                                       randomArg=self.url_random_arg())
        else:
            return redirect('/login')
