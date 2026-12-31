#!/usr/bin/env python3
"""Check the static artifact's file boundary and literal local dependencies."""
import argparse
from html.parser import HTMLParser
import json
import posixpath
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from build_site import DIRECTORY_INDEXES, site_files
from story_media import MANIFEST, check_media, policy, variants


class References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for key, value in attrs.items():
            if key in ('srcset', 'data-srcset', 'data-poster-srcset') and value:
                for candidate in value.split(','):
                    parts = candidate.split()
                    if len(parts) != 2 or not re.fullmatch(r'[1-9][0-9]*w', parts[1]):
                        raise ValueError('invalid responsive candidate: '+candidate)
                    self.handle_starttag(tag, [('src', parts[0])])
            if key in ('href', 'src', 'poster', 'data-src', 'data-poster', 'data-original') and value:
                url = urlsplit(value)
                if (key in ('src', 'poster', 'data-src', 'data-poster', 'data-original') or tag == 'link' and attrs.get('rel') == 'stylesheet') and (url.scheme in ('http', 'https') or url.netloc):
                    raise ValueError('external runtime asset: '+value)
                self.links.append(value)


def references(path):
    text = path.read_text()
    if path.suffix == '.html':
        parser = References()
        parser.feed(text)
        return parser.links
    if path.suffix == '.md':
        return re.findall(r'!?\[[^\]]*\]\(([^\s)]+)(?:\s+[^)]*)?\)', text)
    if path.suffix == '.mjs':
        return re.findall(r'\b(?:from\s+|import\s*)[\'"]([^\'"]+)[\'"]', text) + re.findall(r'<a\b[^>]*?\bhref=[\'"]([^\'"$]+)[\'"]', text)
    if path.suffix == '.css':
        return re.findall(r'url\([\'"]?([^\)\'" ]+)', text)
    return []


def local_target(name, ref):
    url = urlsplit(ref)
    if url.scheme or url.netloc or not url.path:
        return None
    if url.path.startswith('/'):
        raise ValueError('root-absolute dependency: '+name+' -> '+ref)
    target = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(url.path)))
    if target == '..' or target.startswith('../'):
        raise ValueError('dependency escapes site: '+name+' -> '+ref)
    return target


def check_site(root):
    expected = set(site_files()) | {'.nojekyll', MANIFEST} | set(DIRECTORY_INDEXES) | set(variants(policy()))
    actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    if actual != expected or any(p.is_symlink() for p in root.rglob('*')):
        raise ValueError('artifact differs from static allowlist')
    check_media(root)
    checked = 0
    for name in sorted(expected):
        path = root/name
        if path.suffix not in ('.html', '.md', '.mjs', '.css'):
            continue
        for ref in references(path):
            target = local_target(name, ref)
            if target is None:
                continue
            if (root/target).is_dir():
                target = posixpath.join(target, 'index.html')
            if target not in actual:
                raise ValueError('missing dependency: '+name+' -> '+ref)
            checked += 1
    for path in (root/'web/grow/data').glob('*.json'):
        for name in json.loads(path.read_text()).get('sources', {}):
            if name not in actual:
                raise ValueError('missing grow evidence: '+name)
    print(json.dumps(dict(status='passed', files=len(actual), literal_links=checked,
                          scope='static boundary, literal references and grow evidence paths')))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('site', type=Path)
    check_site(parser.parse_args().site.resolve())
