"""Local launcher. Reuse a compatible local server on repeated double-clicks."""
import argparse
import json
import socket
import threading
import time
import webbrowser
from urllib.request import ProxyHandler, build_opener

from uuid import uuid4

import uvicorn


def ready(url):
    try:
        with build_opener(ProxyHandler({})).open(url + "api/home", timeout=1) as reply:
            home = json.load(reply)
            return isinstance(home, dict) and {"translation_total", "book_id", "learn_total"} <= home.keys()
    except (OSError, ValueError):
        return False


def open_home(url):
    # Give each launch a fresh document URL so a cached HTML shell cannot select old assets.
    webbrowser.open_new_tab(f"{url}?launch={uuid4().hex}#/")


def open_when_ready(url):
    for _ in range(60):
        if ready(url):
            open_home(url)
            return True
        time.sleep(0.4)
    return False


def launch(port, show):
    url = f"http://127.0.0.1:{port}/"
    if show:
        with socket.socket() as probe:
            probe.settimeout(0.5)
            occupied = probe.connect_ex(("127.0.0.1", port)) == 0
        if occupied:
            if ready(url):
                open_home(url)
                return
            raise SystemExit(f"端口 {port} 上的服务未能确认是新版词间，请关闭旧启动窗口后重试。")
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    uvicorn.run("app:app", host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="词间 · 本地考研词汇训练")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="服务就绪后打开浏览器")
    args = parser.parse_args()
    launch(args.port, args.open)
