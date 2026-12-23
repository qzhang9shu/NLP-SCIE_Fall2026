"""Tool declarations and the only allowed dispatch targets."""
from importlib import import_module


def _function(name, description, required, **properties):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": [required],
                "additionalProperties": False,
            },
        },
    }


TOOLS = [
    _function(
        "query_library_seats", "查询图书馆某层的模拟空位，可限定区域。", "floor",
        floor={"type": "integer", "minimum": 1, "maximum": 5},
        area={"enum": ["A", "B"]},
    ),
    _function(
        "query_canteen_menu", "查询指定日期的食堂模拟菜单，可限定食堂或餐次。", "date",
        date={"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
        canteen={"enum": ["一食堂", "二食堂"]},
        meal={"enum": ["早餐", "午餐", "晚餐"]},
    ),
]
_MODULES = {"query_library_seats": ".tools.seats", "query_canteen_menu": ".tools.menu"}


def _error(code, message):
    return {"ok": False, "data": None, "error": {
        "code": code, "message": message, "retryable": code == "TOOL_TIMEOUT",
    }}


def run_tool(name: str, args: dict) -> dict:
    """Handlers validate types before ranges, so a bad floor gets the right code."""
    if name not in _MODULES:
        return _error("UNKNOWN_TOOL", "不支持该查询工具。")
    if not isinstance(args, dict):
        return _error("INVALID_ARGS", "查询参数应为对象。")
    try:
        handler = getattr(import_module(_MODULES[name], __package__), name)
        result = handler(args)
        if result["ok"] is True and isinstance(result["data"], dict) and result["error"] is None:
            return result
        if result["ok"] is False and result["data"] is None and isinstance(result["error"], dict):
            return result
    except TimeoutError:
        return _error("TOOL_TIMEOUT", "查询超时，请稍后重试。")
    except Exception:
        # Never forward filesystem paths or implementation errors to the model.
        return _error("TOOL_FAILURE", "模拟数据暂时无法读取，请稍后重试。")
    return _error("TOOL_FAILURE", "查询结果格式异常，请稍后重试。")
