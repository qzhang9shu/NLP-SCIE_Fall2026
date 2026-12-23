"""Local web entry point. Run with `python app.py`."""

import os
import re
import sqlite3
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import BadRequest

import saved_plans
from planner import evaluate, add_advice
from campus import AMENITIES, KINDS, PLANS, VENUES
from agent import itinerary_tool, DEFAULT_BASE_URL, ChatCompletions, Dialogue, ModelError, chat, public_criteria
from library import (
    BANDS,
    LibraryError,
    confirm,
    current_time,
    database,
    initialize,
    list_reservations,
    next_window,
    normalize_criteria,
    parse_window,
    preferences,
    propose,
    public_window,
    save_preferences,
    walking_speed,
    set_walking_speed,
    seed_days,
    snapshot,
)
from model_settings import ModelSettings, check_connection


ROOT = Path(__file__).resolve().parent


def create_app(config=None):
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.config.from_mapping(
        DATABASE=os.environ.get("LIBRARY_DB") or ROOT / "instance" / "library.sqlite3",
        CLOCK=current_time,
        MAX_CONTENT_LENGTH=64_000,
        MODEL_CLIENT=None,
    )
    if config:
        app.config.update(config)
    initialize(app.config["DATABASE"])
    settings = ModelSettings(
        ChatCompletions(
            os.environ.get("LIBRARY_LLM_BASE_URL", DEFAULT_BASE_URL),
            os.environ.get("LIBRARY_LLM_MODEL", ""),
            os.environ.get("LIBRARY_LLM_API_KEY", ""),
        )
    )
    dialogues, dialogue_lock = {}, Lock()

    def dialogue(payload):
        thread = payload.get("thread")
        if not isinstance(thread, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{6,80}", thread):
            raise LibraryError("invalid_thread", "对话已失效，请开启新对话。")
        with dialogue_lock:
            if thread not in dialogues:
                dialogues[thread] = Dialogue()
            return dialogues[thread]

    def payload():
        if not request.is_json:
            raise LibraryError("invalid_request", "请求需要使用 JSON。")
        value = request.get_json()
        if not isinstance(value, dict):
            raise LibraryError("invalid_request", "请求内容不完整。")
        return value

    def model_client(db):
        return app.config["MODEL_CLIENT"] or settings.active(db)[0]

    def local_settings_request():
        # A browser from a different origin must never be able to change the
        # endpoint to which this instance sends its API key.
        host = urlsplit(request.host_url).hostname
        origin = request.headers.get("Origin")
        if host not in ("localhost", "127.0.0.1", "::1") or (
            origin is not None and origin.rstrip("/") != request.host_url.rstrip("/")
        ):
            raise LibraryError("local_settings_only", "请在应用的本机页面打开模型设置。")

    @app.errorhandler(LibraryError)
    def library_error(error):
        return jsonify(error.result()), 400

    @app.errorhandler(BadRequest)
    def invalid_request(_):
        return jsonify(ok=False, message="无法读取请求，请刷新后重试。"), 400

    @app.errorhandler(sqlite3.Error)
    def database_error(_):
        return jsonify(ok=False, message="模拟数据库暂时不可用，请稍后重试。"), 503

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/bootstrap")
    def bootstrap():
        now = app.config["CLOCK"]()
        with database(app.config["DATABASE"]) as db:
            stored = public_criteria(preferences(db))
            speed = walking_speed(db)
            ready = getattr(model_client(db), "ready", True)
        return jsonify(
            now=now.isoformat(timespec="seconds"),
            window=next_window(now),
            preferences=stored,
            walking_speed=speed,
            venues=VENUES,
            types=KINDS,
            facilities=AMENITIES,
            distance_bands=BANDS,
            model_ready=ready,
        )

    @app.get("/api/model-settings")
    def read_model_settings():
        local_settings_request()
        with database(app.config["DATABASE"]) as db:
            response = jsonify(settings.status(db))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/model-settings")
    def save_model_settings():
        local_settings_request()
        body = payload()
        with database(app.config["DATABASE"]) as db:
            selected = settings.candidate(db, body)
            settings.save(db, selected)
            response = jsonify(ok=True, **settings.status(db))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/model-settings/test")
    def test_model_settings():
        local_settings_request()
        body = payload()
        with database(app.config["DATABASE"]) as db:
            selected = settings.candidate(db, body)
        try:
            check_connection(selected)
        except ModelError as error:
            raise LibraryError("model_probe_failed", str(error)) from None
        return jsonify(ok=True, message="连接成功，模型已完成测试工具调用和回复。")

    @app.get("/api/layout/<int:floor>")
    @app.get("/api/layout/<venue>/<int:floor>")
    def layout(floor, venue="qwc"):
        if (venue, floor) not in PLANS:
            raise LibraryError("invalid_floor", "请核对地点与楼层。")
        return jsonify(PLANS[venue, floor])

    @app.post("/api/state")
    def state():
        body = payload()
        venue = body.get("venue", "qwc")
        floor = body.get("floor", 1)
        if not isinstance(venue, str) or type(floor) is not int or (venue, floor) not in PLANS:
            raise LibraryError("invalid_floor", "可以查看四楼和五楼。")
        now = app.config["CLOCK"]()
        start, end = parse_window(body.get("window"), now, venue=venue)
        with database(app.config["DATABASE"]) as db:
            seed_days(db, now)
            details = snapshot(db, start, end, floor, venue)
        counts = {
            key: sum(v["state"] == key for v in details.values()) for key in ("free", "occupied", "mine", "broken")
        }
        return jsonify(
            venue=venue,
            floor=floor,
            seats=details,
            counts=counts,
            window=public_window(start, end),
            as_of=now.isoformat(timespec="seconds"),
            bookable=(VENUES[venue]["bookable"] and start >= int(now.timestamp()) and end - start > 1),
        )

    @app.get("/api/reservations")
    def reservations():
        with database(app.config["DATABASE"]) as db:
            return jsonify(reservations=list_reservations(db, app.config["CLOCK"]()))

    @app.post("/api/appointment")
    def appointment():
        body = payload()
        action, now = body.get("action"), app.config["CLOCK"]()
        key = body.get("seat_id") if action == "book" else body.get("reservation_id")
        with database(app.config["DATABASE"]) as db:
            seed_days(db, now)
            return jsonify(confirmation=propose(db, now, action, key, body.get("window")))

    @app.post("/api/confirm")
    def confirmation():
        body = payload()
        token = body.get("token")
        if not isinstance(token, str) or not 1 <= len(token) <= 64:
            raise LibraryError("invalid_confirmation", "请使用有效的确认卡。")
        dialog = dialogue(body) if body.get("thread") else None
        now = app.config["CLOCK"]()
        with database(app.config["DATABASE"]) as db:
            seed_days(db, now)
            result = confirm(db, now, token)
        if dialog:
            with dialog.lock:
                if any(c["token"] == token for c in dialog.cards):
                    dialog.forget_card(token)
                    dialog.messages.extend(
                        [
                            {"role": "user", "content": "我已在卡片上确认。"},
                            {"role": "assistant", "content": result["message"]},
                        ]
                    )
        return jsonify(result)

    @app.post("/api/walking-speed")
    def update_walking_speed():
        body = payload()
        dialog = dialogue(body) if "thread" in body else Dialogue()
        speed, now = body.get("speed"), app.config["CLOCK"]()
        with dialog.lock, database(app.config["DATABASE"]) as db:
            trip = dialog.itinerary
            metrics = None
            if trip and trip["legs"]:
                seed_days(db, now)
            set_walking_speed(db, speed)
            if trip and trip["legs"]:
                # Preserve the selected venues, time slots and confirmation tokens.
                _, revised = evaluate(trip["stops"], speed=speed)
                revised["compare"] = False
                add_advice(db, now, dialog.specs, revised)
                metrics = {k: revised[k] for k in ("legs", "walking_speed", "minutes", "warnings", "suggestions")}
            db.commit()
            if metrics:
                trip.update(metrics)
            return jsonify(ok=True, walking_speed=speed, metrics=metrics)

    @app.post("/api/preferences")
    def store_preferences():
        body = payload()
        dialog = dialogue(body)
        with dialog.lock, database(app.config["DATABASE"]) as db:
            editing = body.get("action") == "edit"
            if editing:
                if not isinstance(body.get("criteria"), list):
                    raise LibraryError("invalid_criteria", "请提供编辑后的偏好列表。")
                criteria = normalize_criteria(body["criteria"])
                dialog.last_criteria = None
            else:
                criteria = dialog.memory_card if body.get("action") == "confirm" else dialog.last_criteria
            if not editing and not criteria:
                raise LibraryError("no_preferences", "请先完成一次含偏好的选座，或在聊天中告诉助手你的长期偏好。")
            saved = save_preferences(db, criteria)
            dialog.memory_card = None
            dialog.messages.extend(
                [
                    {"role": "user", "content": "更新已存选座偏好。" if editing else "保存这些选座偏好。"},
                    {"role": "assistant", "content": "已保存，新对话会自动读取。" if saved else "已清空偏好。"},
                ]
            )
        return jsonify(ok=True, preferences=public_criteria(saved))

    @app.get("/api/itineraries")
    def saved_itineraries():
        with database(app.config["DATABASE"]) as db:
            return jsonify(plans=saved_plans.list_plans(db, app.config["CLOCK"]()))

    @app.post("/api/itineraries")
    def save_itinerary():
        body = payload()
        dialog = dialogue(body)
        with dialog.lock, database(app.config["DATABASE"]) as db:
            return jsonify(ok=True, id=saved_plans.save(db, dialog, body, app.config["CLOCK"]()))

    @app.post("/api/itineraries/<plan_id>/remove")
    def remove_itinerary(plan_id):
        payload()
        with database(app.config["DATABASE"]) as db:
            saved_plans.remove(db, plan_id)
        return jsonify(ok=True)

    @app.post("/api/itineraries/<plan_id>/open")
    def open_itinerary(plan_id):
        body = payload()
        dialog, now = dialogue(body), app.config["CLOCK"]()
        with dialog.lock, database(app.config["DATABASE"]) as db:
            specs = saved_plans.reopen(db, plan_id, body.get("date"), now)
            seed_days(db, now)
            result = itinerary_tool(db, now, dialog, {"stops": specs})
            data = dict(
                itinerary=result, confirmations=[], trace=[], answer="已按所选日期重新查座。可继续修改行程。"
            )
            return jsonify(saved_plans.attach_draft(dialog, data, now))

    @app.post("/api/itinerary/retry")
    def retry_stop():
        body = payload()
        dialog = dialogue(body)
        idx = body.get("index")
        now = app.config["CLOCK"]()
        with dialog.lock, database(app.config["DATABASE"]) as db:
            if (
                not dialog.itinerary
                or type(idx) != int
                or not 0 <= idx < len(dialog.specs)
                or dialog.itinerary["stops"][idx]["status"] not in ("error", "full")
            ):
                raise LibraryError("invalid_retry", "请重试当前行程中未成功的站点。")
            seed_days(db, now)
            result = itinerary_tool(
                db, now, dialog, {"stops": dialog.specs, "compare": dialog.itinerary["compare"]}, retry=idx
            )
            data = dict(itinerary=result, confirmations=dialog.cards, answer="已重新查询该站。", trace=[])
            return jsonify(saved_plans.attach_draft(dialog, data, now))

    @app.post("/api/chat")
    def conversation():
        body = payload()
        text = body.get("text")
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 1200:
            raise LibraryError("invalid_text", "请输入 1–1200 字的座位问题。")
        dialog, now = dialogue(body), app.config["CLOCK"]()
        view = body.get("view")
        context = None
        if isinstance(view, dict):
            try:
                venue = view.get("venue", "qwc")
                start, end = parse_window(view.get("window"), now, venue=venue)
                context = {
                    "venue": venue,
                    "floor": view.get("floor") if view.get("floor") in (4, 5) else None,
                    "window": public_window(start, end),
                }
            except LibraryError:
                pass
        with dialog.lock, database(app.config["DATABASE"]) as db:
            seed_days(db, now)
            data = chat(db, now, dialog, model_client(db), text.strip(), context)
            saved_plans.attach_draft(dialog, data, now)
        return jsonify(data)

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.environ.get("LIBRARY_PORT", "8876")))
