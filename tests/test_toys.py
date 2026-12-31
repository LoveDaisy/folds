"""Small offline checks for the two live browser mechanisms; no Chrome or npm."""
from http.client import HTTPConnection
from html.parser import HTMLParser
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOYS = ROOT / "web" / "toys"


def assert_offline_urls(text, *, html=False):
    """Exempt only reading anchor attributes, never matching runtime URL text."""
    replacements = []

    class ReadingLinks(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag != 'a':
                return
            raw = self.get_starttag_text()
            kept = []
            for name, value in attrs:
                if name == 'href' and value:
                    url = urlsplit(value)
                    if url.scheme or url.netloc:
                        assert url.scheme == 'https' and url.netloc in {'wonderloom.space', 'github.com'}, value
                        continue
                kept.append(name + '=' + repr(value))
            cleaned = '<a ' + ' '.join(kept) + '>'
            line, column = self.getpos()
            start = sum(len(s) for s in text.splitlines(keepends=True)[:line-1]) + column
            replacements.append((start, start+len(raw), cleaned))

    if html:
        ReadingLinks().feed(text)
        for start, end, cleaned in reversed(replacements):
            text = text[:start] + cleaned + text[end:]
    assert not re.search(r"(?:https?:)?//[\w.]", text), 'external URL outside approved reading anchor'


@pytest.mark.parametrize('host', ['wonderloom.space', 'github.com'])
def test_reading_anchor_is_allowed(host):
    assert_offline_urls(f'<a href="https://{host}/reading/">read</a>', html=True)


@pytest.mark.parametrize('text', [
    '<script src="https://wonderloom.space/app.mjs"></script>',
    '<img src="//github.com/image.png">',
    '<a href="https://wonderloom.space/" style="background:url(https://wonderloom.space/image.png)">read</a>',
    '<a href="https://example.org/">read</a>',
    '<a href="http://wonderloom.space/">read</a>',
    '<a href="//wonderloom.space/">read</a>',
    '<script>import "https://github.com/app.mjs"</script>',
    '<a title=\' href="https://wonderloom.space/image.png"\' href="local.html">read</a>',
])
def test_external_runtime_and_unapproved_navigation_rejected(text):
    with pytest.raises(AssertionError):
        assert_offline_urls(text, html=True)


def test_live_physics():
    node = shutil.which("node")
    assert node, "Node 22+ is required for the browser simulation checks"
    result = subprocess.run([node, str(TOYS / "check-physics.mjs")], cwd=ROOT,
                            capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert len(report["growth"]) == 6
    assert len(report["cortex"]) == 3
    assert report["gradientError"] < 1e-6


def test_real_server_and_offline_asset_graph():
    child = subprocess.Popen([sys.executable, "-S", str(ROOT / "explore.py"), "--no-open", "--port", "0"],
                             cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        child.stdout.readline()
        port = int(re.search(r"127\.0\.0\.1:(\d+)", child.stdout.readline())[1])
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            for path in sorted(TOYS.iterdir()):
                if path.suffix not in {".html", ".mjs", ".css"}:
                    continue
                text = path.read_text()
                assert_offline_urls(text, html=path.suffix == '.html')
                assert "fetch(" not in text
                conn.request("GET", f"/web/toys/{path.name}" + ("?embed=1" if path.suffix == ".html" else ""))
                response = conn.getresponse()
                assert response.status == 200, path.name
                if path.suffix == ".mjs":
                    assert response.getheader("Content-Type").startswith("text/javascript")
                assert response.read() == path.read_bytes()
                refs = re.findall(r'''(?:src|href)=["'](\./[^"']+)["']|from\s+["'](\./[^"']+)["']''', text)
                for pair in refs:
                    assert (path.parent / next(x for x in pair if x)).is_file(), (path.name, pair)
        finally:
            conn.close()
    finally:
        child.terminate()
        child.wait(timeout=5)
        child.stdout.close()
