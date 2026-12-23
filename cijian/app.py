"""Run locally with python run.py, or uvicorn app:app."""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
import os

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine import Engine
from assessments import Assessments
from translation_window.server import TranslationPractice, translation_api
from model_settings import ModelSettings
from tutor import Tutor, settings

ROOT = Path(__file__).resolve().parent


class Goal(BaseModel):
    goal: int = Field(ge=0, le=50)


class BookSelection(BaseModel):
    book_id: str


class Mode(BaseModel):
    mode: Literal["learn", "review"]


class WordRef(BaseModel):
    word_id: str


class Familiar(WordRef):
    value: bool
    question_token: str | None = None


class Answer(BaseModel):
    token: str
    choice: str = Field(min_length=1, max_length=160)


class Token(BaseModel):
    token: str


class ConfusableAction(Token):
    add: bool = True


class Confusable(WordRef):
    other: str


class TestSelection(BaseModel):
    scope: Literal["eng1", "eng2", "mixed"] = "eng1"
    count: Literal[1, 3, 5] = 1


class TestItem(BaseModel):
    item_id: str = Field(min_length=1, max_length=100)


class TestDraft(TestItem):
    value: str = Field(max_length=4000)


class TestMark(TestItem):
    word_id: str | None = None
    add: bool = True


class Translation(TestItem):
    assessment: Literal["mastered", "practice"] | None = None


class Note(BaseModel):
    note_id: str | int | None = None
    word_id: str | None = None
    body: str = Field(min_length=1, max_length=2000)
    weak: bool = False
    word_ids: list[str] | None = Field(default=None, max_length=24)
    weak_word_ids: list[str] | None = Field(default=None, max_length=24)


class Lookup(BaseModel):
    word: str = Field(min_length=1, max_length=80)
    sentence: str = Field(default="", max_length=420)


class Notebook(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    word_id: str | None = None


class NotebookWord(WordRef):
    add: bool = True


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class ChatFocus(BaseModel):
    question: str = Field(min_length=1, max_length=3000)
    word_id: str | None = None
    attempt_token: str | None = None
    active_terms: list[str] = Field(default_factory=list, max_length=6)
    general: bool = False


class Chat(ChatFocus):
    history: list[ChatTurn] = Field(default_factory=list, max_length=25)
    lookup_sentence: str = Field(default="", max_length=420)


class Extract(BaseModel):
    question: str = Field(min_length=1, max_length=3000)
    answer: str = Field(min_length=1, max_length=14000)
    word_id: str | None = None


class ModelConfig(BaseModel):
    enabled: bool = True
    base_url: str = Field(max_length=400)
    model: str = Field(max_length=160)
    api_key: str = Field(default="", max_length=1000)
    clear_key: bool = False


def create_app(engine=None, tutor=None, model_settings=None, exam_bank=None):
    @asynccontextmanager
    async def lifespan(application):
        db_path = Path(os.environ.get("CIJIAN_DB", str(ROOT / "data" / "memory.sqlite3")))
        database = engine or Engine(db_path, ROOT / "data" / "book.json")
        application.state.engine = database
        config_path = Path(os.environ.get("CIJIAN_MODEL_SETTINGS", str(ROOT / ".model-settings.json")))
        config = model_settings or ModelSettings(config_path, settings())
        application.state.model_settings = config
        application.state.tutor = tutor or Tutor(database, config_loader=config.current)
        bank = exam_bank or ROOT / "data" / "weekly_exams.local.json"
        application.state.assessments = Assessments(database, application.state.tutor, bank)
        application.state.translation = TranslationPractice(database, application.state.tutor, application.state.assessments.groups)
        yield

    application = FastAPI(title="词间 · 考研英语", version="1.0", lifespan=lifespan)

    @application.exception_handler(ValueError)
    async def invalid(_, error):
        return JSONResponse({"detail": str(error)}, status_code=400)

    @application.exception_handler(KeyError)
    async def missing(_, error):
        return JSONResponse({"detail": "找不到对应的数据，请刷新后再试。"}, status_code=404)

    def engine_for(request):
        return request.app.state.engine

    @application.get("/api/home")
    def home(request: Request):
        return engine_for(request).home()

    @application.post("/api/goal")
    def goal(body: Goal, request: Request):
        return engine_for(request).set_goal(body.goal)

    @application.get("/api/books")
    def books(request: Request):
        return engine_for(request).books()

    @application.post("/api/books/select")
    def select(body: BookSelection, request: Request):
        return engine_for(request).select_book(body.book_id)

    @application.get("/api/words")
    def words(request: Request, q: str = "", status: str = "all", sort: str = "frequency", page: int = 1):
        return engine_for(request).words(q=q, status=status, sort=sort, page=page)

    @application.post("/api/lookup")
    def lookup(body: Lookup, request: Request):
        return request.app.state.tutor.lookup(body.word, body.sentence)

    @application.get("/api/word-references")
    def word_references(request: Request, q: str = ""):
        return engine_for(request).search_references(q)

    @application.get("/api/notebooks")
    def notebooks(request: Request, word_id: str | None = None):
        return engine_for(request).notebooks(word_id)

    @application.post("/api/notebooks")
    def create_notebook(body: Notebook, request: Request):
        return engine_for(request).create_notebook(body.name, body.word_id)

    @application.get("/api/notebooks/{ident}")
    def notebook(ident: str, request: Request):
        return engine_for(request).notebook(ident)

    @application.post("/api/notebooks/{ident}/words")
    def notebook_word(ident: str, body: NotebookWord, request: Request):
        return engine_for(request).change_notebook(ident, body.word_id, body.add)

    @application.get("/api/words/{word_id}")
    def word(word_id: str, request: Request, browse: bool = False, q: str = "",
             status: str = "all", sort: str = "frequency"):
        return engine_for(request).word(word_id, browse=browse, q=q, status=status, sort=sort)

    @application.get("/api/profile")
    def profile(request: Request, include_notes: bool = True):
        return engine_for(request).profile(include_notes)

    @application.post("/api/session")
    def session(body: Mode, request: Request):
        return engine_for(request).session(body.mode)

    @application.post("/api/session/begin")
    def begin(body: WordRef, request: Request):
        return engine_for(request).begin(body.word_id)

    @application.post("/api/answer")
    def answer(body: Answer, request: Request):
        return engine_for(request).answer(body.token, body.choice)

    @application.post("/api/session/hint")
    def hint(body: Token, request: Request):
        return engine_for(request).reveal_hint(body.token)

    @application.post("/api/confusables")
    def collect_confusable(body: ConfusableAction, request: Request):
        return engine_for(request).collect_confusable(body.token, body.add)

    @application.post("/api/confusables/remove")
    def remove_confusable(body: Confusable, request: Request):
        return engine_for(request).remove_confusable(body.word_id, body.other)

    @application.get("/api/tests")
    def test_status(request: Request):
        return request.app.state.assessments.status()

    @application.post("/api/tests/{kind}")
    def test_start(kind: Literal["daily", "weekly"], body: TestSelection, request: Request):
        return request.app.state.assessments.start(kind, body.scope, body.count)

    @application.get("/api/tests/runs/{ident}")
    def test_read(ident: str, request: Request):
        return request.app.state.assessments.read(ident)

    @application.post("/api/tests/runs/{ident}/draft")
    def test_draft(ident: str, body: TestDraft, request: Request):
        return request.app.state.assessments.draft(ident, body.item_id, body.value)

    @application.post("/api/tests/runs/{ident}/submit")
    def test_submit(ident: str, request: Request):
        return request.app.state.assessments.submit(ident)

    @application.post("/api/tests/runs/{ident}/mark")
    def test_mark(ident: str, body: TestMark, request: Request):
        return request.app.state.assessments.mark(ident, body.item_id, body.word_id, body.add)

    @application.post("/api/tests/runs/{ident}/translation")
    def test_translation(ident: str, body: Translation, request: Request):
        return request.app.state.assessments.translation(ident, body.item_id, body.assessment)

    @application.get("/api/tests/papers/{paper_id}")
    def original_paper(paper_id: str, request: Request):
        name = next((g["pdf"] for g in request.app.state.assessments.groups if g["paper_id"] == paper_id), None)
        path = (ROOT / name).resolve() if name else None
        if not path or not path.is_relative_to(ROOT) or path.suffix.casefold() != ".pdf" or not path.is_file():
            raise KeyError(paper_id)
        return FileResponse(path, media_type="application/pdf")

    @application.post("/api/familiar")
    def familiar(body: Familiar, request: Request):
        return engine_for(request).familiar(body.word_id, body.value, body.question_token)

    @application.post("/api/relearn")
    def relearn(body: WordRef, request: Request):
        return engine_for(request).relearn(body.word_id)

    @application.get("/api/notes")
    def notes(request: Request):
        return engine_for(request).notes()

    @application.post("/api/notes")
    def note(body: Note, request: Request):
        if not body.body.strip():
            raise ValueError("请填写笔记正文。")
        return engine_for(request).save_note(body.note_id, body.word_id, body.body.strip(), body.weak,
                                             word_ids=body.word_ids, weak_word_ids=body.weak_word_ids)

    @application.post("/api/notes/{note_id}/delete")
    def delete(note_id: str, request: Request):
        return engine_for(request).delete_note(note_id)

    @application.post("/api/weak/{word_id}/remove")
    def unflag(word_id: str, request: Request):
        return engine_for(request).unflag(word_id)

    @application.post("/api/ai/topic")
    def chat_topic(body: ChatFocus, request: Request):
        return request.app.state.tutor.topic(**body.model_dump())

    @application.post("/api/ai/chat")
    def chat(body: Chat, request: Request):
        if not body.question.strip():
            raise ValueError("请输入你想问的问题。")
        return request.app.state.tutor.chat(**body.model_dump())

    @application.post("/api/ai/summarize")
    def summarize(body: Extract, request: Request):
        return request.app.state.tutor.summarize(body.question, body.answer)

    @application.get("/api/model")
    def model_status(request: Request):
        config = request.app.state.model_settings
        return config.public(config.current())

    @application.post("/api/model")
    def save_model(body: ModelConfig, request: Request):
        return request.app.state.model_settings.save(**body.model_dump())

    @application.post("/api/model/test")
    def test_model(body: ModelConfig, request: Request):
        fields = {**body.model_dump(), "enabled": True}
        config = request.app.state.model_settings.draft(**fields)
        return request.app.state.tutor.test_connection(config)

    application.include_router(translation_api)
    application.mount("/translation-assets", StaticFiles(directory=ROOT / "translation_window/web"))
    application.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")
    application.mount("/", StaticFiles(directory=str(ROOT / "static"), html=True), name="web")
    return application


app = create_app()
