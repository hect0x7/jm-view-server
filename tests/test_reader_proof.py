"""Verify thumbnail transport, seam detection and page grouping."""
from pathlib import Path
import subprocess

from PIL import Image

from jm_view_server.thumbnail import thumbnail_cache


def test_proof_never_falls_back_to_original(server, client, tmp_path, monkeypatch):
    page = tmp_path / '01 &amp; +.png'
    Image.new('RGB', (32, 48), 'navy').save(page)
    query = {'path': str(page), 'strict': '1'}
    response = client.get('/api/thumb', query_string=query)
    assert response.status_code == 200 and response.mimetype.startswith('image/')
    monkeypatch.setattr(thumbnail_cache, 'get_thumbnail', lambda *a, **kw: None)
    failure = client.get('/api/thumb', query_string=query)
    assert failure.status_code == 404 and page.read_bytes() not in failure.data
    ordinary = client.get('/api/thumb', query_string={'path': str(page)})
    assert ordinary.data == page.read_bytes()
    ordinary.close()
    server.password = 'login required'
    assert client.get('/api/thumb', query_string=query).status_code == 403


def run_js(body):
    setup = r"""
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const read = name => fs.readFileSync('src/jm_view_server/static/js/' + name + '.js', 'utf8');
const engine = vm.runInNewContext(read('reader-proof-engine') + '; ReaderProof');
const modes = read('reader-modes');
function groupsFor(pageSequence, wide=[], readingDirection='ltr') {
  const ctx = {window:new EventTarget(), stream:new EventTarget(), pages:[], pageSequence, readingDirection};
  vm.runInNewContext(modes, ctx);
  ctx.isWidePage = index => wide.includes(index);
  return ctx.buildDoubleGroups();
}
"""
    result = subprocess.run(['node', '-'], input=setup + body, capture_output=True,
                            cwd=Path(__file__).resolve().parents[1], encoding='utf-8')
    assert result.returncode == 0, result.stderr


def test_proof_match_direction_and_reject_low_information_edges():
    run_js(r"""
function sample(fn, aspect = .7) {
  const width = 160, height = 224, data = new Uint8ClampedArray(4 * width * height);
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    const v = fn(x, y);
    data.set([v, v, v, 255], 4 * (width * y + x));
  }
  return engine.sample({width, height, data}, aspect);
}
const sketch = (x,y) => 230 - ((x*.12 + Math.sin(x/12)*5 + y)%36 < 2 ? 200 : 0) - x/4 + Math.sin(y/13)*20;
const left = sample(sketch);
const right = sample((x, y) => sketch(x + 160, y + 1) + Math.sin(y*4)*3);
assert.ok(engine.score(left, right, 'ltr') >= .72);
assert.ok(engine.score(right, left, 'rtl') >= .72);
assert.equal(engine.score(left, right, 'rtl'), 0);
assert.equal(engine.score(left, sample((x,y) => sketch(159-x,y)), 'ltr'), 0); // both directions match
assert.equal(engine.score(left, sample(sketch, 1.2), 'ltr'), 0);
assert.equal(engine.score(left, sample((x,y) => sketch(x+160,y), .96), 'ltr'), 0);
for (const color of [0, 128, 255]) {
  const framed = sample((x,y) => x < 5 || x > 154 ? color : sketch(x,y));
  assert.equal(engine.score(framed, framed, 'ltr'), 0);
}
const repeat = sample((x,y) => y % 30 < 8 ? 200 : 0);
assert.equal(engine.score(repeat, repeat, 'ltr'), 0);
const lines = y => y===65 || y===148 ? 0 : 255;
const whiteLeft = sample((x,y)=>x>130 ? lines(y) : sketch(x,y));
const whiteRight = sample((x,y)=>x<30 ? lines(y) : sketch(x,y));
assert.equal(engine.score(whiteLeft, whiteRight, 'ltr'), 0);
const opposite = sample((x,y) => 255 - sketch(x+160,y));
assert.equal(engine.score(left, opposite, 'ltr'), 0);
""")


def test_proof_does_not_carry_a_blank_or_a_failed_page_across_books():
    run_js(r"""
const pageSequence = Array.from({length:9}, (_, pageIndex) => ({type:'page', pageIndex}));
const groups = [...groupsFor(pageSequence.slice(0,4)), ...groupsFor(pageSequence.slice(4))];
const albums = [0,0,0,0,1,1,1,1,1];
const changes = (scores,missing=[]) => JSON.parse(JSON.stringify(
  engine.plan(pageSequence,groups,scores,new Set(missing),albums).map(item => item.before)));
assert.deepEqual(changes({2:.96,5:.93}), [[2]]);
assert.deepEqual(changes({3:.98}), []);                  // no seam between volumes
assert.deepEqual(changes({2:.96,6:.93}), [[2],[6]]);
assert.deepEqual(changes({2:.96,6:.93},[1]), [[6]]);
""")


def test_proof_merges_offsets_and_preserves_existing_pairs():
    run_js(r"""
const original = Array.from({length: 13}, (_, pageIndex) => ({type:'page', pageIndex}));
function plan(sequence, scores, wide = [], missing = [], direction = 'ltr') {
  const groups = groupsFor(sequence, wide, direction);
  return JSON.parse(JSON.stringify(engine.plan(sequence, groups, scores, new Set(missing))));
}
// One blank fixes two matches, a second protects the next already-correct pair.
const changes = plan(original, {2:.93,4:.84,7:.96,10:.91});
assert.deepEqual(changes.map(c => c.before), [[2,7],[10]]);
assert.equal(changes[0].pairs, 2);
assert.deepEqual([changes[0].first, changes[0].second], [2,3]);
const corrected = new Set(changes.flatMap(c => c.before));
const sequence = original.flatMap(item => corrected.has(item.pageIndex) ?
  [{type:'blank', id:'auto_'+item.pageIndex}, item] : [item]);
assert.deepEqual(plan(sequence, {3:.93,5:.84,9:.96,13:.91}), []); // rerunning is a no-op
assert.deepEqual(plan(original, {2:.91}, [], [], 'rtl')[0].before, [2]);
assert.deepEqual(plan(original, {2:.91}, [], [5]), []);   // avoid shifting an unreadable section
assert.deepEqual(plan(original, {2:.55}), []);             // uncertain edge
assert.deepEqual(plan([...original].reverse(), {2:.93})[0].before, [10]);
assert.deepEqual(plan(original, {2:.93,6:.85}, [4]).map(c => c.before), [[2],[6]]);
assert.deepEqual(plan(original, {2:.93,6:.85}, [4], [1]).map(c => c.before), [[6]]);
assert.deepEqual(plan(original, {0:.9}), []);               // implicit cover
assert.deepEqual(plan(original, {2:.9,3:.88}), []);       // ambiguous overlap
assert.deepEqual(plan(original, {2:.9}, [3]), []);        // wide partner
const manual = [...original];
manual.splice(2, 0, {type:'blank',id:'user'});
assert.deepEqual(plan(manual, {3:.93}), []);              // already corrected
assert.deepEqual(plan(manual, {1:.93}), []);              // never cross a blank
""")
