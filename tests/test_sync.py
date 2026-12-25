"""Sync policy, optimistic concurrency and persistence use isolated data only."""
import json

import pytest

from jm_view_server.sync import SyncManager, canonical_path


def enable(client, **scopes):
    response = client.put('/api/sync/config', json={'enabled': True, 'scopes': scopes})
    assert response.status_code == 200
    return response.json


def change(path, base=0, value=None, kind='progress'):
    return {'key': f'{kind}:{path}', 'value': value or {'image': str(path / 'page.png')}, 'base_revision': base}


def post(client, *changes):
    return client.post('/api/sync/state', json={'changes': list(changes)})


def test_defaults_identity_and_config_permissions(server):
    client = server.app.test_client()
    result = client.get('/api/sync/config').json
    assert result['enabled'] is True
    assert {k for k, enabled in result['scopes'].items() if enabled} == {'bookmarks', 'progress', 'sequence'}
    assert result['editable'] is True and result['revision'] == 0
    assert client.get('/api/sync/config').json['server_id'] == result['server_id']
    remote = {'REMOTE_ADDR': '192.0.2.20'}
    assert client.get('/api/sync/config', environ_overrides=remote).json['editable'] is False
    blocked = client.put('/api/sync/config', json={'enabled': True}, environ_overrides=remote,
                         headers={'X-Forwarded-For': '127.0.0.1'})
    assert blocked.status_code == 403
    assert client.get('/api/sync/config').json['enabled'] is True
    assert client.get('/api/sync/config', environ_overrides={'REMOTE_ADDR': '::1'}).json['editable'] is True


@pytest.mark.parametrize('endpoint,method', [('/api/sync/config', 'get'), ('/api/sync/config', 'put'),
                                           ('/api/sync/state', 'get'), ('/api/sync/state', 'post')])
def test_authentication(server, endpoint, method):
    server.password = 'required'
    assert getattr(server.app.test_client(), method)(endpoint, json={}).status_code == 401
    assert not server.sync_manager.data_file.exists()


def test_disabled_and_scope_restrictions(server, tmp_path):
    client = server.app.test_client()
    assert client.put('/api/sync/config', json={'enabled': False}).status_code == 200
    assert post(client, change(tmp_path)).status_code == 403
    enable(client, progress=False)
    assert post(client, change(tmp_path)).status_code == 403
    forbidden = {'key': 'preference:readerMode', 'value': 'double', 'base_revision': 0}
    assert post(client, forbidden).status_code == 403
    assert client.get('/api/sync/state').json['entries'] == {}


def test_saved_disabled_policy_and_scopes_survive_new_defaults(tmp_path):
    data_file = tmp_path / 'sync.json'
    manager = SyncManager(data_file)
    original = manager.get_config()
    scopes = dict(original['scopes'], progress=False, readingDirection=True)
    manager.set_config({'enabled': False, 'scopes': scopes})
    restored = SyncManager(data_file).get_config()
    assert restored['enabled'] is False
    assert restored['scopes'] == scopes


def test_patch_round_trip_and_filtering(server, tmp_path):
    client = server.app.test_client()
    enable(client, readerMode=True)
    lib_dir = tmp_path / 'library'
    a = change(lib_dir)
    mode = {'key': 'preference:readerMode', 'value': 'double', 'base_revision': 0}
    result = post(client, a, mode)
    assert result.status_code == 200
    revision = result.json['revision']
    key = f'progress:{canonical_path(str(lib_dir))}'
    assert result.json['entries'][key]['value']['image'] == canonical_path(str(lib_dir / 'page.png'))
    assert client.get('/api/sync/state').json == result.json
    assert post(client, change(lib_dir, revision, {'image': str(lib_dir / 'next.png')})).status_code == 200
    enable(client, readerMode=False)
    assert 'preference:readerMode' not in client.get('/api/sync/state').json['entries']
    enable(client, readerMode=True)
    assert client.get('/api/sync/state').json['entries']['preference:readerMode']['value'] == 'double'


def test_sync_state_filters_paths_outside_root_dir(server, tmp_path):
    client = server.app.test_client()
    enable(client, readerMode=True)
    in_root = tmp_path / 'library' / 'book_a'
    in_root.mkdir(parents=True)
    outside = tmp_path / 'other_private_shelf' / 'secret_book'
    outside.mkdir(parents=True)

    res = post(
        client,
        change(in_root),
        change(outside),
        change(outside, kind='bookmark', value={'path': str(outside), 'timestamp': '2026-01-01T00:00:00Z'}),
        {'key': 'preference:readerMode', 'value': 'single', 'base_revision': 0},
    )
    assert res.status_code == 200
    in_key = f'progress:{canonical_path(str(in_root))}'
    out_prog_key = f'progress:{canonical_path(str(outside))}'
    out_bm_key = f'bookmark:{canonical_path(str(outside))}'

    # Both POST response and subsequent GET must omit paths outside ROOT_DIR
    for payload in (res.json, client.get('/api/sync/state').json):
        entries = payload['entries']
        assert in_key in entries
        assert 'preference:readerMode' in entries
        assert out_prog_key not in entries
        assert out_bm_key not in entries

    # Out-of-root entries must NOT be persisted to disk either (prevents next-edit 409 conflicts)
    saved = json.loads(server.sync_manager.data_file.read_text(encoding='utf-8'))
    assert out_prog_key not in saved['entries']
    assert out_bm_key not in saved['entries']
    rev_before = saved['revision']

    # Repeated out-of-root-only POST succeeds without bumping revision or causing 409
    retry = post(client, change(outside))
    assert retry.status_code == 200
    assert retry.json['revision'] == rev_before
    assert out_prog_key not in retry.json['entries']


def test_conflict_is_atomic_and_tombstones_prevent_resurrection(server, tmp_path):
    client = server.app.test_client()
    enable(client)
    lib_dir = tmp_path / 'library'
    result = post(client, change(lib_dir)).json
    current = result['revision']
    before = server.sync_manager.data_file.read_bytes()
    conflict = post(client, change(lib_dir), change(lib_dir / 'other'))
    assert conflict.status_code == 409 and conflict.json['conflicts'][0]['revision'] == current
    assert server.sync_manager.data_file.read_bytes() == before
    deleted = post(client, {'key': f'progress:{lib_dir}', 'value': None, 'base_revision': current})
    assert deleted.status_code == 200
    key = f'progress:{canonical_path(str(lib_dir))}'
    assert deleted.json['entries'][key]['value'] is None
    assert post(client, change(lib_dir)).status_code == 409


def test_config_revision_conflict(server):
    client = server.app.test_client()
    enable(client, progress=False)
    assert client.put('/api/sync/config', json={'enabled': False, 'base_revision': 0}).status_code == 409
    assert client.get('/api/sync/config').json['enabled'] is True


@pytest.mark.parametrize('body', [{'enabled': 1}, {'scopes': {'unknown': True}}])
def test_invalid_config(server, body):
    assert server.app.test_client().put('/api/sync/config', json=body).status_code == 400


@pytest.mark.parametrize('changes', [
    [{'key': 'preference:doubleWidthScale', 'value': True, 'base_revision': 0}],
    [{'key': 'progress:relative', 'value': None, 'base_revision': 0}],
])
def test_invalid_changes(server, changes):
    client = server.app.test_client()
    enable(client)
    assert client.post('/api/sync/state', json={'changes': changes}).status_code == 400


def test_duplicate_canonical_keys_and_limits(server, tmp_path):
    client = server.app.test_client()
    enable(client)
    same = change(tmp_path / 'child' / '..')
    assert post(client, change(tmp_path), same).status_code == 400
    assert post(client, *[change(tmp_path / str(i)) for i in range(101)]).status_code == 400
    response = client.post('/api/sync/state', data=b' ' * (1024 * 1024 + 1), content_type='application/json')
    assert response.status_code == 400


def test_bookmarks_sequence_and_preferences(server, tmp_path):
    client = server.app.test_client()
    enable(client, doubleWidthScale=True, eyeCare=True)
    lib_dir = tmp_path / 'library' / 'MixedCase' / '[JM422866] Book'
    bookmark = change(lib_dir, kind='bookmark', value={'path': str(lib_dir), 'timestamp': '2026-01-01T00:00:00Z'})
    sequence = change(lib_dir, kind='sequence', value={'items': [
        {'type': 'page', 'path': str(lib_dir / 'page.png')}, {'type': 'blank', 'id': 'blank-1'}]})
    resp = post(client, bookmark, sequence,
                {'key': 'preference:doubleWidthScale', 'value': 98, 'base_revision': 0},
                {'key': 'preference:eyeCare', 'value': True, 'base_revision': 0})
    assert resp.status_code == 200
    bm_entry = resp.json['entries'][f'bookmark:{canonical_path(str(lib_dir))}']['value']
    assert 'MixedCase/[JM422866] Book' in bm_entry['path']
    invalid = change(lib_dir / 'invalid', kind='sequence', value={'items': [
        {'type': 'blank', 'id': 'same'}, {'type': 'blank', 'id': 'same'}]})
    assert post(client, invalid).status_code == 400


@pytest.mark.parametrize('content', ['{broken', '{"server_id":null}'])
def test_corrupt_file_preserved(server, content):
    server.sync_manager.data_file.parent.mkdir(parents=True, exist_ok=True)
    server.sync_manager.data_file.write_text(content, encoding='utf-8')
    client = server.app.test_client()
    assert client.get('/api/sync/config').status_code == 500
    assert client.put('/api/sync/config', json={'enabled': True}).status_code == 500
    assert server.sync_manager.data_file.read_text(encoding='utf-8') == content


def test_write_failure_keeps_previous_state_and_cleans_temporary_file(server, monkeypatch, tmp_path):
    client = server.app.test_client()
    enable(client)
    lib_dir = tmp_path / 'library'
    original = server.sync_manager.data_file.read_bytes()
    before = set(server.sync_manager.data_file.parent.iterdir())

    def fail(*args):
        raise OSError('simulated failure')
    monkeypatch.setattr('jm_view_server.sync.os.replace', fail)
    assert post(client, change(lib_dir)).status_code == 500
    assert client.put('/api/sync/config', json={'enabled': False}).status_code == 500
    assert server.sync_manager.data_file.read_bytes() == original
    assert set(server.sync_manager.data_file.parent.iterdir()) == before


def test_saved_data_revision_validation(server):
    client = server.app.test_client()
    enable(client)
    data = json.loads(server.sync_manager.data_file.read_text(encoding='utf-8'))
    data['revision'] = True
    server.sync_manager.data_file.write_text(json.dumps(data), encoding='utf-8')
    assert client.get('/api/sync/state').status_code == 500


def test_reading_updates_do_not_conflict_with_policy_editor(server, tmp_path):
    client = server.app.test_client()
    config = enable(client)
    lib_dir = tmp_path / 'library'
    base = 0
    for i in range(3):
        result = post(client, change(lib_dir, base, {'image': str(lib_dir / f'{i}.png')}))
        assert result.status_code == 200
        base = result.json['revision']
    assert client.get('/api/sync/config').json['revision'] == config['revision']
    saved = client.put('/api/sync/config', json={
        'base_revision': config['revision'], 'scopes': {'readerMode': True}})
    assert saved.status_code == 200
    assert saved.json['revision'] == config['revision'] + 1
    assert client.get('/api/sync/state').json['revision'] == base + 1
    stale_editor = client.put('/api/sync/config', json={
        'base_revision': config['revision'], 'scopes': {'sequence': False}})
    assert stale_editor.status_code == 409
    assert stale_editor.json['conflicts'] == [{'key': 'config', 'revision': saved.json['revision']}]
    assert client.get('/api/sync/config').json['scopes']['sequence'] is True


def make_legacy_sync_file(server, tmp_path):
    client = server.app.test_client()
    enable(client)
    lib_dir = tmp_path / 'library'
    assert post(client, change(lib_dir)).status_code == 200
    post(client, {'key': f'progress:{lib_dir / "deleted"}', 'value': None, 'base_revision': 0})
    data = json.loads(server.sync_manager.data_file.read_text(encoding='utf-8'))
    data.pop('config_revision')
    server.sync_manager.data_file.write_text(json.dumps(data), encoding='utf-8')
    return data


def test_legacy_migration_keeps_identity_entries_and_tombstones(server, tmp_path):
    legacy = make_legacy_sync_file(server, tmp_path)
    client = server.app.test_client()
    config = client.get('/api/sync/config')
    assert config.status_code == 200 and config.json['server_id'] == legacy['server_id']
    assert config.json['revision'] == legacy['revision']
    state = client.get('/api/sync/state').json
    assert state['entries'] == legacy['entries'] and state['revision'] == legacy['revision']
    saved = json.loads(server.sync_manager.data_file.read_text(encoding='utf-8'))
    assert saved == {**legacy, 'config_revision': legacy['revision']}
    response = client.put('/api/sync/config', json={
        'base_revision': config.json['revision'], 'scopes': {'readerMode': True}})
    assert response.status_code == 200


def test_failed_migration_keeps_legacy_file(server, tmp_path, monkeypatch):
    make_legacy_sync_file(server, tmp_path)
    previous = server.sync_manager.data_file.read_bytes()
    before = set(server.sync_manager.data_file.parent.iterdir())

    def fail(*args):
        raise OSError('simulated migration failure')
    monkeypatch.setattr('jm_view_server.sync.os.replace', fail)
    assert server.app.test_client().get('/api/sync/config').status_code == 500
    assert server.sync_manager.data_file.read_bytes() == previous
    assert set(server.sync_manager.data_file.parent.iterdir()) == before


@pytest.mark.parametrize('version', [True, -1])
def test_invalid_policy_revision_is_not_migrated(server, version):
    client = server.app.test_client()
    enable(client)
    data = json.loads(server.sync_manager.data_file.read_text(encoding='utf-8'))
    data['config_revision'] = version
    original = json.dumps(data)
    server.sync_manager.data_file.write_text(original, encoding='utf-8')
    assert client.get('/api/sync/config').status_code == 500
    assert server.sync_manager.data_file.read_text(encoding='utf-8') == original


def test_sync_accepts_double_paged_reader_mode(server, tmp_path):
    client = server.app.test_client()
    enable(client, readerMode=True)
    lib_dir = tmp_path / 'library'
    mode_change = {'key': 'preference:readerMode', 'value': 'double_paged', 'base_revision': 0}
    res = post(client, change(lib_dir), mode_change)
    assert res.status_code == 200
    assert res.json['entries']['preference:readerMode']['value'] == 'double_paged'
    assert client.get('/api/sync/state').json['entries']['preference:readerMode']['value'] == 'double_paged'
