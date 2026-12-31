"""Publication must fail closed on accidental files and nonportable dependencies."""
import json
from pathlib import Path
import sys

import pytest

TOOLS = Path(__file__).resolve().parents[1]/'tools'
sys.path.insert(0, str(TOOLS))
import build_site
import check_site
from check_site import References, local_target


@pytest.mark.parametrize('name', ['../secret', '/secret', '.git/config', 'web/.cache/file'])
def test_allowlist_rejects_private_or_escaping_path(tmp_path, monkeypatch, name):
    (tmp_path/'tools').mkdir()
    (tmp_path/'tools/site-files.json').write_text(json.dumps(dict(schema='folds.static-files/1', files=[name])))
    monkeypatch.setattr(build_site, 'ROOT', tmp_path)
    with pytest.raises(ValueError, match='unsafe'):
        build_site.site_files()


def test_allowlist_rejects_symlink_parent(tmp_path, monkeypatch):
    (tmp_path/'tools').mkdir()
    (tmp_path/'real').mkdir()
    (tmp_path/'real/file').write_text('fixture')
    (tmp_path/'linked').symlink_to(tmp_path/'real', target_is_directory=True)
    (tmp_path/'tools/site-files.json').write_text(json.dumps(dict(schema='folds.static-files/1', files=['linked/file'])))
    monkeypatch.setattr(build_site, 'ROOT', tmp_path)
    with pytest.raises(ValueError, match='symlink'):
        build_site.site_files()


def test_build_never_overwrites_existing_output(tmp_path, monkeypatch):
    monkeypatch.setattr(build_site, 'ROOT', tmp_path)
    monkeypatch.setattr(build_site, 'check', lambda: None)
    monkeypatch.setattr(build_site, 'site_files', lambda: [])
    out = tmp_path/'outputs/site'
    out.mkdir(parents=True)
    (out/'keep').write_text('existing')
    with pytest.raises(ValueError, match='absent or empty'):
        build_site.build(out)
    assert (out/'keep').read_text() == 'existing'


@pytest.mark.parametrize('ref', ['/web/', '../../../outside'])
def test_nonportable_links_rejected(ref):
    with pytest.raises(ValueError):
        local_target('web/story/index.html', ref)


def test_relative_state_link_retains_path_and_needs_no_domain():
    assert local_target('web/story/index.html', '../grow/?from=wonderloom#scene=fork&frame=5') == 'web/grow'


@pytest.mark.parametrize('asset', ['https://example.org/app.js', '//example.org/app.js'])
def test_external_reading_allowed_external_runtime_rejected(asset):
    parser = References()
    parser.feed('<a href="https://wonderloom.space/writing/folds/">read</a>')
    assert len(parser.links) == 1
    with pytest.raises(ValueError, match='external runtime asset'):
        parser.feed(f'<script src="{asset}"></script>')


def test_artifact_rejects_unlisted_file(tmp_path, monkeypatch):
    (tmp_path/'index.html').write_text('<!doctype html>')
    (tmp_path/'.nojekyll').write_text('')
    (tmp_path/'private.txt').write_text('accidental file')
    monkeypatch.setattr(check_site, 'site_files', lambda: ['index.html'])
    monkeypatch.setattr(check_site, 'DIRECTORY_INDEXES', [])
    with pytest.raises(ValueError, match='artifact differs'):
        check_site.check_site(tmp_path)


@pytest.mark.parametrize('attribute', ['data-src', 'data-poster', 'srcset', 'data-srcset', 'data-poster-srcset'])
def test_deferred_and_responsive_external_assets_rejected(attribute):
    value = 'https://example.org/image.webp'
    if 'srcset' in attribute:
        value += ' 800w'
    with pytest.raises(ValueError, match='external runtime asset'):
        References().feed(f'<img {attribute}="{value}">')


def test_responsive_candidates_all_checked():
    parser = References()
    parser.feed('<img data-srcset="small.webp 360w, large.webp 1080w">')
    assert parser.links == ['small.webp', 'large.webp']
    with pytest.raises(ValueError, match='invalid responsive'):
        parser.feed('<img srcset="large.webp bad">')


def test_display_policy_never_upsamples_and_reuses_sources():
    from story_media import policy, variants
    record = policy()
    displays = variants(record)
    assert len(displays) == len(set(displays))
    for source, w, h in displays.values():
        sw, sh = record['sources'][source]
        assert 0 < w <= sw and h == round(sh*w/sw)


@pytest.fixture
def display_fixture(tmp_path, monkeypatch):
    from PIL import Image
    import story_media
    source = 'web/story/media/stage1/fixture.webp'
    root, out = tmp_path/'source', tmp_path/'out'
    record = dict(widths=[4, 8, 20], sources={source:[8, 6]})
    monkeypatch.setattr(story_media, 'policy', lambda root=None: record)
    for tree in (root, out):
        (tree/source).parent.mkdir(parents=True)
        Image.new('RGB', (8, 6), '#958574').save(tree/source, 'WEBP')
    (root/story_media.STORY).write_text('<html><body><img src="media/stage1/fixture.webp"></body></html>')
    story_media.build_media(out, root)
    return story_media, root, out


def test_display_repeatable_and_intact(display_fixture, tmp_path):
    media, root, out = display_fixture
    second = tmp_path/'second'
    (second/media.STORY).parent.mkdir(parents=True)
    media.build_media(second, root)
    for name in media.check_media(out, root) | {media.STORY}:
        assert (out/name).read_bytes() == (second/name).read_bytes()
    assert len(media.variants(media.policy())) == 2  # 20px capped/deduplicated to 8px.


@pytest.mark.parametrize('damage', ['missing', 'wrong-image', 'wrong-srcset', 'original'])
def test_display_artifact_damage_rejected(display_fixture, damage):
    from PIL import Image
    media, root, out = display_fixture
    target = out/next(iter(media.variants(media.policy())))
    if damage == 'missing':
        target.unlink()
    elif damage == 'wrong-image':
        Image.new('RGB', (4, 3), 'red').save(target, 'WEBP')
    elif damage == 'wrong-srcset':
        path = out/media.STORY
        path.write_text(path.read_text().replace('fixture-8.webp', 'missing.webp'))
    else:
        (out/'web/story/media/stage1/fixture.webp').write_bytes(b'changed')
    with pytest.raises((ValueError, FileNotFoundError)):
        media.check_media(out, root)


def test_display_namespace_collisions_rejected():
    from story_media import variants
    record = dict(widths=[360], sources={
        'web/story/media/stage1/same.webp':[800,600],
        'web/story/media/stage2/same.webp':[800,600],
    })
    with pytest.raises(ValueError, match='collision'):
        variants(record)


@pytest.mark.parametrize('label', ['A & B', 'literal &amp; marker', '"quoted" <detail>'])
def test_display_attribute_entities_round_trip(label):
    from html import escape
    from html.parser import HTMLParser
    from story_media import story_html
    record = dict(widths=[360], sources={'web/story/media/stage1/sample.webp':[800,600]})
    rendered = story_html(record, '<img src="media/stage1/sample.webp" alt="'+escape(label, quote=True)+'">')
    class AttributeReader(HTMLParser):
        def handle_starttag(self, tag, attrs):
            self.values = dict(attrs)
    reader = AttributeReader()
    reader.feed(rendered)
    assert reader.values['alt'] == label
