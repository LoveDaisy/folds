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
