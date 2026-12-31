"""Deterministic, build-only story display images; originals are never rewritten."""
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path
import re

from check_snapshot import ROOT

STORY = 'web/story/index.html'
GENERATED = 'web/story/media/display'
MANIFEST = GENERATED+'/manifest.json'
# Opening cover uses intrinsic width = frame height * 4/3 (1.18 / 1.12 frame ratios).
# Other CSS slots in story.css: wrap, 12-column grid, mobile figure cap, wide bleed.
SIZES = {
    'opening': '(max-width: 800px) min(102.824859vw, 610.169492px), (max-width: 1050px) min(63.194444vw, 101.190476svh), min(60.416667vw, 1000px, 101.190476svh)',
    'large': '(max-width: 800px) min(91vw, 560px), (max-width: 1050px) 53.083333vw, min(50.75vw, 840px)',
    'half': '(max-width: 800px) min(91vw, 560px), (max-width: 1050px) 45.5vw, min(43.5vw, 720px)',
    'wide': '(max-width: 580px) 99vw, (max-width: 1050px) 91vw, min(87vw, 1120px)',
}


def policy(root=ROOT):
    allowlist = json.loads((root/'tools/site-files.json').read_text())
    record = allowlist['story_media']
    widths, sources = record['widths'], record['sources']
    if widths != sorted(set(widths)) or not widths or not all(type(w) is int and 0 < w <= 2200 for w in widths):
        raise ValueError('invalid display widths')
    if len(sources) != 17 or not set(sources) <= set(allowlist['files']):
        raise ValueError('story sources must be 17 allowlisted originals')
    for name, dimensions in sources.items():
        if not re.fullmatch(r'web/story/media/stage[123]/[a-z-]+\.webp', name) or len(dimensions) != 2 or not all(type(n) is int and n > 0 for n in dimensions):
            raise ValueError('invalid story source: '+name)
    return record


def variants(record):
    result = {}
    for source, (width, height) in record['sources'].items():
        # Cap configured widths at native size, never upscale. A source
        # used by opening, view and poster maps to the same physical files.
        for w in sorted({min(w, width) for w in record['widths']}):
            name = f'{GENERATED}/{Path(source).stem}-{w}.webp'
            if name in result:
                raise ValueError('display path collision: '+name)
            result[name] = (source, w, round(height*w/width))
    return result


def candidates(record, source):
    return [(name.removeprefix('web/story/'), w) for name, (s, w, _) in variants(record).items() if s == source]


class StoryHTML(HTMLParser):
    def __init__(self, record):
        super().__init__(convert_charrefs=False)
        self.record, self.stack, self.output = record, [], []
        self.seen = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        raw = self.get_starttag_text()
        classes = set(' '.join(self.stack+[values.get('class', '')]).split())
        if tag == 'img':
            key = 'data-src' if 'data-src' in values else 'src'
            source = 'web/story/'+values.get(key, '')
            if source in self.record['sources']:
                self.seen.add(source)
                slot = 'opening' if 'split' in classes else 'wide' if 'wide' in classes else 'large' if classes & {'specimens', 'shell'} else 'half'
                options = candidates(self.record, source)
                values[key] = options[0][0]
                values['data-original'] = source.removeprefix('web/story/')
                prefix = 'data-' if key == 'data-src' else ''
                values[prefix+'srcset'] = ', '.join(f'{n} {w}w' for n, w in options)
                values[prefix+'sizes'] = SIZES[slot]
                raw = '<img '+ ' '.join(k if v is None else f'{k}="{escape(v, quote=True)}"' for k, v in values.items())+'>'
        if tag == 'video' and 'data-poster' in values:
            options = candidates(self.record, 'web/story/'+values['data-poster'])
            if not options:
                raise ValueError('unknown story poster')
            values['data-poster'] = options[0][0]
            values['data-poster-srcset'] = ', '.join(f'{n} {w}w' for n, w in options)
            raw = '<video '+' '.join(k if v is None else f'{k}="{escape(v, quote=True)}"' for k, v in values.items())+'>'
        self.output.append(raw)
        if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:
            self.stack.append(values.get('class', ''))

    def handle_endtag(self, tag):
        if self.stack:
            self.stack.pop()
        self.output.append(f'</{tag}>')

    def handle_data(self, data): self.output.append(data)
    def handle_entityref(self, name): self.output.append('&'+name+';')
    def handle_charref(self, name): self.output.append('&#'+name+';')
    def handle_comment(self, data): self.output.append('<!--'+data+'-->')
    def handle_decl(self, decl): self.output.append('<!'+decl+'>')


def story_html(record, text):
    parser = StoryHTML(record)
    parser.feed(text)
    if parser.seen != set(record['sources']):
        raise ValueError('story exhibit inventory differs')
    return ''.join(parser.output)


def build_media(out, root=ROOT):
    from PIL import Image, __version__
    if __version__ != '13.0.0':
        raise ValueError('formal display build requires Pillow==13.0.0 (build-only)')
    record = policy(root)
    files, originals = {}, {}
    for source, dimensions in record['sources'].items():
        data = (root/source).read_bytes()
        originals[source] = sha256(data).hexdigest()
        with Image.open(BytesIO(data)) as image:
            if list(image.size) != dimensions:
                raise ValueError('source dimensions differ: '+source)
            for name, (s, w, h) in variants(record).items():
                if s != source:
                    continue
                resized = image.resize((w, h), Image.Resampling.LANCZOS)
                target = out/name
                target.parent.mkdir(parents=True, exist_ok=True)
                resized.save(target, 'WEBP', quality=90, method=6, exact=True,
                             icc_profile=image.info.get('icc_profile', b''))
                data = target.read_bytes()
                files[name] = dict(source=source, width=w, height=h, bytes=len(data), sha256=sha256(data).hexdigest())
    (out/STORY).write_text(story_html(record, (root/STORY).read_text()))
    (out/MANIFEST).write_text(json.dumps(dict(schema='folds.story-display/1', encoder='Pillow 13.0.0 / WebP quality=90 method=6; Lanczos; full frame; ICC preserved', originals=originals, files=files), indent=2)+'\n')
    return len(files)+1


def check_media(out, root=ROOT):
    from PIL import Image
    record = policy(root)
    manifest = json.loads((out/MANIFEST).read_text())
    expected = variants(record)
    if manifest['schema'] != 'folds.story-display/1' or set(manifest['files']) != set(expected):
        raise ValueError('display inventory differs')
    originals = {name:sha256((root/name).read_bytes()).hexdigest() for name in record['sources']}
    if manifest['originals'] != originals:
        raise ValueError('display source identity differs')
    for name, (source, w, h) in expected.items():
        data = (out/name).read_bytes()
        entry = dict(source=source, width=w, height=h, bytes=len(data), sha256=sha256(data).hexdigest())
        if manifest['files'][name] != entry:
            raise ValueError('display bytes differ: '+name)
        with Image.open(BytesIO(data)) as image, Image.open(root/source) as original:
            image.load()
            if image.size != (w, h) or image.info.get('icc_profile') != original.info.get('icc_profile'):
                raise ValueError('display dimensions/color profile differ: '+name)
        if (out/source).read_bytes() != (root/source).read_bytes():
            raise ValueError('published original bytes differ: '+source)
    if (out/STORY).read_text() != story_html(record, (root/STORY).read_text()):
        raise ValueError('responsive story markup differs')
    return set(expected) | {MANIFEST}
