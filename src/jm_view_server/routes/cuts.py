"""Personal edition pages, authenticated mutations and CBZ downloads."""
import os
import re
from functools import wraps

from flask import jsonify, make_response, redirect, render_template, request, send_file

from ..cuts import CutError, build_cbz, describe_cut, make_clip, reader_data, source_album


def _cut_request(handler):
    @wraps(handler)
    def checked(self, *args, **kwargs):
        if not self.verify():
            return jsonify(error='请先登录'), 401
        try:
            response = make_response(handler(self, *args, **kwargs))
            response.cache_control.no_store = True
            return response
        except CutError as error:
            return jsonify(error=str(error)), error.status
        except OSError:
            return jsonify(error='无法读写选集，请检查原图、文件权限和磁盘空间'), 500
    return checked


def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise CutError('请提供有效的选集数据')
    return data


class CutRoutesMixin:
    def cuts_page(self):
        if not self.verify():
            return redirect('/login')
        return render_template('cuts.html', randomArg=self.url_random_arg())

    @_cut_request
    def api_cuts(self):
        if request.method in ('GET', 'HEAD'):
            result = {'cuts': [describe_cut(cut) for cut in self.cut_manager.list_cuts()]}
            if 'source' in request.args:
                result['album'] = source_album(self.file_manager, request.args['source'])
            return jsonify(result)
        data = _body()
        clip = make_clip(self.file_manager, data['clip']) if 'clip' in data else None
        cut = self.cut_manager.create(data.get('title'), clip)
        return jsonify(cut=describe_cut(cut, detail=True)), 201

    @_cut_request
    def api_cut(self, cut_id):
        if request.method in ('GET', 'HEAD'):
            cut = self.cut_manager.get(cut_id)
        else:
            data = _body()
            if request.method == 'DELETE':
                self.cut_manager.edit(cut_id, data, delete=True)
                return jsonify(deleted=True)
            clip = (make_clip(self.file_manager, data.get('clip'))
                    if data.get('action') in ('append', 'replace') else None)
            cut = self.cut_manager.edit(cut_id, data, clip)
        return jsonify(cut=describe_cut(cut, detail=True))

    @_cut_request
    def api_cut_cbz(self, cut_id):
        cut = self.cut_manager.get(cut_id)
        if 'revision' in request.args and request.args.get('revision', type=int) != cut['revision']:
            raise CutError('选集已在别处修改，请刷新后重新导出', 409)
        filename = re.sub(r'[\\/:*?"<>|]', '_', cut['title']).strip(' .') or '选集'
        archive = build_cbz(cut)
        try:
            size = archive.seek(0, os.SEEK_END)
            archive.seek(0)
            response = send_file(archive, mimetype='application/vnd.comicbook+zip', as_attachment=True,
                                 download_name=filename + '.cbz', conditional=False)
            response.content_length = size
            return response
        except Exception:
            archive.close()
            raise

    def _cut_reader(self, cut_id):
        # /jm_view has already checked access. A stale bookmark returns to the editor.
        try:
            data = reader_data(self.cut_manager.get(cut_id))
        except (OSError, CutError):
            return redirect('/cuts')
        if not data['images']:
            return redirect('/cuts?cut=' + data['cut'])
        return render_template('jm_view.html', data=data, randomArg=self.url_random_arg())
