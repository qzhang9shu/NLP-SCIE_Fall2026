"""Flask 应用工厂。"""
from __future__ import annotations

from pathlib import Path

from flask import Flask

_BASE = Path(__file__).resolve().parent  # web/


def create_app() -> Flask:
    """创建并配置 Flask 应用。"""
    app = Flask(
        __name__,
        template_folder=str(_BASE / "templates"),
        static_folder=str(_BASE / "static"),
    )

    from web.routes import api, pages

    app.register_blueprint(pages.bp)
    app.register_blueprint(api.bp)
    return app
