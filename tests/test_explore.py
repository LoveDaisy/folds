"""Exercise the standard-library entry point, actual HTTP routes and browser target."""
import importlib.util
from functools import partial
from html.parser import HTMLParser
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
import re
import socket
import subprocess
import sys
from threading import Thread
from unittest.mock import patch
from urllib.parse import urldefrag, urljoin, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("explore", ROOT / "explore.py")
explore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(explore)


@pytest.fixture
def server():
    instance = ThreadingHTTPServer(("127.0.0.1", 0), partial(explore.Handler, directory=str(ROOT)))
    thread = Thread(target=instance.serve_forever)
    thread.start()
    try:
        yield instance
    finally:
        instance.shutdown()
        thread.join()
        instance.server_close()


def test_routes_and_loopback(server):
    assert server.server_address[0] == "127.0.0.1"
    conn = HTTPConnection(*server.server_address, timeout=5)
    try:
        for method in ["GET", "HEAD"]:
            for root in ["/", "/?entry=probe"]:
                conn.request(method, root)
                response = conn.getresponse()
                assert response.status == 302
                assert response.getheader("Location") == "/web/grow/" + ("?entry=probe" if "?" in root else "")
                assert response.read() == b""
        for path, marker in [("/web/", b'app.mjs'), ("/web/grow/", b'overfold-nav'),
                             ("/web/story/", b'story.mjs'),
                             ("/experiments/ring/data/v1/map.json", b'runs')]:
            conn.request("GET", path)
            response = conn.getresponse()
            assert response.status == 200
            body = response.read()
            assert marker in body
        conn.request("GET", "/web/grow/app.mjs")
        response = conn.getresponse()
        assert response.status == 200
        assert response.getheader("Content-Type") == "text/javascript"
        response.read()
        conn.request("POST", "/web/grow/")
        assert conn.getresponse().status == 501
    finally:
        conn.close()


@pytest.mark.parametrize("no_open", [False, True])
def test_main_opens_exact_printed_work_and_reports_actual_port(no_open, capsys):
    arguments = ["explore.py", "--port", "0"] + (["--no-open"] if no_open else [])
    with patch.object(sys, "argv", arguments), patch.object(explore.webbrowser, "open") as opened, \
            patch.object(ThreadingHTTPServer, "serve_forever", side_effect=KeyboardInterrupt):
        explore.main()
    output = capsys.readouterr().out
    url = re.search(r"作品入口：(http://127\.0\.0\.1:(\d+)/web/grow/)\n", output)
    assert url and int(url[2]) > 0
    assert f"研究浏览器：http://127.0.0.1:{url[2]}/web/\n" in output
    assert f"三幕展览：http://127.0.0.1:{url[2]}/web/story/\n" in output
    assert "只读本机预计算样本" in output
    if no_open:
        opened.assert_not_called()
    else:
        opened.assert_called_once_with(url[1])


def test_real_cli_no_open_from_other_directory(tmp_path):
    child = subprocess.Popen([sys.executable, "-S", str(ROOT / "explore.py"), "--port", "0", "--no-open"],
                             cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        assert child.stdout.readline().strip() == "万物成形 · 褶皱"
        line = child.stdout.readline().strip()
        port = int(re.search(r"127\.0\.0\.1:(\d+)", line)[1])
        conn = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET", "/")
            response = conn.getresponse()
            assert response.status == 302
            assert response.getheader("Location") == "/web/grow/"
        finally:
            conn.close()
    finally:
        child.terminate()
        child.wait(timeout=5)
        child.stdout.close()


def test_explicit_busy_port_fails_cleanly(tmp_path):
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        result = subprocess.run([sys.executable, "-S", str(ROOT / "explore.py"), "--no-open", "--port", str(occupied.getsockname()[1])],
                                cwd=tmp_path, capture_output=True, text=True, timeout=5)
    assert result.returncode == 1
    assert "启动失败" in result.stderr and "--port 8766" in result.stderr


class StoryPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.section = None
        self.elements = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section":
            self.section = attrs["id"]
        self.elements.append((self.section, tag, attrs))

    def handle_endtag(self, tag):
        if tag == "section":
            self.section = None

    def sources(self, section, tag):
        key = "href" if tag == "a" else "src"
        return {attrs.get("data-"+key, attrs.get(key)) for part, kind, attrs in self.elements if part == section and kind == tag}


def test_story_local_assets_and_exhibits(server):
    conn = HTTPConnection(*server.server_address, timeout=5)

    def get(path):
        conn.request("GET", path)
        response = conn.getresponse()
        assert response.status == 200, path
        body = response.read()
        assert body, path
        return body

    page = StoryPage()
    try:
        page.feed(get("/web/story/").decode())
        ids = {attrs["id"] for _, _, attrs in page.elements if "id" in attrs}
        paths = set()
        for _, tag, attrs in page.elements:
            if tag == "video":
                assert {"controls", "muted", "playsinline", "data-poster"} <= attrs.keys()
            for key in ("href", "src", "poster", "data-src", "data-poster"):
                if key not in attrs:
                    continue
                target = urljoin("/web/story/", attrs[key])
                if urlsplit(target).netloc:
                    assert tag == 'a' and key == 'href'
                    assert urlsplit(target).scheme == 'https'
                    assert urlsplit(target).netloc in {'wonderloom.space', 'github.com'}
                    continue
                assert not urlsplit(target).scheme and not urlsplit(target).netloc, target
                path, fragment = urldefrag(target)
                if path == "/web/story/":
                    assert fragment in ids
                else:
                    paths.add(path)
        for path in sorted(paths):
            get(path)
    finally:
        conn.close()

    # A valid URL in the wrong act, or only used as a poster, isn't an exhibit.
    exhibits = [
        ("free", "sparassis-hero sparassis-top sparassis-split-wireframe wood-ear-hero "
                 "wood-ear-backlit collision-compare", "sparassis wood-ear"),
        ("cage", "walnut-hero walnut-top walnut-in-shell walnut-in-shell-wood walnut-in-shell-glass "
                 "walnut-cage-compare walnut-thickness-compare", "walnut"),
        ("cortex", "brain-hero brain-top brain-cutaway brain-thickness-matrix", "brain"),
    ]
    for stage, (section, photos, films) in enumerate(exhibits, 1):
        prefix = f"media/stage{stage}/"
        assert page.sources(section, "img") == {prefix + name + ".webp" for name in photos.split()}
        assert page.sources(section, "video") == {prefix + name + "-growth.mp4" for name in films.split()}
    assert {urljoin('/web/story/', u) for u in page.sources("free", "iframe")} == {"/web/toys/growth.html?embed=1"}
    assert {urljoin('/web/story/', u) for u in page.sources("cortex", "iframe")} == {"/web/toys/cortex.html?embed=1"}
    assert {urljoin('/web/story/', u) for u in page.sources("lenses", "a") if not urlsplit(u).netloc} == {
        "/web/#view=ring&scenario=seeds&beta=0.00005&seed=19&g=0.18",
        "/web/#view=ring&scenario=flat&beta=0.0008&g=0.06",
        "/web/grow/#scene=fork&compare=1&frame=5&trace=1",
        "/web/grow/#scene=overfold&pair=resolution&compare=1&frame=7",
    }


def test_story_deferred_sources_and_observation_labels():
    page = StoryPage()
    page.feed((ROOT / "web/story/index.html").read_text())
    images = [a for _, tag, a in page.elements if tag == "img" and "data-src" in a]
    assert len(images) == 17
    assert all("src" not in a and "srcset" not in a for a in images)
    assert {a["data-src"]: a.get("data-view") for a in images}["media/stage1/wood-ear-backlit.webp"] == "看透光"
    assert {a["data-src"]: a.get("data-view") for a in images}["media/stage1/wood-ear-hero.webp"] == "看光泽"
    videos = [a for _, tag, a in page.elements if tag == "video"]
    assert len(videos) == 4 and all("poster" not in a and a["preload"] == "none" for a in videos)
    opening = [a for _, tag, a in page.elements if tag == "img" and a.get("fetchpriority") == "high"]
    assert len(opening) == 2
    assert {a["src"] for a in opening} == {"media/stage2/walnut-top.webp", "media/stage3/brain-top.webp"}
