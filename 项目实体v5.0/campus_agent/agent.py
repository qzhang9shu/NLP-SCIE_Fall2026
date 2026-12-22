"""Campus query loop. Only completed turns enter conversation memory."""
from copy import deepcopy
import json
from time import monotonic_ns
from uuid import uuid4

from .prompts.system import system_prompt
from .providers.protocol import ModelCallError, ModelClient
from .registry import TOOLS, run_tool

MAX_MODEL_CALLS = 5


class ConversationHistory(list):
    """One instance per chat. Only the message list is passed to the provider."""
    def __init__(self):
        super().__init__()
        self.trace_id = str(uuid4())
        self.seq = 0
        self.started_ns = None
        self.used_ids = set()

    def event(self, kind, payload, call_id=None):
        now = monotonic_ns()
        if self.started_ns is None:
            self.started_ns = now
        self.seq += 1
        return {"trace_id": self.trace_id, "seq": self.seq, "type": kind,
                "call_id": call_id, "elapsed_ms": (now - self.started_ns) // 1_000_000,
                "payload": deepcopy(payload)}


def _validate_result(result, used_ids):
    """Validate a whole batch before executing even the first call."""
    try:
        raw = result["assistant_message"]
        calls = result["tool_calls"]
        if not isinstance(calls, list) or raw["role"] != "assistant":
            raise ModelCallError("MODEL_PROTOCOL")
        if not calls:
            content = result["content"]
            if (result["finish_reason"] != "stop" or not isinstance(content, str)
                    or not content.strip() or raw.get("tool_calls")):
                raise ModelCallError("MODEL_PROTOCOL")
            return
        if result["finish_reason"] != "tool_calls":
            raise ModelCallError("MODEL_PROTOCOL")
        batch = set()
        for call in calls:
            ident, name = call["id"], call["name"]
            if (not isinstance(ident, str) or not ident.strip() or ident in used_ids
                    or ident in batch or not isinstance(name, str) or not name.strip()
                    or not isinstance(call["args"], dict)):
                raise ModelCallError("MODEL_PROTOCOL")
            batch.add(ident)
        used_ids.update(batch)
    except (TypeError, KeyError, AttributeError):
        raise ModelCallError("MODEL_PROTOCOL") from None


def run_turn(question, history, emit, today, *, call_model=None, prompt_variant="B") -> str:
    """Emit public events synchronously. A fake model never loads credentials."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("请输入问题。")
    if prompt_variant not in ("A", "B"):
        raise ValueError("未知提示词版本。")
    if isinstance(history, ConversationHistory):
        state = history
    elif isinstance(history, list) and not history:
        state = ConversationHistory()
    else:
        raise TypeError("多轮对话请使用 ConversationHistory。")
    emit(state.event("user_input", {"text": question}))
    pending = [{"role": "user", "content": question}]
    try:
        system = {"role": "system", "content": system_prompt(today, prompt_variant)}
        if call_model is None:
            call_model = ModelClient(state.trace_id).call_model
        for _ in range(MAX_MODEL_CALLS):
            messages = [system, *history, *pending]
            result = call_model(deepcopy(messages), deepcopy(TOOLS))
            _validate_result(result, state.used_ids)
            pending.append(deepcopy(result["assistant_message"]))
            if not result["tool_calls"]:
                answer = result["content"].strip()
                emit(state.event("final_answer", {"text": answer}))
                history.extend(pending)
                return answer
            for call in result["tool_calls"]:
                ident = call["id"]
                payload = {"name": call["name"], "args": call["args"]}
                emit(state.event("tool_call", payload, ident))
                response = run_tool(**payload)
                emit(state.event("tool_result", response, ident))
                pending.append({"role": "tool", "tool_call_id": ident,
                                "content": json.dumps(response, ensure_ascii=False, allow_nan=False)})
        error = {"code": "TURN_LIMIT", "message": "工具调用次数过多，请将问题拆开后重试。",
                 "retryable": False}
    except ModelCallError as exc:
        error = exc.error
    except Exception:
        # Do not surface raw provider, callback or local exception details.
        error = {"code": "AGENT_FAILURE", "message": "本次查询未完成，请稍后重试。",
                 "retryable": False}
    emit(state.event("error", error))
    return error["message"]
