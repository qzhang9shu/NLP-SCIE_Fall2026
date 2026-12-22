"""FastAPI backend for the v5.0 demonstration UI."""
from __future__ import annotations

import json
import queue
import threading
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse

from api.schemas import ConfigPayload, MessagePayload, TestConfigPayload
from api.sessions import (
    COOKIE_NAME,
    EVENT_PATH,
    ROOT,
    ApiError,
    SessionStore,
    WebEventStore,
    list_evaluation_summaries,
)
from campus_agent.agent import run_turn
from campus_agent.providers import checks
from campus_agent.providers.presets import list_presets
from campus_agent.providers.protocol import ModelCallError, ModelClient
from eval.fixtures import TODAY as DEMO_TODAY

DIST_DIR = ROOT / "web" / "dist"


def create_app() -> FastAPI:
    app = FastAPI(title="校园智能查询助手", version="5.0")
    sessions = SessionStore()
    web_events = WebEventStore(EVENT_PATH)
    app.state.sessions = sessions
    app.state.web_events = web_events

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError):
        errors = [
            {"loc": list(error.get("loc", [])), "msg": error.get("msg", ""), "type": error.get("type", "")}
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"detail": "请求参数不合法。", "errors": errors},
        )

    @app.middleware("http")
    async def attach_session(request: Request, call_next):
        if not request.url.path.startswith("/api"):
            return await call_next(request)
        session, created = sessions.get_or_create(request.cookies.get(COOKIE_NAME))
        request.state.session = session
        response = await call_next(request)
        if created:
            response.set_cookie(
                COOKIE_NAME,
                session.id,
                max_age=60 * 60 * 24 * 7,
                httponly=True,
                samesite="lax",
                path="/",
            )
        return response

    @app.get("/api/presets")
    def get_presets(request: Request):
        return {"presets": list_presets(), "demo_today": DEMO_TODAY}

    @app.get("/api/configs")
    def list_configs(request: Request):
        return {"configs": request.state.session.list_configs()}

    @app.post("/api/configs")
    def create_config(payload: ConfigPayload, request: Request):
        config = request.state.session.create_config(payload.model_dump())
        return {"config": config}

    @app.put("/api/configs/{config_id}")
    def update_config(config_id: str, payload: ConfigPayload, request: Request):
        config = request.state.session.update_config(config_id, payload.model_dump())
        return {"config": config}

    @app.delete("/api/configs/{config_id}")
    def delete_config(config_id: str, request: Request):
        request.state.session.delete_config(config_id)
        return {"ok": True}

    @app.post("/api/configs/test-connection")
    def test_connection(payload: TestConfigPayload, request: Request):
        config = request.state.session.test_model_config(payload.model_dump())
        return checks.test_connection(config)

    @app.post("/api/configs/test-tools")
    def test_tools(payload: TestConfigPayload, request: Request):
        config = request.state.session.test_model_config(payload.model_dump())
        return checks.test_tool_call(config, DEMO_TODAY)

    @app.post("/api/configs/models")
    def list_config_models(payload: TestConfigPayload, request: Request):
        config = request.state.session.test_model_config(payload.model_dump())
        return checks.list_models(config)

    @app.get("/api/conversations")
    def list_conversations(request: Request):
        return {"conversations": request.state.session.list_conversations()}

    @app.post("/api/conversations")
    def create_conversation(request: Request):
        conversation = request.state.session.create_conversation()
        return {"conversation": conversation}

    @app.get("/api/conversations/{conversation_id}")
    def get_conversation(conversation_id: str, request: Request):
        return {"conversation": request.state.session.public_conversation(conversation_id)}

    @app.delete("/api/conversations/{conversation_id}")
    def delete_conversation(conversation_id: str, request: Request):
        request.state.session.delete_conversation(conversation_id)
        return {"ok": True}

    @app.post("/api/conversations/{conversation_id}/messages")
    def post_message(conversation_id: str, payload: MessagePayload, request: Request):
        session = request.state.session
        question = payload.message.strip()
        if not question:
            raise ApiError(400, "请输入问题。")
        conversation = session.get_conversation(conversation_id)
        model_config = session.resolve_chat_config(payload.config_id)
        if not conversation.lock.acquire(blocking=False):
            raise ApiError(409, "当前对话正在回答，请稍候。")
        try:
            session.mark_question(conversation, question)
        except Exception:
            conversation.lock.release()
            raise

        events_queue: queue.Queue = queue.Queue()
        turn_events: list[dict] = []

        def emit(event: dict) -> None:
            clean = web_events.handle(event)
            turn_events.append(clean)
            events_queue.put(("trace", clean))

        def worker() -> None:
            try:
                client = ModelClient(conversation.history.trace_id, model_config)
                answer = run_turn(
                    question,
                    conversation.history,
                    emit,
                    DEMO_TODAY,
                    call_model=client.call_model,
                    prompt_variant="B",
                )
                session.record_turn(
                    conversation,
                    question,
                    answer,
                    list(turn_events),
                    payload.config_id,
                )
                events_queue.put(
                    (
                        "end",
                        {
                            "answer": answer,
                            "trace_id": conversation.history.trace_id,
                            "conversation_id": conversation.id,
                            "config_id": payload.config_id,
                        },
                    )
                )
            except ModelCallError as exc:
                events_queue.put(
                    (
                        "error",
                        {
                            "message": exc.error["message"],
                            "code": exc.error["code"],
                        },
                    )
                )
            except Exception:
                events_queue.put(
                    ("error", {"message": "本次回答未完成，请稍后重试。", "code": "AGENT_FAILURE"})
                )
            finally:
                conversation.lock.release()
                events_queue.put(None)

        threading.Thread(target=worker, daemon=True).start()

        def stream():
            while True:
                item = events_queue.get()
                if item is None:
                    break
                kind, data = item
                yield f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/traces")
    def list_traces(request: Request):
        return {"traces": web_events.list_traces()}

    @app.get("/api/traces/{trace_id}")
    def get_trace(trace_id: str, request: Request):
        return {"trace_id": trace_id, "events": web_events.get_trace(trace_id)}

    @app.get("/api/evaluation/summaries")
    def evaluation_summaries(request: Request):
        return {"runs": list_evaluation_summaries()}

    @app.get("/{path:path}", include_in_schema=False)
    async def serve_spa(path: str):
        if path == "api" or path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        if DIST_DIR.is_dir():
            root = DIST_DIR.resolve()
            candidate = (DIST_DIR / path).resolve()
            try:
                candidate.relative_to(root)
            except ValueError:
                candidate = root / "__missing__"
            if candidate.is_file():
                return FileResponse(candidate)
            index = root / "index.html"
            if index.is_file():
                return FileResponse(index)
        return HTMLResponse(
            "<html><body style='font-family:sans-serif;padding:40px'>"
            "<h2>前端尚未构建</h2>"
            "<p>请在 web 目录执行 npm install 和 npm run build 后刷新。</p>"
            "</body></html>"
        )

    return app


app = create_app()
