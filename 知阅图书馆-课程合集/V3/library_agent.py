"""
图书馆座位查询助手 (Library Agent) —— 优化扩展版 v2.0
基于 DeepSeek API Function Calling 的自然语言查询 Agent。

相比 v1.0 的优化与扩展：
  1. 新增第 3 个工具 recommend_seat —— 智能座位推荐（按空位率排序，给出最佳区域）；
  2. 新增第 4 个工具 get_library_rules —— 图书馆开放时间与借阅规则查询；
  3. 新增多轮对话"上下文延续"：追问"那二楼呢？"能继承上一轮的查询意图和参数；
  4. 新增对话轨迹自动记录（--log），把完整"提问→调用→返回→回答"写入 JSON 文件，
     方便直接导出到报告；
  5. 新增异常兜底：连续调用失败时的降级提示、未知工具的友好处理；
  6. 保留离线演示模式（--local）与真实 API 模式，保留环境自检（--check）。

用法：
  python library_agent.py                  # 真实 DeepSeek API 模式
  python library_agent.py --local          # 离线规则演示模式（无需 Key）
  python library_agent.py --check          # 环境自检
  python library_agent.py --local --log    # 离线模式 + 记录对话轨迹到 dialogue_log.json
"""

import json
import re
import os
import sys
from datetime import datetime

try:
    import requests
except ImportError:
    requests = None

# ========== 配置 ==========
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"
MODEL = "deepseek-chat"

LOG_MODE = "--log" in sys.argv
VERBOSE = "--verbose" in sys.argv
LOG_FILE = os.path.join(SCRIPT_DIR, "dialogue_log.json")


def load_api_key():
    key = os.environ.get("DEEPSEEK_API_KEY")
    if key:
        return key.strip()
    env_path = os.path.join(SCRIPT_DIR, ".env")
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.lower().startswith("set "):
                    line = line[4:].strip()
                if "=" in line:
                    k, v = line.split("=", 1)
                    if k.strip().upper() == "DEEPSEEK_API_KEY":
                        return v.strip().strip("\"'")
    return None


API_KEY = load_api_key()
LOCAL_MODE = "--local" in sys.argv or os.environ.get("DEMO_MODE", "").lower() in ("1", "true", "yes")

# ========== 加载数据 ==========
with open(os.path.join(SCRIPT_DIR, "library_data.json"), "r", encoding="utf-8") as f:
    library_data = json.load(f)

seats_data = library_data["seats"]
books_data = library_data["books"]

# ========== 中文同义词标准化映射 ==========
FLOOR_ALIASES = {
    "一楼": "一楼", "1楼": "一楼", "一层": "一楼", "1层": "一楼",
    "二楼": "二楼", "2楼": "二楼", "二层": "二楼", "2层": "二楼",
    "两楼": "二楼", "两层": "二楼",
    "三楼": "三楼", "3楼": "三楼", "三层": "三楼", "3层": "三楼",
}
AREA_ALIASES = {
    "A": "A区", "A区": "A区", "a": "A区", "a区": "A区",
    "B": "B区", "B区": "B区", "b": "B区", "b区": "B区",
    "C": "C区", "C区": "C区", "c": "C区", "c区": "C区",
    "D": "D区", "D区": "D区", "d": "D区", "d区": "D区",
}
TAG_ALIASES = {
    "历史": "历史", "科学": "科学", "数学": "数学", "文学": "文学",
    "哲学": "哲学", "艺术": "艺术", "计算机": "计算机", "电脑": "计算机",
    "经济": "经济学", "经济学": "经济学", "心理": "心理学", "心理学": "心理学",
    "政治": "政治学", "政治学": "政治学", "社会": "社会学", "社会学": "社会学",
    "教育": "教育", "医学": "医学", "工程": "工程",
}

# 图书馆静态规则数据（模拟接口数据源）
LIBRARY_RULES = {
    "opening_hours": {
        "周一至周五": "08:00 - 22:00",
        "周六、周日": "09:00 - 21:00",
        "节假日": "另行通知",
    },
    "borrow_rules": {
        "本科生": "最多借 10 本，借期 30 天",
        "研究生": "最多借 15 本，借期 60 天",
        "续借": "可续借 1 次，续期 15 天",
    },
    "seat_rules": "座位仅限本人使用，请勿占座；离座超过 30 分钟视为自动放弃。",
}


# ========== 工具函数 ==========
def query_seats(floor=None, area=None):
    """查询座位。floor+area→具体区域；仅floor→楼层汇总；仅area→所有楼层该区域；都无→全局。"""
    results = seats_data
    if floor:
        floor = FLOOR_ALIASES.get(floor, floor)
        results = [s for s in results if s["floor"] == floor]
    if area:
        area = AREA_ALIASES.get(area, area)
        results = [s for s in results if s["area"] == area]
    if not results:
        return {"success": False, "message": "未找到匹配的座位信息。请查询一楼、二楼或三楼的 A区、B区、C区、D区。", "data": []}
    return {
        "success": True,
        "data": results,
        "summary": {
            "total_seats": sum(r["total_seats"] for r in results),
            "total_available": sum(r["available_seats"] for r in results),
        },
        "queried_floor": floor,
        "queried_area": area,
    }


def query_books(title=None, author=None, tag=None, recommend=False):
    """查询图书：书名/作者模糊匹配，tag 分类筛选，recommend 推荐可借阅图书。"""
    results = books_data
    if title:
        results = [b for b in results if title.lower() in b["title"].lower()]
    if author:
        results = [b for b in results if author.lower() in b["author"].lower()]
    if tag:
        tag = TAG_ALIASES.get(tag, tag)
        results = [b for b in results if tag in b["tags"]]
    if recommend:
        results = [b for b in results if b['available_copies'] > 0]
    if not results:
        return {"success": False, "message": "未找到匹配的图书。", "data": []}
    if recommend:
        results = sorted(results, key=lambda b: b["available_copies"], reverse=True)[:5]
    simplified = [{
        "title": b["title"], "author": b["author"], "tags": b["tags"],
        "total_copies": b["total_copies"], "borrowed": b["borrowed"],
        "available_copies": b["available_copies"],
    } for b in results]
    return {"success": True, "data": simplified}


def recommend_seat(floor=None, top_n=3):
    """【新增】智能座位推荐：计算各区域空位率，按空位率从高到低推荐最宽松的区域。"""
    results = seats_data
    if floor:
        floor = FLOOR_ALIASES.get(floor, floor)
        results = [s for s in results if s["floor"] == floor]
    if not results:
        return {"success": False, "message": "未找到可推荐的座位区域。", "data": []}
    ranked = []
    for s in results:
        rate = s["available_seats"] / s["total_seats"] if s["total_seats"] else 0
        ranked.append({
            "floor": s["floor"], "area": s["area"],
            "available_seats": s["available_seats"],
            "total_seats": s["total_seats"],
            "available_rate": round(rate * 100, 1),
        })
    ranked.sort(key=lambda x: x["available_rate"], reverse=True)
    return {"success": True, "data": ranked[:top_n], "recommendation": ranked[0]}


def get_library_rules(category=None):
    """【新增】查询图书馆开放时间、借阅规则、座位使用规则等静态信息。"""
    if category == "opening" or (category and "开放" in category) or (category and "时间" in category):
        return {"success": True, "category": "开放时间", "data": LIBRARY_RULES["opening_hours"]}
    if category == "borrow" or (category and "借" in category):
        return {"success": True, "category": "借阅规则", "data": LIBRARY_RULES["borrow_rules"]}
    if category == "seat" or (category and "座" in category):
        return {"success": True, "category": "座位规则", "data": LIBRARY_RULES["seat_rules"]}
    return {"success": True, "category": "全部规则", "data": LIBRARY_RULES}


# ========== 工具定义（Function Calling Schema，共 4 个工具） ==========
tools = [
    {
        "type": "function",
        "function": {
            "name": "query_seats",
            "description": "查询图书馆座位信息。可按楼层和/或区域查询。同义词：'两楼'='二楼'、'一层'='一楼'。",
            "parameters": {
                "type": "object",
                "properties": {
                    "floor": {"type": "string", "description": "楼层：一楼/二楼/三楼。未指定则不传。同义词：两楼/两层/二层=二楼，一层/1楼=一楼。"},
                    "area": {"type": "string", "description": "区域：A区/B区/C区/D区。未指定则不传。"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_books",
            "description": "查询馆藏图书。可按书名、作者、分类标签搜索；推荐请求设 recommend=true。",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "书名关键词，模糊匹配。"},
                    "author": {"type": "string", "description": "作者名，模糊匹配。"},
                    "tag": {"type": "string", "description": "分类标签：历史/科学/数学/文学/哲学/艺术/计算机/经济学/心理学/政治学/社会学/教育/医学/工程。"},
                    "recommend": {"type": "boolean", "description": "推荐模式：用户说'推荐''有什么好书'时设为 true。"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recommend_seat",
            "description": "【智能推荐】当用户想知道'哪里最空''推荐哪个区域''去哪自习好'时调用。按空位率从高到低推荐宽松区域。",
            "parameters": {
                "type": "object",
                "properties": {
                    "floor": {"type": "string", "description": "限定楼层（可选）：一楼/二楼/三楼。不限则不传。"},
                    "top_n": {"type": "integer", "description": "推荐前 N 个区域，默认 3。"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_library_rules",
            "description": "查询图书馆开放时间、借阅规则、座位使用规则等静态信息。用户问'几点开门''借阅规则''闭馆时间'时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "description": "类别：opening(开放时间)/borrow(借阅规则)/seat(座位规则)。全部查询可不传。"},
                },
            },
        },
    },
]

SYSTEM_PROMPT = """你是一个图书馆智能助手，帮助用户查询图书馆的座位、图书、开放时间与借阅规则。
你可以调用 4 个工具：
1. query_seats 查询座位；2. query_books 查询图书；
3. recommend_seat 智能座位推荐（哪里最空）；4. get_library_rules 开放时间与馆规。

【座位查询 query_seats】
- 只说楼层（"三楼还有空位吗"）→ query_seats(floor="三楼")
- 楼层+区域（"三楼A区"）→ query_seats(floor="三楼", area="A区")
- 只说区域（"A区有空位吗"）→ query_seats(area="A区")，列出所有楼层该区域，不追问
- 同义词：两楼/两层/二层→二楼，一层/1楼→一楼，三层/3楼→三楼

【图书查询 query_books】
- 搜书/搜作者 → query_books(title=...) 或 query_books(author=...)
- 按分类查（"有哪些历史书"）→ query_books(tag="历史")
- "推荐"→ query_books(tag=..., recommend=true)
- "经济/心理/政治/社会/电脑"→ 映射为 经济学/心理学/政治学/社会学/计算机

【智能推荐 recommend_seat】
- "哪里最空""推荐哪个区域""去哪自习好""有没有宽松的位子" → recommend_seat()
- 若指定楼层则传 floor

【馆规查询 get_library_rules】
- "几点开门/闭馆""开放时间" → get_library_rules(category="opening")
- "借阅规则""能借几本" → get_library_rules(category="borrow")
- "占座规定" → get_library_rules(category="seat")

【多轮对话上下文延续】
- 用户追问"那二楼呢？""A区呢？"时，继承上一轮的查询类型，只替换变化的参数。
  例：上一轮 query_books(tag="历史")，追问"那文学呢？"→ query_books(tag="文学")

【异常处理】
- 与图书馆无关的问题（天气、写诗、算数等）不要调用工具，直接回复：
  "抱歉，我目前只能查询图书馆的座位、图书、开放时间和借阅规则哦～"
- 工具返回为空时，告知未找到并建议换关键词
- 不要编造数据中不存在的信息

【回答格式】
- 图书：《书名》—— 作者：作者名 | 可借阅 N 本；available_copies=0 时告知"目前全部借出"
- 座位：先总览"X楼共有Y个座位，目前空余Z个"，再逐区域列出
- 推荐：按空位率列出 Top N，并明确推荐第一个"""


# ========== 对话轨迹记录 ==========
def append_log(record):
    if not LOG_MODE:
        return
    logs = []
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                logs = json.load(f)
        except Exception:
            logs = []
    record["time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logs.append(record)
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)


# ========== 离线模式：规则版"意图识别 + 工具调用" ==========
def local_parse_intent(text, context=None):
    """用规则模拟大模型 Function Calling，返回 (tool_name, args)。支持上下文继承。"""
    t = text.strip()
    context = context or {}

    out_of_scope = ["天气", "气温", "下雨", "诗歌", "写诗", "一首诗", "诗", "笑话", "讲个",
                    "你是谁", "你好", "几点了", "日期", "新闻", "翻译", "1+1", "游戏", "吃饭"]
    library_scope = ["座位", "空位", "楼", "区", "书", "借", "图书", "作者", "馆藏", "推荐",
                     "开放", "关门", "闭馆", "规则", "占座"]

    title = re.search(r'《([^》]+)》', t)
    if title:
        return 'query_books', {'title': title.group(1).strip()}
    floor_match = re.search(r'[零一二两三四五六七八九十百\d]+[楼层]', t)
    area_match = re.search(r'(?<![a-zA-Z])[a-zA-Z]区', t)
    if floor_match and floor_match[0] not in FLOOR_ALIASES:
        return 'query_seats', {'floor': floor_match[0]}
    if area_match and area_match[0] not in AREA_ALIASES:
        return 'query_seats', {'area': area_match[0]}
    if re.search(r'全馆|所有楼层|整个图书馆', t) and re.search(r'空位|座位|位置', t) and not (floor_match or area_match):
        return 'query_seats', {}

    # 只在省略式追问中继承参数，完整的新问题不沿用旧条件。
    if context and re.fullmatch(r'(?:那|换成)?\s*(?:[一二两三123][楼层]|[A-Da-d]区?|\w{2,3}学|历史|计算机|文学)\s*呢?[？?]?', t):
        prev_tool = context.get("tool")
        # 继承楼层/区域追问
        f2 = next((v for k, v in FLOOR_ALIASES.items() if k in t), None)
        a2 = next((v for k, v in AREA_ALIASES.items() if k in t), None)
        if prev_tool == "query_seats" and (f2 or a2):
            args = dict(context.get("args", {}))
            if f2:
                args["floor"] = f2
            if a2:
                args["area"] = a2
            return "query_seats", args
        # 继承标签追问（"那文学呢"）
        for k, v in TAG_ALIASES.items():
            if k in t and prev_tool == "query_books":
                return "query_books", {"tag": v}

    if any(k in t for k in out_of_scope) and not any(k in t for k in library_scope):
        return None, {}

    # 馆规查询
    if any(k in t for k in ["开放时间", "几点开门", "几点关门", "闭馆", "什么时候开门"]):
        return "get_library_rules", {"category": "opening"}
    if any(k in t for k in ["借阅规则", "能借几本", "借书规则"]):
        return "get_library_rules", {"category": "borrow"}
    if any(k in t for k in ["占座", "座位规则"]):
        return "get_library_rules", {"category": "seat"}

    # 智能推荐
    if any(k in t for k in ["最空", "哪里空", "推荐区域", "推荐座位", "去哪自习", "宽松", "哪里还有位置"]):
        f = next((v for k, v in FLOOR_ALIASES.items() if k in t), None)
        return "recommend_seat", ({"floor": f} if f else {})

    # 推荐类（图书）
    if "推荐" in t or "好书" in t or "有什么书" in t:
        tag = None
        for k, v in TAG_ALIASES.items():
            if k in t:
                tag = v
                break
        if tag:
            return "query_books", {"tag": tag, "recommend": True}
        return "query_books", {"recommend": True}

    authors = {b['author'] for b in books_data} | {'鲁迅', '东野圭吾', '斯蒂芬·霍金'}
    for author in sorted(authors, key=len, reverse=True):
        if author in t:
            return 'query_books', {'author': author}
    for book in sorted(books_data, key=lambda b: len(b['title']), reverse=True):
        if t == book['title'] or (len(book['title']) >= 2 and book['title'].lower() in t.lower()):
            return 'query_books', {'title': book['title']}

    # 分类浏览
    for k, v in TAG_ALIASES.items():
        if k in t and ("书" in t or "类" in t or "图书" in t):
            return "query_books", {"tag": v}

    # 座位查询
    floor = FLOOR_ALIASES.get(floor_match[0]) if floor_match else None
    area = AREA_ALIASES.get(area_match[0]) if area_match else None
    if not area and re.fullmatch(r'(?:[一二两三123][楼层])?\s*[A-Da-d]', t):
        area = AREA_ALIASES[t[-1]]
    if floor or area:
        args = {}
        if floor:
            args["floor"] = floor
        if area:
            args["area"] = area
        return "query_seats", args

    if any(word in t for word in ('空位', '座位', '自习位置')):
        return 'query_seats', {}
    keyword = re.sub(r'^(?:帮我)?(?:查找|查一下|找一下|查|找|有没有|有)|[吗呢？?]+$', '', t).strip()
    if keyword and any(keyword.lower() in b['title'].lower() for b in books_data):
        return 'query_books', {'title': keyword}
    return None, {}


def local_format_reply(tool_name, result, args):
    """把工具返回的 JSON 组织成自然语言回答。"""
    if not result.get("success"):
        return "抱歉，" + result.get("message", "没有找到相关信息。") + "你可以换个关键词试试～"

    if tool_name == "query_seats":
        data = result["data"]
        s = result["summary"]
        if args.get("floor") and args.get("area"):
            r = data[0]
            return (f"📍 {r['floor']}{r['area']}共有 {r['total_seats']} 个座位，"
                    f"目前空余 {r['available_seats']} 个，已占用 {r['total_seats'] - r['available_seats']} 个。")
        if args.get("floor"):
            lines = [f"📍 {args['floor']}共有 {s['total_seats']} 个座位，目前空余 {s['total_available']} 个："]
            for r in data:
                lines.append(f"  • {r['area']}：空余 {r['available_seats']}/{r['total_seats']} 个"
                             + ("（已满）" if r["available_seats"] == 0 else ""))
            return "\n".join(lines)
        if args.get("area"):
            lines = [f"📍 各楼层{args['area']}座位情况："]
            for r in data:
                lines.append(f"  • {r['floor']}{r['area']}：空余 {r['available_seats']}/{r['total_seats']} 个"
                             + ("（已满）" if r["available_seats"] == 0 else ""))
            return "\n".join(lines)
        lines = [f"📍 图书馆总体：共 {s['total_seats']} 个座位，空余 {s['total_available']} 个。"]
        for r in data:
            lines.append(f"  • {r['floor']}{r['area']}：{r['available_seats']}/{r['total_seats']}")
        return "\n".join(lines)

    if tool_name == "query_books":
        data = result["data"]
        if args.get("recommend"):
            lines = ["⭐ 为你推荐以下可借阅图书（按可借数量排序）："]
        else:
            lines = [f"📚 找到 {len(data)} 本相关图书："]
        for b in data:
            avail = b["available_copies"]
            status = "目前全部借出" if avail == 0 else f"可借阅 {avail} 本"
            lines.append(f"  • 《{b['title']}》—— 作者：{b['author']} | {status}")
        return "\n".join(lines)

    if tool_name == "recommend_seat":
        data = result["data"]
        best = result["recommendation"]
        lines = [f"💡 根据空位率，为你推荐以下区域（最宽松：{best['floor']}{best['area']}，空位率 {best['available_rate']}%）："]
        for r in data:
            lines.append(f"  • {r['floor']}{r['area']}：空余 {r['available_seats']}/{r['total_seats']} 个（空位率 {r['available_rate']}%）")
        return "\n".join(lines)

    if tool_name == "get_library_rules":
        lines = [f"📋 {result['category']}："]
        data = result["data"]
        if isinstance(data, dict):
            for k, v in data.items():
                lines.append(f"  • {k}：{v}")
        else:
            lines.append(f"  • {data}")
        return "\n".join(lines)

    return "好的，已为您处理完毕。"


# ========== 真实 API 模式 Agent ==========
class LibraryAgent:
    def __init__(self):
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    def call_deepseek(self, tools_to_use=None):
        headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
        payload = {"model": MODEL, "messages": self.messages, "stream": False}
        if tools_to_use:
            payload["tools"] = tools_to_use
            payload["tool_choice"] = "auto"
        try:
            resp = requests.post(DEEPSEEK_API_URL, headers=headers, json=payload, timeout=60)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            print("\n" + "=" * 45)
            print(f"❌ API 调用失败：{e}")
            if requests is not None and hasattr(e, "response") and e.response is not None:
                print(f"   状态码：{e.response.status_code}")
                print(f"   返回内容：{e.response.text[:500]}")
            print("=" * 45)
            return None

    def _log_tool_call(self, func_name, args, result, trace):
        print("\n" + "=" * 45)
        print(f"  🔧 调用工具：{func_name}")
        print(f"  📥 参数：{json.dumps(args, ensure_ascii=False)}")
        print(f"  📤 返回：{json.dumps(result, ensure_ascii=False)[:600]}")
        print("=" * 45)
        trace.append({"step": "tool_call", "tool": func_name, "arguments": args, "result": result})

    def execute_tool(self, tool_call, trace=None):
        trace = trace if trace is not None else []
        func_name = tool_call["function"]["name"]
        try:
            args = json.loads(tool_call["function"]["arguments"])
        except json.JSONDecodeError:
            args = {}
        if func_name == "query_seats":
            result = query_seats(**args)
        elif func_name == "query_books":
            result = query_books(**args)
        elif func_name == "recommend_seat":
            result = recommend_seat(**args)
        elif func_name == "get_library_rules":
            result = get_library_rules(**args)
        else:
            result = {"success": False, "message": f"未知工具：{func_name}"}
        self._log_tool_call(func_name, args, result, trace)
        return result

    def get_reply(self, trace=None):
        trace = trace if trace is not None else []
        response = self.call_deepseek(tools_to_use=tools)
        if not response:
            return "抱歉，服务暂时不可用，请稍后再试。"
        final_content = None
        for _ in range(6):
            choice = response["choices"][0]
            message = choice["message"]
            tool_calls = message.get("tool_calls")
            if not tool_calls:
                final_content = message.get("content")
                break
            self.messages.append({"role": "assistant", "content": None, "tool_calls": tool_calls})
            for tc in tool_calls:
                result = self.execute_tool(tc, trace)
                self.messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": json.dumps(result, ensure_ascii=False),
                })
            response = self.call_deepseek(tools_to_use=tools)
            if not response:
                return "抱歉，服务暂时不可用，请稍后再试。"
        return final_content or "好的，已为您处理完毕。"

    def chat(self, user_input, trace=None):
        self.messages.append({"role": "user", "content": user_input})
        return self.get_reply(trace)


# ========== CLI 主程序 ==========
def print_banner():
    mode = "离线演示模式（无需 API Key）" if LOCAL_MODE else ("真实 API 模式" if API_KEY else "未配置 API Key")
    print("""
╔══════════════════════════════════════════╗
║       📚 图书馆智能查询助手  v2.0        ║
║           Library Agent                  ║
║  当前模式：""" + mode + """
╚══════════════════════════════════════════╝""")
    print("你可以问：")
    print("  • 座位查询 — \"三楼还有空位吗\"")
    print("  • 智能推荐 — \"哪个区域最空？\"")
    print("  • 图书搜索 — \"有《百年孤独》吗\"")
    print("  • 馆规查询 — \"几点开门？\"")
    print("  • 多轮追问 — \"三楼A区呢？\" → \"那二楼呢？\"")
    print("  • 输入 'exit' 退出 / 'clear' 清除历史")
    if LOG_MODE:
        print(f"  • 对话轨迹记录：开启（保存至 {os.path.basename(LOG_FILE)}）")
    print("-" * 45)


def print_reply(reply):
    print("\n" + "=" * 45)
    print(f"  🤖 助手：{reply}\n")
    print("=" * 45 + "\n")


def check_setup():
    print("=" * 45)
    print("  环境自检")
    print("=" * 45)
    print(f"  Python 版本：{sys.version.split()[0]}")
    print(f"  数据文件：{'OK' if os.path.exists(os.path.join(SCRIPT_DIR, 'library_data.json')) else '缺失'}")
    print(f"  requests：{'OK' if requests else '未安装'}")
    print(f"  API Key：{'已配置' if API_KEY else '未配置（可用 --local 离线模式）'}")
    print(f"  工具数量：{len(tools)} 个")
    if requests:
        try:
            r = requests.get("https://api.deepseek.com", timeout=8)
            print(f"  DeepSeek 网络：连通（HTTP {r.status_code}）")
        except Exception as e:
            print(f"  DeepSeek 网络：不通（{e}）")
    print("=" * 45)


TOOL_DISPATCH = {
    "query_seats": query_seats,
    "query_books": query_books,
    "recommend_seat": recommend_seat,
    "get_library_rules": get_library_rules,
}


def main():
    if "--check" in sys.argv:
        check_setup()
        return

    global LOCAL_MODE
    if not API_KEY and not LOCAL_MODE:
        print("⚠️  未检测到 API Key，自动进入【离线演示模式】。\n")
        LOCAL_MODE = True

    check_setup()
    print_banner()
    agent = LibraryAgent()
    context = {}   # 多轮上下文（离线模式）

    while True:
        try:
            user_input = input("🙋 你：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\n再见！👋")
            break
        if not user_input:
            continue
        if user_input.lower() in ("exit", "quit"):
            print("再见！👋")
            break
        if user_input.lower() == "clear":
            agent = LibraryAgent()
            context = {}
            print("✅ 对话历史与上下文已清除\n")
            continue

        trace = []
        if LOCAL_MODE:
            tool_name, args = local_parse_intent(user_input, context)
            if tool_name:
                result = TOOL_DISPATCH[tool_name](**args)
                context = {"tool": tool_name, "args": args}   # 更新上下文供下一轮继承
                print("\n" + "=" * 45)
                print(f"  🔧 工具调用：{tool_name}")
                print(f"  📥 参数：{json.dumps(args, ensure_ascii=False)}")
                if VERBOSE:
                    print(f"  📤 返回：{json.dumps(result, ensure_ascii=False)}")
                else:
                    print(f"  📤 返回数据条数：{len(result.get('data', []))}")
                print("=" * 45)
                trace.append({"step": "tool_call", "tool": tool_name, "arguments": args, "result": result})
                reply = local_format_reply(tool_name, result, args)
            else:
                reply = ("抱歉，我目前只能查询图书馆的座位、图书、开放时间和借阅规则哦～你可以试试：\n"
                         "📍 '三楼还有空位吗'、💡 '哪个区域最空'\n"
                         "📚 '有《百年孤独》吗'、📋 '几点开门？'")
        else:
            reply = agent.chat(user_input, trace)

        print_reply(reply)
        trace.insert(0, {"step": "user_input", "content": user_input})
        trace.append({"step": "final_answer", "content": reply})
        append_log({"trace": trace})


if __name__ == "__main__":
    main()
