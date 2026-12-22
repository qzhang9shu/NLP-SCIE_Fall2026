"""入口（薄）：初始化配置 → 迁移旧数据 → 启动 Flask → 自动打开浏览器。

业务逻辑下沉到 core/、services/、web/，本文件只做编排。
"""
from __future__ import annotations

import socket
import webbrowser
from threading import Timer

from core.database import init_db, migrate_if_needed
from web.app import create_app

DEFAULT_PORT = 5000


def find_free_port(start: int = DEFAULT_PORT, max_tries: int = 100) -> int:
    """从 start 起递增探测可用端口。"""
    for port in range(start, start + max_tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("未找到可用端口")


def main() -> None:
    init_db()
    migrate_if_needed()

    app = create_app()
    port = find_free_port(DEFAULT_PORT)
    url = f"http://127.0.0.1:{port}"

    # 延迟打开浏览器，等服务器就绪
    Timer(1.0, lambda: webbrowser.open(url)).start()
    print(f"LearnWords 已启动，请在浏览器访问：{url}")

    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
