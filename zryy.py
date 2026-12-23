# -*- coding: utf-8 -*-
"""
Created on Sun Dec 20 20:06:44 2026

@author: serein
"""

from __future__ import annotations
import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:
    raise SystemExit("当前 Python 没有 tkinter，请使用自带 tkinter 的 Python（如 Anaconda）运行。")
USE_LLM = True
API_KEY = ""  # 不在代码中硬编码密钥；运行时由 make_llm_caller 从环境变量读取（AGENT_LLM_API_KEY / DEEPSEEK_API_KEY / OPENAI_API_KEY）
BASE_URL = "https://api.deepseek.com"
MODEL = "deepseek-chat"
TRACE_PATH = Path("logs/gui_traces.jsonl")
# ======================== 1. 模拟数据 ========================
FLOORS = {1: "一楼", 2: "二楼", 3: "三楼", 4: "四楼"}
SEATS = {  # 楼层 -> (总座位, 已占用)
    "食堂": {1: (120, 74), 2: (96, 91), 3: (84, 70)},
    "图书馆": {
        1: (100, 55),
        2: (140, 112),
        3: (160, 102),
        4: (140, 132),
    },
}
MENU = [  # (日期, 餐次, 楼层, 菜名, 价格)
    # ---------- 今天 · 早餐 ----------
    ("今天", "早餐", 1, "鲜肉包", 2.5),
    ("今天", "早餐", 1, "小米粥", 2),
    ("今天", "早餐", 1, "茶叶蛋", 1.5),
    ("今天", "早餐", 2, "豆浆", 2.5),
    ("今天", "早餐", 2, "小笼包", 8),
    ("今天", "早餐", 2, "豆腐脑", 4),
    ("今天", "早餐", 3, "煎饼果子", 6),
    ("今天", "早餐", 3, "皮蛋瘦肉粥", 5),
    # ---------- 今天 · 午餐 ----------
    ("今天", "午餐", 1, "红烧鸡腿饭", 14),
    ("今天", "午餐", 1, "番茄炒蛋饭", 11),
    ("今天", "午餐", 1, "麻婆豆腐饭", 10),
    ("今天", "午餐", 2, "清炒时蔬", 6),
    ("今天", "午餐", 2, "糖醋里脊饭", 15),
    ("今天", "午餐", 2, "牛肉拉面", 15),
    ("今天", "午餐", 2, "香菇滑鸡饭", 13),
    ("今天", "午餐", 3, "酸菜鱼饭", 18),
    ("今天", "午餐", 3, "凉拌黄瓜", 5),
    ("今天", "午餐", 3, "扬州炒饭", 12),
    # ---------- 今天 · 晚餐 ----------
    ("今天", "晚餐", 1, "香煎鸡排饭", 15),
    ("今天", "晚餐", 1, "鱼香茄子饭", 11),
    ("今天", "晚餐", 1, "山药排骨汤", 8),
    ("今天", "晚餐", 2, "青椒肉丝饭", 13),
    ("今天", "晚餐", 2, "清蒸鲈鱼", 20),
    ("今天", "晚餐", 2, "手撕包菜", 7),
    ("今天", "晚餐", 3, "番茄牛腩面", 17),
    ("今天", "晚餐", 3, "木须肉饭", 14),
    # ---------- 明天 · 早餐 ----------
    ("明天", "早餐", 1, "南瓜粥", 3),
    ("明天", "早餐", 1, "菜包", 2),
    ("明天", "早餐", 1, "水煮蛋", 1.5),
    ("明天", "早餐", 2, "黑豆浆", 3),
    ("明天", "早餐", 2, "燕麦牛奶", 5),
    ("明天", "早餐", 2, "烧麦", 3),
    ("明天", "早餐", 3, "三明治", 6),
    ("明天", "早餐", 3, "玉米", 4),
    # ---------- 明天 · 午餐 ----------
    ("明天", "午餐", 1, "宫保鸡丁饭", 15),
    ("明天", "午餐", 1, "蒜蓉西兰花", 7),
    ("明天", "午餐", 1, "鱼香肉丝饭", 13),
    ("明天", "午餐", 2, "土豆炖牛腩饭", 18),
    ("明天", "午餐", 2, "紫菜蛋花汤", 3),
    ("明天", "午餐", 2, "番茄牛腩面", 17),
    ("明天", "午餐", 2, "猪脚饭", 18),
    ("明天", "午餐", 3, "麻辣香锅", 20),
    ("明天", "午餐", 3, "凉拌木耳", 6),
    ("明天", "午餐", 3, "蛋炒饭", 10),
    # ---------- 明天 · 晚餐 ----------
    ("明天", "晚餐", 1, "黑椒牛柳饭", 16),
    ("明天", "晚餐", 1, "上汤娃娃菜", 8),
    ("明天", "晚餐", 1, "冬瓜排骨汤", 9),
    ("明天", "晚餐", 2, "咖喱鸡饭", 15),
    ("明天", "晚餐", 2, "香菇滑鸡饭", 13),
    ("明天", "晚餐", 2, "清蒸鲈鱼", 20),
    ("明天", "晚餐", 3, "牛肉炒河粉", 16),
    ("明天", "晚餐", 3, "蚝油生菜", 6),
]
# ======================== 2. 两个模拟工具 ========================
def tool_schema(name, description, properties, required):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}}
TOOLS = [
    tool_schema(
        "query_seats", "查询食堂或图书馆的空位。食堂 1-3 楼，图书馆 1-4 楼；不传 floor 返回所有楼层汇总。",
        {"venue": {"type": "string", "enum": ["食堂", "图书馆"]},
         "floor": {"type": "integer", "description": "楼层，可省略"}}, ["venue"]),
    tool_schema(
        "query_menu", "查询食堂菜单，可按餐次和日期（今天/明天）筛选。",
        {"meal_period": {"type": "string", "enum": ["早餐", "午餐", "晚餐", "全部"]},
         "day": {"type": "string", "enum": ["今天", "明天"], "description": "日期，默认今天"}},
        ["meal_period"]),
]
def query_seats(venue, floor=None):
    if venue not in SEATS:
        raise ValueError("地点只能是食堂或图书馆")
    floors = SEATS[venue]
    if floor is None:
        rows = [{"floor": f, "floor_label": FLOORS[f], "total": total, "available": total - used}
                for f, (total, used) in floors.items()]
        total = sum(row["total"] for row in rows)
        return {"venue": venue, "floor": None, "total": total,
                "available": sum(row["available"] for row in rows), "floors": rows}
    if floor not in floors:
        labels = "、".join(FLOORS[x] for x in floors)
        raise ValueError(f"{venue}没有{FLOORS.get(floor, f'{floor}楼')}，可选楼层：{labels}")
    total, used = floors[floor]
    return {"venue": venue, "floor": floor, "floor_label": FLOORS[floor],
            "total": total, "available": total - used}
def query_menu(meal_period, day="今天"):
    if meal_period not in ("早餐", "午餐", "晚餐", "全部"):
        raise ValueError("餐次只能是早餐、午餐、晚餐或全部")
    if day not in ("今天", "明天"):
        raise ValueError("日期只能是今天或明天")
    dishes = [{"day": d, "meal_period": m, "floor": f, "floor_label": FLOORS[f], "name": name, "price": price}
              for d, m, f, name, price in MENU if d == day and meal_period in ("全部", m)]
    return {"day": day, "meal_period": meal_period, "dishes": dishes}
def run_tool(name, args):
    """统一执行入口：失败也返回结构化结果，不抛出到界面层。"""
    try:
        if not isinstance(args, dict):
            raise ValueError("工具参数必须是 JSON 对象")
        if name == "query_seats":
            data = query_seats(args.get("venue"), args.get("floor"))
        elif name == "query_menu":
            data = query_menu(args.get("meal_period", "全部"), args.get("day") or "今天")
        else:
            raise ValueError(f"未知工具：{name}")
        return {"ok": True, "data": data}
    except (ValueError, TypeError) as exc:
        return {"ok": False, "error": str(exc)}
# ======================== 3. 本地回答 ========================
GUIDE = ("我可以帮你查食堂或图书馆的空位，也可以查食堂菜单。"
         "例如：“图书馆三楼还有空位吗？”“今天食堂有什么？”")
def local_answer(name, result):
    if not result["ok"]:
        return f"查询失败：{result['error']}。请换一个条件再问。"
    d = result["data"]
    if name == "query_seats":
        if d["floor"] is None:
            rows = "；".join(f"{x['floor_label']}剩 {x['available']} 个" for x in d["floors"])
            return f"{d['venue']}共 {d['total']} 个座位，剩余 {d['available']} 个。各楼层：{rows}。"
        return f"{d['venue']}{d['floor_label']}共 {d['total']} 个座位，剩余 {d['available']} 个。"
    day, meal, dishes = d.get("day", "今天"), d["meal_period"], d["dishes"]
    day_label = "" if day == "今天" else day
    if meal == "全部":
        return f"食堂{day_label or '今日'}菜单：\n" + "\n".join(
            f"{m}：" + "、".join(f"{x['name']}{x['price']:g}元" for x in dishes if x["meal_period"] == m)
            for m in ("早餐", "午餐", "晚餐"))
    return f"食堂{day_label}{meal}：" + "、".join(
        f"{x['name']}{x['price']:g}元（{x['floor_label']}）" for x in dishes)
def detect_venues(text):
    aliases = {"食堂": ("食堂", "饭堂", "餐厅"), "图书馆": ("图书馆", "阅览室", "自习室")}
    return [v for v, words in aliases.items() if any(w in text for w in words)]
def parse_floor(text):
    match = re.search(r"([一二两三四五\d]+)楼", text)
    if not match:
        return None
    table = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5}
    token = match.group(1)
    return int(token) if token.isdigit() else table.get(token)
def detect_meal(text):
    if any(w in text for w in ("早餐", "早饭")):
        return "早餐"
    if any(w in text for w in ("午餐", "午饭")):
        return "午餐"
    if any(w in text for w in ("晚餐", "晚饭")):
        return "晚餐"
    hour = datetime.now().hour
    return "早餐" if hour < 10 else "午餐" if hour < 15 else "晚餐" if hour < 21 else "全部"
def detect_day(text):
    if any(w in text for w in ("明天", "明日")):
        return "明天"
    if any(w in text for w in ("今天", "今日")):
        return "今天"
    return None
LOCAL_STATE = {"last": [], "pending": None}
def _run_calls(calls):
    events, answers = [], []
    for name, args in calls:
        events.append({"type": "tool_call", "name": name, "arguments": args})
        result = run_tool(name, args)
        events.append({"type": "tool_result", "name": name, "ok": result["ok"], "result": result})
        answers.append(local_answer(name, result))
    return "\n\n".join(answers), events
def _followup_calls(venues, floor, day):
    calls = []
    for name, args in LOCAL_STATE["last"]:
        if name == "query_seats":
            previous_venue = args.get("venue")
            targets = venues or [previous_venue]
            for target in targets:
                new_args = dict(args)
                target_venue = target
                if not venues and floor is not None and floor not in SEATS[target_venue]:
                    candidates = [v for v in SEATS if floor in SEATS[v]]
                    if len(candidates) == 1:
                        target_venue = candidates[0]
                new_args["venue"] = target_venue
                if floor is not None:
                    new_args["floor"] = floor
                elif target_venue != previous_venue:
                    new_args.pop("floor", None)
                calls.append(("query_seats", new_args))
        elif name == "query_menu":
            if venues and "食堂" not in venues:
                continue
            new_args = dict(args)
            if day is not None:
                new_args["day"] = day
            calls.append(("query_menu", new_args))
    return calls
def local_chat(text):
    text = text.strip()
    if not text:
        return "请输入问题。", []
    venues, floor, day = detect_venues(text), parse_floor(text), detect_day(text)
    seat_q = any(w in text for w in ("空位", "座位", "位置", "有空", "人多", "人满"))
    menu_q = any(w in text for w in ("菜单", "有什么", "吃什么", "早餐", "早饭", "午餐", "午饭", "晚餐", "晚饭", "菜"))
    last = LOCAL_STATE["last"]
    # 上一轮在问“食堂还是图书馆”，这一轮补地点
    if LOCAL_STATE["pending"] is not None and venues and not menu_q:
        pending_floor = LOCAL_STATE["pending"].get("floor")
        LOCAL_STATE["pending"] = None
        target_floor = floor if floor is not None else pending_floor
        targets = venues
        if target_floor is not None:
            targets = [v for v in targets if target_floor in SEATS[v]] or targets
        calls = [("query_seats", {"venue": v, **({"floor": target_floor} if target_floor is not None else {})})
                 for v in targets]
        LOCAL_STATE["last"] = calls
        return _run_calls(calls)
    LOCAL_STATE["pending"] = None
    # 没有明确意图但有地点/楼层/日期：延续上一轮，如“那二楼呢”“那食堂呢”“那明天呢”
    if not seat_q and not menu_q:
        if last and (venues or floor is not None or day is not None):
            calls = _followup_calls(venues, floor, day)
            if calls:
                LOCAL_STATE["last"] = calls
                return _run_calls(calls)
            if venues == ["图书馆"] and any(name == "query_menu" for name, _ in last):
                return "图书馆没有菜单，可以问我“图书馆还有空位吗？”。", []
        return GUIDE, []
    calls = []
    if seat_q:
        if venues:
            targets = venues
        elif floor is not None:
            candidates = [v for v in SEATS if floor in SEATS[v]]
            if len(candidates) == 1:
                targets = candidates
            else:
                last_seat = next((a for n, a in reversed(last) if n == "query_seats"), None)
                if last_seat and last_seat.get("venue") in candidates:
                    targets = [last_seat["venue"]]
                else:
                    LOCAL_STATE["pending"] = {"floor": floor}
                    return f"请问你想查食堂还是图书馆{floor}楼的座位？", []
        else:
            last_seat = next((a for n, a in reversed(last) if n == "query_seats"), None)
            if not last_seat:
                LOCAL_STATE["pending"] = {"floor": None}
                return "请问你想查食堂还是图书馆的座位？", []
            calls.append(("query_seats", dict(last_seat)))
            targets = []
        calls += [("query_seats", {"venue": v, **({"floor": floor} if floor is not None else {})})
                  for v in targets]
    if menu_q:
        if venues and "食堂" not in venues:
            if not calls:
                return "图书馆没有菜单，可以问我“图书馆还有空位吗？”。", []
        else:
            if day is None:
                previous_menu = last[-1][1] if last and last[-1][0] == "query_menu" else {}
                day = previous_menu.get("day", "今天")
            calls.append(("query_menu", {"meal_period": detect_meal(text), "day": day}))
    if not calls:
        return GUIDE, []
    LOCAL_STATE["last"] = calls
    return _run_calls(calls)
# ======================== 4. 可选的大模型 Function Calling ========================
SYSTEM_PROMPT = f"""你是校园食堂/图书馆查询助手。食堂 1-3 楼（座位和菜单）；图书馆 1-4 楼（只有座位，没有菜单）。
规则：
1. 座位、空位、人多不多用 query_seats；菜单、菜品用 query_menu，并用 day 参数区分“今天/明天”。
2. 查座位时，只说四楼可判断为图书馆；只说一楼/二楼/三楼且没有上下文时先追问地点。查菜单时默认是食堂，食堂菜单覆盖 1-3 楼，图书馆没有菜单。
3. 结合历史处理“那二楼呢”“那食堂呢”“那明天呢”等追问，沿用上一轮的工具和未修改的参数。
4. 只能依据工具返回的数据回答，不得编造。
5. 工具失败时说明原因并引导用户重试或换一个问题，不得假装成功。
6. 当前使用教学模拟数据。当前时间：{datetime.now():%Y-%m-%d %H:%M}。"""
LLM_CALLER = None
LLM_MESSAGES = []
STARTUP_NOTICE = ""
def make_llm_caller():
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("缺少 openai，请先在 Spyder 控制台运行：pip install openai") from exc
    key = API_KEY or os.getenv("AGENT_LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("没有配置 API Key")
    client = OpenAI(api_key=key, base_url=BASE_URL, default_headers={"x-opencode-session": str(uuid.uuid4())})
    def call_model(messages):
        response = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS, tool_choice="auto")
        msg = response.choices[0].message
        result = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            result["tool_calls"] = [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in msg.tool_calls]
        return result
    return call_model
def init_agent():
    global LLM_CALLER, LLM_MESSAGES, STARTUP_NOTICE
    if not USE_LLM:
        return
    try:
        LLM_CALLER = make_llm_caller()
        LLM_MESSAGES = [{"role": "system", "content": SYSTEM_PROMPT}]
    except Exception as exc:
        LLM_CALLER = None
        STARTUP_NOTICE = f"AI 模式不可用，已切换到本地模式：{exc}\n\n"
def reset_agent():
    global LLM_MESSAGES, LOCAL_STATE
    LOCAL_STATE = {"last": [], "pending": None}
    if LLM_CALLER is not None:
        LLM_MESSAGES = [{"role": "system", "content": SYSTEM_PROMPT}]
def llm_chat(text):
    LLM_MESSAGES.append({"role": "user", "content": text})
    events = []
    try:
        for _ in range(6):
            message = LLM_CALLER(LLM_MESSAGES)
            LLM_MESSAGES.append(message)
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                return (message.get("content") or "抱歉，模型没有返回内容。").strip(), events
            for call in tool_calls:
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"].get("arguments") or "{}")
                    if not isinstance(args, dict):
                        raise ValueError("参数不是 JSON 对象")
                    result = run_tool(name, args)
                except Exception as exc:
                    args = {"_raw": call["function"].get("arguments")}
                    result = {"ok": False, "error": f"工具参数不合法：{exc}"}
                events.append({"type": "tool_call", "name": name, "arguments": args})
                events.append({
                    "type": "tool_result", 
                    "name": name, 
                    "ok": result["ok"], 
                    "result": result})
                LLM_MESSAGES.append({"role": "tool", 
                                     "tool_call_id": call["id"],
                                     "content": json.dumps(result, ensure_ascii=False)})
        return "工具调用轮数过多，请把问题拆开再问。", events
    except Exception as exc:
        events.append({"type": "error", "message": str(exc)})
        answer = f"调用大模型失败：{exc}"
        LLM_MESSAGES.append({"role": "assistant", "content": answer})
        return answer, events
def chat(text):
    """统一聊天入口：有可用大模型时用 Function Calling，否则用本地规则。"""
    answer, events = llm_chat(text) if LLM_CALLER is not None else local_chat(text)
    try:
        TRACE_PATH.parent.mkdir(parents=True, exist_ok=True)
        record = {"time": datetime.now().isoformat(timespec="seconds"),
                  "user": text, "events": events, "answer": answer}
        with TRACE_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return answer, events
def events_to_text(events):
    lines = []
    for event in events:
        if event["type"] == "tool_call":
            lines.append(f"→ 调用 {event['name']}({json.dumps(event['arguments'], ensure_ascii=False)})")
        elif event["type"] == "tool_result":
            result = event["result"]
            if result.get("ok"):
                lines.append("← 成功：" + json.dumps(result.get("data"), ensure_ascii=False))
            else:
                lines.append("← 失败：" + str(result.get("error")))
        elif event["type"] == "error":
            lines.append("! " + str(event.get("message")))
    return "\n".join(lines)
# ======================== 5. Tkinter 界面 ========================
QUICK_QUESTIONS = ["图书馆三楼还有空位吗？", "今天食堂有什么？", "图书馆四楼还有空位吗？"]
class ChatGUI:
    def __init__(self, root):
        self.root = root
        self.busy = False
        root.title("校园查询助手")
        root.geometry("780x680")
        root.minsize(640, 520)
        root.configure(bg="#edf6f2")
        self._build_ui()
        self.show_welcome()
        self.entry.focus_set()
    def _build_ui(self):
        header = tk.Frame(self.root, bg="#0e7c66")
        header.pack(fill="x")
        title_box = tk.Frame(header, bg="#0e7c66")
        title_box.pack(side="left", padx=20, pady=12)
        tk.Label(title_box, text="校园查询助手", bg="#0e7c66", fg="#ffffff",
                 font=("Microsoft YaHei UI", 16, "bold")).pack(anchor="w")
        tk.Label(title_box, text="食堂空位 · 图书馆座位 · 今日菜单", bg="#0e7c66", fg="#d8f3ea",
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        right = tk.Frame(header, bg="#0e7c66")
        right.pack(side="right", padx=16)
        mode = "AI 模式" if LLM_CALLER is not None else "本地模式"
        self.mode_btn = tk.Button(right, text=mode, command=self.toggle_mode,
                                  bg="#0b6654", fg="#d8f3ea",
                                  activebackground="#0e7c66", activeforeground="#ffffff",
                                  relief="flat", bd=0, highlightthickness=0,
                                  padx=9, pady=4, font=("Microsoft YaHei UI", 9),
                                  cursor="hand2")
        self.mode_btn.pack(side="left", padx=(0, 8))
        tk.Button(right, text="清空", command=self.clear, bg="#ffffff", fg="#0b6654",
                  activebackground="#e8f6f1", activeforeground="#0b6654", relief="flat",
                  padx=10, pady=4, font=("Microsoft YaHei UI", 9), cursor="hand2").pack(side="left")
        body = tk.Frame(self.root, bg="#ffffff", highlightbackground="#d7e9e2", highlightthickness=1)
        self.chat = tk.Text(body, wrap="word", state="disabled", relief="flat", bd=0, padx=16, pady=14,
                            bg="#ffffff", fg="#1f2937", font=("Microsoft YaHei UI", 11),
                            cursor="arrow", spacing1=2, spacing3=4)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.chat.yview)
        self.chat.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.chat.pack(side="left", fill="both", expand=True)
        self.chat.tag_configure("user", foreground="#0b6654", font=("Microsoft YaHei UI", 11, "bold"),
                                justify="right", spacing1=10, spacing3=2, rmargin=8)
        self.chat.tag_configure("assistant", foreground="#1f2937", spacing1=6, spacing3=6)
        self.chat.tag_configure("tool", foreground="#64748b", font=("Consolas", 9),
                                spacing1=1, spacing3=1, lmargin1=6)
        self.chat.tag_configure("error", foreground="#b42318", font=("Consolas", 9),
                                spacing1=1, spacing3=1, lmargin1=6)
        self.chat.tag_configure("hint", foreground="#6b7f79", font=("Microsoft YaHei UI", 10),
                                spacing1=4, spacing3=4)
        quick = tk.Frame(self.root, bg="#edf6f2")
        for question in QUICK_QUESTIONS:
            tk.Button(quick, text=question, command=lambda q=question: self.send(q),
                      bg="#e4f2ed", fg="#295e53", activebackground="#d5ebe4", activeforeground="#0b6654",
                      relief="flat", padx=9, pady=4, font=("Microsoft YaHei UI", 9),
                      cursor="hand2").pack(side="left", padx=(0, 7))
        controls = tk.Frame(self.root, bg="#edf6f2")
        self.entry = tk.Entry(controls, font=("Microsoft YaHei UI", 11), relief="flat", bd=0,
                              highlightthickness=1, highlightbackground="#cfe5dd", highlightcolor="#0e7c66",
                              bg="#ffffff", fg="#1f2937")
        self.entry.pack(side="left", fill="x", expand=True, ipady=10)
        self.send_btn = tk.Button(controls, text="发送", command=self.send, bg="#0e7c66", fg="#ffffff",
                                  activebackground="#0b6654", activeforeground="#ffffff", relief="flat",
                                  padx=20, pady=9, font=("Microsoft YaHei UI", 10, "bold"),
                                  cursor="hand2")
        self.send_btn.pack(side="left", padx=(8, 0))
        self.entry.bind("<Return>", lambda event: (self.send(), "break")[1])
        footer = tk.Frame(self.root, bg="#edf6f2")
        tk.Label(footer, text="按 Enter 发送 · 数据为教学模拟数据", bg="#edf6f2", fg="#8ca19b",
                 font=("Microsoft YaHei UI", 8)).pack(side="left")
        self.show_process = tk.BooleanVar(value=False)
        tk.Checkbutton(footer, text="显示工具调用过程", variable=self.show_process, bg="#edf6f2",
                       activebackground="#edf6f2", fg="#5e746e", font=("Microsoft YaHei UI", 9),
                       selectcolor="#e4f2ed", highlightthickness=0, bd=0).pack(side="right")
        footer.pack(side="bottom", fill="x", padx=20, pady=(6, 10))
        controls.pack(side="bottom", fill="x", padx=20)
        quick.pack(side="bottom", fill="x", padx=20, pady=(0, 6))
        body.pack(side="top", fill="both", expand=True, padx=18, pady=(14, 8))
    def toggle_mode(self):
        global USE_LLM, LLM_CALLER, LLM_MESSAGES, STARTUP_NOTICE
        if self.busy:
            return
        use_ai = LLM_CALLER is None
        USE_LLM = use_ai
        LLM_CALLER = None
        LLM_MESSAGES = []
        STARTUP_NOTICE = ""
        if use_ai:
            init_agent()
        reset_agent()
        self.mode_btn.configure(text="AI 模式" if LLM_CALLER is not None else "本地模式")
        if use_ai and LLM_CALLER is None:
            self.append("\n" + (STARTUP_NOTICE or "AI 模式不可用。") + "\n", "error")
        else:
            self.append("\n已切换到 AI 模式。\n" if use_ai else "\n已切换到本地模式。\n", "hint")
        self.entry.focus_set()
    def append(self, text, tag=None):
        self.chat.configure(state="normal")
        self.chat.insert("end", text, tag)
        self.chat.configure(state="disabled")
        self.chat.see("end")
    def show_welcome(self):
        self.append(STARTUP_NOTICE +
                     "你好！我是校园查询助手。\n"
                     "可以问我：图书馆三楼还有空位吗？ 或者 今天食堂有什么？\n"
                     "支持多轮追问：那二楼呢？ / 那食堂呢？ / 那明天呢？\n"
                     "勾选下方“显示工具调用过程”可以查看完整工具调用链。\n"
                     "点击顶部“AI 模式 / 本地模式”可切换模式。\n\n", "hint")
    def clear(self):
        if self.busy:
            return
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        reset_agent()
        self.show_welcome()
        self.entry.focus_set()
    def send(self, preset=None):
        if self.busy:
            return
        text = (preset if preset is not None else self.entry.get()).strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self.append("\n你\n" + text + "\n", "user")
        self.busy = True
        self.send_btn.configure(state="disabled")
        self.root.configure(cursor="watch")
        self.root.update_idletasks()
        try:
            answer, events = chat(text)
            if self.show_process.get() and events:
                self.append("\n" + events_to_text(events) + "\n", "tool")
            self.append("\n助手\n" + answer + "\n\n", "assistant")
        except Exception as exc:
            self.append("\n助手\n处理失败：" + str(exc) + "\n\n", "error")
        finally:
            self.busy = False
            self.send_btn.configure(state="normal")
            self.root.configure(cursor="")
            self.entry.focus_set()
def main():
    init_agent()
    root = tk.Tk()
    ChatGUI(root)
    root.lift()
    root.attributes("-topmost", True)
    root.after(300, lambda: root.attributes("-topmost", False))
    root.mainloop()
if __name__ == "__main__":
    main()