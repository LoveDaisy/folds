#!/usr/bin/env python3
"""Offline, loopback-only entry point; no Python packages or build step needed."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import webbrowser

ROOT = Path(__file__).resolve().parent


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript"}

    def send_head(self):
        path, separator, query = self.path.partition("?")
        if path == "/":
            self.send_response(302)
            self.send_header("Location", "/web/grow/" + (separator + query if separator else ""))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        return super().send_head()


def main():
    parser = argparse.ArgumentParser(description="万物成形 · 褶皱，本地离线探索")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, directory=str(ROOT)))
    except OSError as error:
        parser.exit(1, f"启动失败：{error}；可用 --port 8766 更换端口。\n")
    origin = f"http://127.0.0.1:{server.server_port}"
    url = origin + "/web/grow/"
    print(f"万物成形 · 褶皱\n作品入口：{url}\n研究浏览器：{origin}/web/\n"
          f"三幕展览：{origin}/web/story/\n"
          "只读本机预计算样本；不在线求解。按 Ctrl+C 退出。", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
