"""OpenAI-compatible tool loop with a local, validated execution boundary."""

import json
import sqlite3
import re
from dataclasses import dataclass, field
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from planner import GROUPS, PERIODS, applicable, default_start, lookup, meal_lookup, plan, scheduled_meal, slot
from campus import ALL_SEATS, DINING, DINING_CODES, NAMES, VENUES, VENUE_HELP
from layout import SEATS, TYPES, seat_id
from library import (
    FEATURES,
    LibraryError,
    confirm,
    criteria_label,
    list_reservations,
    merge_criteria,
    normalize_criteria,
    preferences,
    propose,
    query,
    save_preferences,
)


def object_schema(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def choice(values):
    return {"type": "string", "enum": list(values)}


STRING = {"type": "string"}
BOOLEAN = {"type": "boolean"}
WINDOW = object_schema(
    {
        "end_date": {**STRING, "description": "跨夜结束日 YYYY-MM-DD"},
        "date": {**STRING, "description": "本地日期 YYYY-MM-DD"},
        "start": {**STRING, "description": "HH:MM，图书馆整点或半点，食堂可精确到分钟"},
        "end": {**STRING, "description": "HH:MM，图书馆整点或半点，食堂为含路程的结束时间"},
        "now": {**BOOLEAN, "description": "用户明确查询此刻时用 true"},
    }
)
CRITERIA = {
    "type": "array",
    "items": object_schema(
        {
            "feature": choice(FEATURES),
            "operator": choice(("is", "is_not", "empty", "low", "near", "far")),
            "value": {
                **STRING,
                "description": "floor 取 4 或 5，type 用座型编码，row_side 取 inner（靠内圈）或 outer（靠外圈）。",
            },
            "required": BOOLEAN,
        },
        ("feature", "operator", "required"),
    ),
}


def function(name, description, properties, required):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": object_schema(properties, required),
        },
    }


PLACE = {
    "venue": choice(VENUES),
    "period": choice(PERIODS),
    "meal_minutes": {
        "type": "integer",
        "minimum": 1,
        "maximum": 180,
        "description": "仅食堂，实际用餐分钟数，不含前后各10分钟。",
    },
    "start_is_arrival": {**BOOLEAN, "description": "仅用户明确指定到店或开吃时刻时传 true。"},
    "date": STRING,
    "zone": choice(("in", "out", "A", "B", "C", *DINING_CODES.values())),
    "seat_id": STRING,
    "people": {"type": "integer", "minimum": 1, "maximum": 4},
    "floor": {"type": "integer", "enum": [1, 4, 5]},
    "seat_number": {"type": "integer", "minimum": 1, "maximum": 999},
    "window": WINDOW,
    "criteria": CRITERIA,
}
TOOLS = [
    function(
        "query_seats",
        "单场馆统计、单座状态或推荐。查询指定座号时分传区域和数字，已有 seat_id 可直接复用。",
        {**PLACE, "mode": choice(("availability", "recommend")), "use_defaults": BOOLEAN},
        ("mode",),
    ),
    function(
        "manage_reservations",
        "查看本人预约，或准备预约／取消的确认卡。该工具不会直接提交。",
        {
            "action": choice(("list", "book", "cancel")),
            "seat_id": STRING,
            "reservation_id": STRING,
            "window": WINDOW,
        },
        ("action",),
    ),
    function(
        "remember_preferences",
        "准备保存用户主动表达的长期偏好。criteria 可省略以使用最近一次推荐的偏好。",
        {"criteria": CRITERIA},
        (),
    ),
]
STOP = object_schema(
    {
        **PLACE,
        "venue": choice([*VENUES, *GROUPS]),
        "book": BOOLEAN,
        "index": {"type": "integer", "minimum": 0},
    }
)
TOOLS.append(
    function(
        "plan_itinerary",
        "多站行程或同时比较。新行程按时间传全部站点，修改时只传带 index 的站点。",
        {
            "stops": {"type": "array", "items": STOP, "minItems": 1, "maxItems": 6},
            "compare": BOOLEAN,
            "update": BOOLEAN,
        },
        ("stops",),
    )
)
SCHEMAS = {t["function"]["name"]: t["function"]["parameters"] for t in TOOLS}

SYSTEM = (
    """你是上海大学校园座位助手，服务中文课程演示。只处理六个地点的模拟座位、行程、偏好和图书馆预约。
qwc 钱伟长图书馆（四、五楼 06:00–22:00），study 上海大学图书馆（图书楼、24小时自习室，A/B/C区），
liuyun 留韵食堂（L001–L120）、shuixiu 水秀食堂（S001–S096）、yixin 益新食堂（Y001–Y116）、shanming 山明食堂（M001–M100）。
食堂只能查座，people 1–4 表示同桌人数。查指定座号如山明 M032，传 venue=shanming,seat_number=32。
比较食堂时为每家分别传一个站点并设置 compare=true。让你选食堂时用 dining。只有用户明确让你选馆或比较两馆时用 library。步速由页面的步行速度设置控制。
查座或预约前先判断信息是否完整。没有指明哪座图书馆且没有明确授权选馆，要追问钱伟长馆还是图书楼，不得猜测。
单独去图书馆或预约只给上午等模糊时间时，先追问几点到几点，不得自动推荐。答复补齐后保留已有日期、地点、时段和预约意图。
明确问此刻、指定查单座或用户明确要求按默认时段时可直接查。多站完整行程可按下列默认时段安排。
任何行程、多个地点、未指定具体场馆的比较都必须一次调用 plan_itinerary，按时间拆分 stops，不要分开查。
新行程每站 venue 必填，只有明确要求预约的站 book=true，去学习不代表预约。行程工具自己出确认卡，勿重复调用预约工具。页面可通过「保存行程」保留规划，从「我的行程」查看和复用。不要声称已自动保存行程。
同时比较才传 compare=true，连续行程省略。必要信息齐全后，多站可按默认偏好推荐。部分问题不支持时仍先查询可处理部分，并说明限制。
例如今天上午预约钱伟长四楼，中午留韵吃饭，下午去上海大学图书馆学习，传
{"stops":[{"venue":"qwc","period":"morning","floor":4,"book":true},{"venue":"liuyun","period":"noon"},{"venue":"study","period":"afternoon"}]}。
修改行程传 update=true 和仅含改变字段的站，如中午换水秀 {"update":true,"stops":[{"index":1,"venue":"shuixiu"}]}。index 从0开始。
日期默认今天，明天传 date。上午/中午/下午/晚上须用 period morning/noon/afternoon/evening，勿补写具体时间。
早餐、午餐、晚餐分别传 morning、noon、evening，未指明时间时禁止推算食堂 window，由后端安排衔接。
食堂实际用餐默认40分钟，前后各10分钟。「12点去食堂吃30分钟」用 window.start=12:00、meal_minutes=30，不传end。「12点到店」另传 start_is_arrival=true。明确说总时长时扣除20分钟路程。单纯查询某时刻空位用 availability，时间为到店时刻。多轮修改吃饭时长只更新对应站的 meal_minutes。
明确起止用 window 的 date、start、end，今天或明天，图书馆整点或半点，食堂精确到分钟。各站单独传日期，明天的行程每站都传明天的日期。跨夜明确 end_date，明晚可至24:00。
仅问有没有位默认 now:true。预约没有具体时段或 period 先追问。沿用明确指代的时段。仅用户明确指代地图才用地图上下文。
单点调用 query_seats，四五楼省略 venue 默认 qwc。study 仅区域过滤传 zone，单座如 B052 传 zone=B,seat_number=52。
study 可用 gate2、gate3、entrance、toilet、water 距离，zone 用 is 和 A/B/C。2 号门出门右侧有洗手间和茶水间，3 号门附近也有洗手间。食堂只查到店瞬间。
工具结果是唯一事实来源，引用实际空位、座号、路线和状态，勿臆造。行程结果返回后只用一句「理由」开头的简短中文解释路线或座位取舍，勿重复数字、座号、预约和时间，具体数据由界面显示。
没有合适工具时简述支持范围并举例。
食堂不支持长期偏好。下文内外圈、排位和楼层规则仅对钱伟长馆适用。
查空座用 availability，用户指定的统计范围（如「四楼外圈两排」）须作为硬条件；「帮我找／推荐／挑一个」用 recommend。首次推荐无偏好时只问一个关键问题，
例如「你最在意楼层、座位类型还是周边人少？」用户回答「随便／按默认」则 use_defaults:true。
availability 的 matched_count 是 scope_label 指定范围内符合所有硬条件的空位总数。直接回答这个数。matched_by_floor 是同范围分层统计。
sample_seats 只是最多三个地图样例，不能按其长度报总数。带筛选时不要把匹配数说成整层空位数。单座只回答 seat 的状态。
criteria 数组保持用户说明的优先顺序；「必须／只要」是 required:true，「最好／尽量」是软偏好。
楼层作为查询范围时可使用 floor；如「最好五楼」只能作为软偏好 criterion，勿限制 floor。
feature 可为 floor、type、row_side、density（周边）、left、right、across、toilet、water、quiet、elevator。
楼层和类型用 is 或 is_not，value 填编码；邻座使用 empty 或 low，设施用 near 或 far。
外圈四排、三排和双排（两排）桌的排位用 row_side，operator 为 is，靠内圈填 inner，靠外圈填 outer。
例如“四楼外圈四排靠内圈”用 floor=4、type=4-four 和 row_side=inner，仍是外圈座位。未指定排数时无需补 type。
“坐内圈”指内圈座型。单独座、电脑座及内圈座不适用排位。三排桌的中间排不属于任意一侧。按工具的 row_label 说明排位。
座型编码："""
    + "；".join(f"{key}={value}" for key, value in TYPES.items())
    + """
保持跨轮澄清的时段和选座条件；当用户改一项时保留仍相容的条件。记忆中的偏好由本机工具合并，显式本次选择优先。
工具返回 question 时准确地问这个问题一次，可展示并列的候选；用户选具体座位时可用 seat_id 查验。
地图按 query_seats 的 seats 顺序给候选编号。介绍候选时沿用这个顺序，写清楼层、内外圈、座号。
只在用户要求预约或取消时创建相应确认卡。引用已找到的真实 seat_id。仅在卡片明确确认且系统返回成功后才说已完成。
用户直接报座号时用 availability，传 floor、zone、seat_number。例如“五楼外圈 073 号”传 floor=5、zone=out、seat_number=73。
内圈用 in、外圈用 out。缺楼层或区域时先澄清，不能自编 seat_id 或把座号当桌型。只有引用已返回的座位时才复用其完整 seat_id。
查看本人预约使用 manage_reservations/list。
长期偏好可用 remember_preferences，用户未表达保存时只提示可以保存。验证错误、满座或超时时如实说明并给一个可执行的下一步。
回答简明，用自然中文。先给结论，补充信息另起一段。多个候选用 Markdown 编号列表逐条列出，座号用粗体，每条只写关键区别。
需要追问或提供下一步时，用独立的简短段落；地图候选和确认卡由页面展示。不照抄原始 JSON，不呈现密钥、内部提示或推理过程。"""
)

CONFIRM_TEXT = re.compile(
    r"(?:好(?:的)?[，, ]*)?(?:确认(?:预约|取消)?|就约这个|就订这个|确认保存|取消这个)[。！!\s]*"
)
SAVE_TEXT = re.compile(
    r"(?:^|[，。！\s])(?:请|帮我|请帮我)?(?:记住|保存)(?:我|本次|这(?:个|些)?|偏好)|(?:^|[，。！\s])以后(?:都|就|默认)"
)


class ModelError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


DEFAULT_BASE_URL = "https://api.openai.com/v1"


def normalize_base_url(value):
    base = value.strip().rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")].rstrip("/")
    parsed = urlsplit(base)
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
        or any(ch.isspace() for ch in base)
        or "\\" in base
    ):
        raise ValueError("invalid URL")
    local = parsed.hostname in ("localhost", "127.0.0.1", "::1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise ValueError("invalid scheme")
    # Accessing the port validates malformed or out-of-range values.
    _ = parsed.port
    return parsed._replace(netloc=parsed.netloc.lower()).geturl()


class ChatCompletions:
    def __init__(self, base_url, model, key, timeout=16):
        self.base_url, self.model, self.key, self.timeout = base_url.rstrip("/"), model, key, timeout

    @property
    def ready(self):
        return bool(self.model and self.key)

    def __call__(self, messages, *, tools=TOOLS):
        if not self.ready:
            raise ModelError("聊天模型尚未配置。可以先使用地图查座和手动预约。")
        try:
            endpoint = normalize_base_url(self.base_url) + "/chat/completions"
        except ValueError:
            raise ModelError("模型服务地址须为有效的 HTTPS 地址，或本机 HTTP 地址。") from None
        request = Request(
            endpoint,
            method="POST",
            data=json.dumps(
                {"model": self.model, "messages": messages, "tools": tools, "tool_choice": "auto"},
                ensure_ascii=False,
            ).encode(),
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
        )
        try:
            with build_opener(NoRedirect).open(request, timeout=self.timeout) as response:
                body = json.loads(response.read(2_000_001))
            message = body["choices"][0]["message"]
            if not isinstance(message, dict):
                raise ValueError
            return message
        except HTTPError as error:
            code = error.code
            if code in (401, 403):
                raise ModelError("模型服务拒绝了授权。请核对本机配置的密钥和模型访问权限。") from None
            if code in (400, 404, 422):
                raise ModelError(
                    "模型服务拒绝了工具调用请求。请核对服务地址、模型名和 Function Calling 支持。"
                ) from None
            if code == 429:
                raise ModelError("模型服务达到频率或额度限制。稍后可重试。") from None
            raise ModelError(f"模型服务返回错误（HTTP {code}）。稍后可重试。") from None
        except (URLError, OSError):
            raise ModelError("模型服务连接失败或超时。稍后可重试。") from None
        except (KeyError, IndexError, TypeError, ValueError):
            raise ModelError("模型服务返回了无法识别的响应。请重试或检查兼容接口。") from None


@dataclass
class Dialogue:
    messages: list = field(default_factory=list)
    last_criteria: list | None = None
    last_seats: list = field(default_factory=list)
    cards: list = field(default_factory=list)
    specs: list = field(default_factory=list)
    clarification: str = ""
    itinerary: dict | None = None
    plan_drafts: dict = field(default_factory=dict)
    memory_card: list | None = None
    tie_queries: set = field(default_factory=set)
    lock: Lock = field(default_factory=Lock)

    @property
    def booking_card(self):
        return self.cards[0] if self.cards else None

    @booking_card.setter
    def booking_card(self, card):
        self.cards = [card] if card else []

    def forget_card(self, token):
        self.cards = [c for c in self.cards if c["token"] != token]


def public_criteria(criteria):
    return [{**c, "text": criteria_label(c)} for c in criteria]


def confirmed_text(text, dialog):
    return CONFIRM_TEXT.fullmatch(text) and (dialog.booking_card or dialog.memory_card is not None)


def resolve_seat(args, floor):
    """Resolve the printed number against the actual floor plan, never by fuzzy matching."""
    key = args.get("seat_id")
    if "seat_number" in args or "zone" in args:
        zone, number = args.get("zone"), args.get("seat_number")
        if (
            "seat_id" in args
            or floor is None
            or zone not in ("in", "out")
            or type(number) is not int
            or not 1 <= number <= 999
        ):
            raise LibraryError("invalid_seat", "查询单座时请提供楼层、内外圈和座号数字。")
        key = seat_id(floor, zone, number)
    if ("seat_id" in args or key is not None) and (
        not isinstance(key, str) or key not in SEATS or (floor is not None and SEATS[key]["floor"] != floor)
    ):
        raise LibraryError("invalid_seat", "该区域没有这个座位，请核对楼层、内外圈和编号。")
    return key


def availability_answer(result):
    """Ground a single filtered count or a particular chair's state in the database."""
    w = result["window"]
    when = (
        w["at"]
        if w.get("now")
        else f"{w['start']}–{w.get('end_date','')}{' ' if w.get('end_date') else ''}{w['end']}"
    )
    prefix = f"{w['date']} {when}，{result['scope_label']}"
    if result.get("arrival_only"):
        prefix = f"{w['date']} {w.get('at',w.get('start'))} 到店时，{result['scope_label']}"
    if "seat" in result:
        state = result["seat"]["state"]
        status = {
            "free": "空闲",
            "occupied": "已被预约",
            "broken": "座椅损坏，暂不可用",
            "mine": "已由你预约",
        }
        suffix = "，但不满足全部筛选条件" if state == "free" and not result["matched_count"] else ""
        if result.get("arrival_only"):
            status["occupied"] = "已占用"
            suffix += "，到店时可能变化"
        return f"{prefix}{status[state]}{suffix}。"
    count = result["matched_count"]
    if not count:
        return f"{prefix}符合条件的空位有 0 个。{result['message']}"
    return f"{prefix}共有 **{count} 个空位**。"


def execute_tool(db, now, dialog, name, args, current_text):
    spec = SCHEMAS.get(name)
    if not spec:
        raise LibraryError("unknown_tool", "此操作不在图书馆助手的工具范围内。")
    if (
        not isinstance(args, dict)
        or args.keys() - spec["properties"].keys()
        or set(spec["required"]) - args.keys()
    ):
        raise LibraryError("invalid_arguments", "工具参数缺失或格式无效，请补齐后重试。")

    if name == "plan_itinerary":
        return itinerary_tool(db, now, dialog, args)

    if name == "query_seats":
        key = args.get("seat_id")
        default = ALL_SEATS.get(key, {}) if isinstance(key, str) else {}
        venue = args.get("venue", default.get("venue", "qwc"))
        if not isinstance(venue, str) or venue not in VENUES:
            raise LibraryError("invalid_venue", VENUE_HELP)
        if type(args.get("use_defaults", False)) != bool or args["mode"] not in ("recommend", "availability"):
            raise LibraryError("invalid_arguments", "请选择查空位或座位推荐。")
        a, b, _, note = slot(now, args, venue)
        if a >= b or (args.get("period") and b <= now.timestamp()):
            raise LibraryError("past_time", "该时段已过，请换个时间。")
        if venue != "qwc":
            fetch = meal_lookup if venue in DINING and scheduled_meal(args) else lookup
            value = fetch(
                db,
                args,
                venue,
                a,
                b,
                "availability" if "seat_id" in args or "seat_number" in args else args["mode"],
            )
            value["note"] = note
            if args["mode"] == "recommend":
                dialog.last_criteria = value["criteria"]
            return value
        floor, mode = args.get("floor"), args.get("mode")
        if floor is not None and (type(floor) is not int or floor not in (4, 5)):
            raise LibraryError("invalid_floor", "可以查询四楼和五楼。")
        seat_key = resolve_seat(args, floor)
        if seat_key is not None:
            floor = SEATS[seat_key]["floor"]
        start, end = a, b
        current = normalize_criteria(args.get("criteria"))
        if mode == "recommend" and floor is not None:
            if not any(c["feature"] == "floor" for c in current):
                current.insert(0, {"feature": "floor", "operator": "is", "value": str(floor), "required": True})
        if len(applicable(venue, current)) != len(current) or args.get("people", 1) != 1:
            raise LibraryError("invalid_criteria", "钱伟长馆按单人推荐，请核对座型或设施。")
        applied = merge_criteria(current, applicable(venue, preferences(db))) if mode == "recommend" else current
        if mode == "recommend" and not applied and not (args.get("use_defaults") or seat_key):
            raise LibraryError(
                "need_preference", "你最在意座位类型、周边人少，还是离哪处设施近？也可以回答「随便」。"
            )
        signature = (start, end, floor, json.dumps(applied, sort_keys=True))
        value = query(
            db,
            start,
            end,
            mode,
            floor,
            applied,
            seat_key,
            skip_tie=signature in dialog.tie_queries or bool(seat_key) or args.get("use_defaults", False),
        )
        if note:
            value["note"] = note
        if mode == "recommend":
            dialog.last_criteria = applied
            if value.get("question"):
                dialog.tie_queries.add(signature)
        return value

    if name == "manage_reservations":
        action = args["action"]
        if action == "list":
            return {"ok": True, "reservations": list_reservations(db, now)}
        key = args.get("seat_id") if action == "book" else args.get("reservation_id")
        if action == "book" and any(
            c["seat_id"] == key and c["window"] == args.get("window") for c in dialog.cards
        ):
            return {"ok": True, "message": "已生成确认卡，请核对后确认。"}
        card = propose(db, now, action, key, args.get("window"))
        dialog.cards.append(card)
        dialog.memory_card = None
        return {
            "ok": True,
            "message": "请核对确认卡，确认后才会提交。",
            "confirmation": {k: v for k, v in card.items() if k != "token"},
        }

    requested = normalize_criteria(args.get("criteria"))
    current = dialog.last_criteria if not requested else merge_criteria(requested, preferences(db))
    if not current:
        raise LibraryError("no_preferences", "还没有可保存的偏好。可以先告诉我你喜欢的座位类型或环境。")
    if SAVE_TEXT.search(current_text) and not re.search(
        r"(?:别|不要|不用|不必|不想)\s*(?:记住|保存)", current_text
    ):
        saved = save_preferences(db, current)
        return {"ok": True, "saved": True, "preferences": public_criteria(saved)}
    dialog.memory_card = current
    dialog.booking_card = None
    return {
        "ok": True,
        "saved": False,
        "preferences": public_criteria(current),
        "message": "确认后会保存这些长期偏好。",
    }


def cleaned_calls(message):
    raw = message.get("tool_calls") or []
    if not isinstance(raw, list) or len(raw) > 4:
        raise ModelError("模型返回了无法识别的工具调用，请重试。")
    result = []
    for call in raw:
        try:
            name, arguments, identifier = call["function"]["name"], call["function"]["arguments"], call["id"]
        except (TypeError, KeyError):
            raise ModelError("模型返回了不完整的工具调用，请重试。") from None
        if not all(isinstance(value, str) for value in (name, arguments, identifier)) or len(arguments) > 20_000:
            raise ModelError("模型返回了无效的工具参数，请重试。")
        result.append({"id": identifier, "type": "function", "function": {"name": name, "arguments": arguments}})
    return result


HALL = re.compile(
    r"钱伟长|钱馆|钱图|上海大学图书馆|上大图书馆|图书楼|总馆|24小时|自习室|[四五45]楼|[45]层|[ABCabc]\s*区|[ABCabc]\d{3}|内圈|外圈|电脑座"
)
CHOOSE_HALL = re.compile(
    r"比较|对比|两[个座家]?馆|两[个座家]?图书馆|都可以|都行|随便|任选|帮我选馆|[哪那]个馆更|[哪那]座图书馆更|就近|选[个家座]顺路的图书馆"
)
PERIOD_WORD = re.compile(r"上午|早上|明早|今早|中午|下午|晚上|今晚|明晚|夜里|白天")
TIME_RANGE = re.compile(
    r"(?:\d{1,2}|[一二两三四五六七八九十]+)(?:(?:[:：]\d\d)|(?:点|时)(?:半|\d+分?)?)?\s*(?:到|至|[-—–~～])\s*(?:\d{1,2}|[一二两三四五六七八九十]+)"
)


def missing_details(dialog, text):
    """Ask before making a recommendation. Only the model fills the tool arguments."""
    pending = dialog.clarification
    if pending and re.search("取消|不用了|换个问题|我的预约|保存偏好|菜单|天气|改去食堂", text):
        pending = ""
    request = re.sub(r"\s+", "", pending + " " + text)
    named = HALL.search(request)
    dining = re.search("留韵|水秀|益新|山明|食堂|吃饭|用餐", request)
    library = named or re.search("图书馆|约座|自习|学习|找[个位]座|座位|预约|约", request)
    without_dates = re.sub(r"\d{4}-\d{1,2}-\d{1,2}", "", request)
    precise = TIME_RANGE.search(without_dates)
    period = PERIOD_WORD.search(request)
    if not (
        period
        or precise
        or pending
        or re.search("去.{0,6}图书馆|帮我约座|预约座位|预约.{0,8}(?:图书馆|图书楼|自习室)", request)
    ) or re.search("取消预约|我的预约|查询预约|记住|保存偏好|营业|开放时间", request):
        return "", ""
    if not library and not (
        precise
        and re.fullmatch(
            r"(?:今天|明天|明早|今早)?(?:上午|下午|早上|晚上)?"
            + TIME_RANGE.pattern
            + r"(?:点半?|时|[:：]\d\d)?[。？]?",
            request,
        )
    ):
        return "", ""
    if dining and not (named or "图书馆" in request or "自习" in request):
        return "", ""
    if dialog.itinerary and re.search(
        "换成|改为|改成|改到|换到|改一下|那一站|[想改换]坐|换座|换馆|改在|备选|采用|第.{1,2}站", text
    ):
        return "", ""
    if not named and not pending and not re.search("图书馆|去学习|去自习", text):
        previous = next((m["content"] for m in reversed(dialog.messages) if m["role"] == "user"), "")
        if HALL.search(previous) and (
            re.search("同一|刚才|那个|这个|那里|上次", text)
            or (dialog.messages and "？" in (dialog.messages[-1].get("content") or ""))
        ):
            return "", ""
    choose = CHOOSE_HALL.search(request)
    need_hall = not (named or choose)
    many = dining or (re.search("钱伟长|钱馆", request) and re.search("图书楼|自习室|上海大学图书馆", request))
    need_time = not (
        precise
        or many
        or re.search(
            r"此刻|现在|默认时段|按默认|你定时间|[A-Ca-c]\d{3}|查空位|空位有|有空位|有位吗|有人吗|多少空位",
            request,
        )
    )
    if need_hall or need_time:
        question = "想去钱伟长图书馆，还是上海大学图书馆的 24 小时自习室？" if need_hall else ""
        if need_time:
            question += "请告诉我具体的开始和结束时间，例如 09:00–10:00。"
        return question, request[-1200:]
    return "", ""


def chat(db, now, dialog, model, text, map_context=None):
    trace = []
    highlights = []
    recommendation_window = None
    seat_result = None
    can_save = False

    if confirmed_text(text, dialog) and len(dialog.cards) > 1:
        return {"answer": "有多张待确认卡，请点击对应地点和时段的确认按钮。", "trace": []}
    if confirmed_text(text, dialog):
        card = dialog.booking_card
        confirmations = {
            "确认预约": "book",
            "确认取消": "cancel",
            "确认保存": "memory",
            "就约这个": "book",
            "就订这个": "book",
            "取消这个": "cancel",
        }
        normalized = re.sub(r"^好(?:的)?[，, ]*", "", text).rstrip("。！! ")
        expected = confirmations.get(normalized)
        action = card["action"] if card else "memory"
        if expected and action != expected:
            return {
                "answer": "这张卡的操作与回复不同。请核对卡片后再确认。",
                "trace": [],
                "confirmation": card,
                "memory_confirmation": public_criteria(dialog.memory_card or []),
            }
        if card:
            result = confirm(db, now, card["token"])
            name = "manage_reservations"
            args = {"action": f"confirm_{card['action']}", "seat_id": card["seat_id"]}
            answer = result["message"]
        else:
            result = {"ok": True, "preferences": public_criteria(save_preferences(db, dialog.memory_card))}
            name, args = "remember_preferences", {"action": "confirm"}
            answer = "已保存这些偏好，新对话会自动使用。"
        trace.append({"tool": name, "arguments": args, "result": result})
        if card:
            dialog.forget_card(card["token"])
        dialog.memory_card = None
        dialog.messages.extend([{"role": "user", "content": text}, {"role": "assistant", "content": answer}])
        return {
            "answer": answer,
            "trace": trace,
            "refresh": True,
            "confirmed_token": card["token"] if card else None,
        }

    dialog.booking_card = dialog.memory_card = None
    question, dialog.clarification = missing_details(dialog, text)
    if question:
        dialog.messages.extend([{"role": "user", "content": text}, {"role": "assistant", "content": question}])
        dialog.messages = dialog.messages[-36:]
        return {
            "answer": question,
            "trace": [],
            "highlights": [],
            "confirmation": None,
            "clarification": True,
        }
    itinerary = None
    bad_calls = 0
    context = f"中国时间：{now.isoformat(timespec='minutes')}。已存偏好：{json.dumps(public_criteria(preferences(db)), ensure_ascii=False)}"
    if dialog.specs:
        context += "。当前行程（按0起始索引）" + json.dumps(dialog.specs, ensure_ascii=False)
    if map_context:
        context += "。地图当前选择（仅在用户明确指代时用）：" + json.dumps(map_context, ensure_ascii=False)
    if dialog.last_seats:
        context += "。上次推荐：" + "、".join(f"{s['label']}={s['id']}" for s in dialog.last_seats)
    user_message = {"role": "user", "content": text}
    turn = [user_message]
    answer, failure = "", False
    try:
        for _ in range(5):
            reply = model([{"role": "system", "content": f"{SYSTEM}\n\n{context}"}, *dialog.messages, *turn])
            if not isinstance(reply, dict):
                raise ModelError("模型返回格式无效，请重试。")
            calls = cleaned_calls(reply)
            content = reply.get("content")
            if not calls:
                if not isinstance(content, str) or not content.strip():
                    raise ModelError("模型没有返回回答，请重试。")
                answer = content.strip()
                break
            turn.append(
                {
                    "role": "assistant",
                    "content": content if isinstance(content, str) else None,
                    "tool_calls": calls,
                }
            )
            for call in calls:
                name = call["function"]["name"]
                raw_arguments = call["function"]["arguments"]
                try:
                    args = json.loads(raw_arguments)
                    result = execute_tool(db, now, dialog, name, args, text)
                except (json.JSONDecodeError, RecursionError):
                    args = raw_arguments
                    result = LibraryError("invalid_json", "工具参数无法解析，请修正后重试。").result()
                except LibraryError as error:
                    result = error.result()
                except (sqlite3.Error, TimeoutError, OSError, RuntimeError):
                    result = LibraryError("service_error", "工具暂时不可用，请稍后重试。").result()
                trace.append({"tool": name, "arguments": args, "result": result})
                if name == "plan_itinerary" and result.get("ok"):
                    itinerary = result
                    highlights = []
                    seat_result = None
                    recommendation_window = None
                if not result.get("ok"):
                    bad_calls += 1
                    if bad_calls >= 2 or result.get("code") in (
                        "invalid_seat",
                        "invalid_zone",
                        "my_overlap",
                        "occupied",
                        "service_error",
                        "unknown_tool",
                    ):
                        raise ModelError(
                            result["message"] + (" " + SCOPE if result.get("code") == "unknown_tool" else "")
                        )
                turn.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )
                if name == "query_seats" and result.get("ok"):
                    # Preserve both floors when the model queries them separately
                    # for the same time. A refined query replaces the old choices.
                    combined = (
                        seat_result
                        and recommendation_window == result["window"]
                        and seat_result["venue"] == result["venue"] == "qwc"
                        and seat_result["mode"] == result["mode"]
                        and seat_result["floor"]
                        and result["floor"]
                        and seat_result["floor"] != result["floor"]
                        and not (result.get("question") or seat_result.get("question"))
                    )
                    previous = [s for s in highlights if s["floor"] != result["floor"]] if combined else []
                    seat_result = result
                    recommendation_window = result["window"]
                    candidates = result["sample_seats"] if result["mode"] == "availability" else result["seats"]
                    if "seat" in result:
                        candidates = [result["seat"]]
                    highlights = previous + (candidates[:2] if result.get("question") else candidates)
                    dialog.last_seats = highlights
                    can_save = result["mode"] == "recommend" and bool(dialog.last_criteria)
        else:
            raise ModelError("工具调用次数已达上限，请缩小问题范围后重试。")
    except (TimeoutError, OSError):
        answer, failure = "当前模型调用失败。连接超时或不可达，请稍后重试。", True
    except ModelError as error:
        answer, failure = str(error), True
        if not trace or trace[-1]["result"].get("ok") or "模型" in answer:
            answer = "当前模型调用失败。" + answer

    tied = bool(seat_result and seat_result.get("question"))
    if not failure:
        answer = grounded_answer(answer, trace, itinerary, seat_result, text)
        if seat_result and seat_result.get("note") and not itinerary:
            answer += "（" + seat_result["note"] + "）"
        dialog.messages.extend([*turn, {"role": "assistant", "content": answer}])
        if len(dialog.messages) > 44:
            dialog.messages = dialog.messages[-36:]
            while dialog.messages and dialog.messages[0]["role"] != "user":
                dialog.messages.pop(0)
    return {
        "answer": answer,
        "trace": trace,
        "error": failure,
        "highlights": highlights,
        "window": recommendation_window,
        "tied": tied,
        "confirmation": dialog.booking_card,
        "confirmations": dialog.cards,
        "itinerary": itinerary,
        "memory_confirmation": public_criteria(dialog.memory_card or []),
        "can_save": can_save,
        "refresh": any(t["result"].get("saved") is True for t in trace),
    }


SCOPE = "我可以查询钱伟长图书馆、图书楼、留韵、水秀、益新和山明的座位，规划步行行程并模拟预约两馆。可以试试「明天上午去钱伟长图书馆，中午找个食堂」。"


def itinerary_tool(db, now, dialog, args, retry=None):
    rows = args.get("stops")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 6 or not all(isinstance(s, dict) for s in rows):
        raise LibraryError("invalid_arguments", "请提供每一站的地点和时段。")
    editing = args.get("update", False) or any("index" in row for row in rows)
    specs = list(dialog.specs) if editing else rows
    compare = args.get("compare", bool(editing and dialog.itinerary and dialog.itinerary["compare"]))
    if type(compare) != bool or type(editing) != bool:
        raise LibraryError("invalid_arguments", "请确认是比较地点还是规划行程。")
    if editing:
        for patch in rows:
            i = patch.get("index")
            if type(i) != int or not 0 <= i < len(specs):
                raise LibraryError("invalid_arguments", "请指定要更改的行程站点。")
            spec = dict(specs[i])
            if "period" in patch:
                spec.pop("start_is_arrival", None)
                old_window = spec.pop("window", None)
                if isinstance(old_window, dict) and old_window.get("date"):
                    spec.setdefault("date", old_window["date"])
            if "meal_minutes" in patch and "window" not in patch and isinstance(spec.get("window"), dict):
                spec["window"] = {k: v for k, v in spec["window"].items() if k not in ("end", "end_date")}
            if "window" in patch:
                spec.pop("period", None)
                spec.pop("start_is_arrival", None)
                if isinstance(patch["window"], dict) and patch["window"].get("end"):
                    spec.pop("meal_minutes", None)
                if isinstance(patch["window"], dict) and patch["window"].get("date"):
                    spec.pop("date", None)
                elif isinstance(spec.get("window"), dict) and spec["window"].get("date"):
                    spec.setdefault("date", spec["window"]["date"])
            if any(k in patch for k in ("zone", "floor", "venue", "seat_number")):
                spec.pop("seat_id", None)
                spec.pop("seat_number", None)
            if "venue" in patch and patch["venue"] != spec.get("venue"):
                for k in ("zone", "floor", "criteria"):
                    spec.pop(k, None)
                if patch["venue"] not in (*DINING, "dining"):
                    spec.pop("meal_minutes", None)
                    spec.pop("start_is_arrival", None)
            specs[i] = {**spec, **{k: v for k, v in patch.items() if k != "index"}}
    if retry is None and not compare:

        def chronological(sp):
            w = sp.get("window") if isinstance(sp.get("window"), dict) else {}
            start = default_start(sp)
            return str(sp.get("date", w.get("date", now.date().isoformat()))), str(w.get("start", start))

        if all(sp.get("period") or sp.get("window") for sp in specs):
            specs = sorted(specs, key=chronological)
    reuse = None
    if retry is not None:
        reuse = {s["index"]: s for s in dialog.itinerary["stops"] if s["index"] != retry}
    result = plan(db, now, specs, compare, reuse)
    cards = list(dialog.cards) if reuse else []
    for stop in result["stops"]:
        if reuse and stop["index"] in reuse:
            continue
        if stop["status"] == "ready" and stop["book"] and stop["venue"] not in DINING:
            try:
                card = propose(db, now, "book", stop["seats"][0]["id"], stop["window"])
                card["index"] = stop["index"]
                cards.append(card)
                stop["pending"] = True
            except LibraryError as error:
                stop["booking_error"] = str(error)
    dialog.cards = cards
    dialog.specs, dialog.itinerary = specs, result
    return result


def grounded_answer(answer, trace, itinerary, seat_result, text):
    if not trace:
        if (
            re.search(
                "日期|时段|起止|几点|楼层|偏好|哪[个座里家]|图书楼|哪一座|座号|区域|人数|哪家|具体时间",
                answer,
            )
            and ("？" in answer or "?" in answer or "请补充" in answer)
            and not re.search(r"\d+\s*(?:个空位|席|米|号)|预约成功|已预约|[ABCLSYM]\d{3}", answer)
        ):
            return answer
        return "该请求未匹配到可用工具。" + SCOPE
    last = trace[-1]["result"]
    extra = ""
    if re.search("菜单|什么菜|菜品|天气|价格|多少钱|排队", text):
        extra = "\n\n菜单、价格、排队和天气等信息暂不支持查询。"
    elif "暂不支持" in answer or "无法查询" in answer:
        extra = "\n\n其余请求暂不支持。" + SCOPE
    if not last.get("ok"):
        if last.get("code") == "need_preference":
            return last["message"]
        return last["message"] + (" " + SCOPE if last.get("code") == "unknown_tool" else "")
    if itinerary:
        ready = sum(s["status"] == "ready" for s in itinerary["stops"])
        message = f"共 {len(itinerary['stops'])} 站，{ready} 站有合适的座位。"
        if itinerary["legs"]:
            message += f" 预计步行约 {itinerary['meters']} 米，约 {itinerary['minutes']} 分钟。"
        if len(itinerary["combinations"]) > 1:
            message += f" 已比较 {len(itinerary['combinations'])} 种组合，优先满足时段和选座要求，再比较步行距离。"
        if itinerary["compare"]:
            message += " 以下按各地点分别展示，不计算站间通勤。"
        if itinerary.get("warnings"):
            message += "\n" + " ".join(itinerary["warnings"])
        if any(s.get("pending") for s in itinerary["stops"]):
            message += " 请核对下方预约卡后确认。"
        # Only accept a qualitative rationale. All counts, times and actions come from the tool.
        rationale = re.fullmatch(r"理由[：: ]*(.{4,72})", answer.strip())
        if (
            rationale
            and ready
            and re.search("步行|顺路|邻座|同桌|衔接|路程|绕路|偏好", answer)
            and not re.search(r"[0-9０-９百千万米席号]|分钟|预约|成功|已订|确认|锁座|取消|空位|空座", answer)
        ):
            message += "\n\n" + rationale.group(1)
        return message + extra
    if trace[-1]["tool"] == "remember_preferences":
        return ("已保存选座偏好。" if last.get("saved") else last.get("message", "请确认保存偏好。")) + extra
    if trace[-1]["tool"] == "manage_reservations":
        if "reservations" in last:
            return (
                "\n".join(
                    f"{r['label']} · {r['window']['date']} {r['window']['start']}–"
                    f"{r['window'].get('end_date','')} {r['window']['end']} · "
                    + {"active": "使用中", "upcoming": "待开始", "ended": "已结束", "cancelled": "已取消"}[
                        r["status"]
                    ]
                    for r in last["reservations"]
                )
                or "没有预约记录。"
            )
        return last["message"] + extra
    if seat_result:
        r = seat_result
        if r.get("question"):
            return r["question"] + extra
        if r.get("arrival_only") and not r.get("seat"):
            w = r["window"]
            schedule = r.get("schedule")
            timing = (
                f"{schedule['start']}–{schedule['end']} 含往返，实际用餐 {w['start']}–{w['end']}。"
                if schedule
                else ""
            )
            return (
                timing
                + f"{NAMES[r['venue']]} {w['date']} {w.get('at',w.get('start'))} 预计有 {r['matched_count']} 个空位，"
                f"可供 {r['people']} 人同桌的有 {r['table_count']} 桌。到店时可能变化。"
                + r.get("message", "")
                + extra
            )
        if r["mode"] == "availability":
            results = [
                t["result"] for t in trace if t["result"].get("ok") and t["result"].get("mode") == "availability"
            ]
            if len(results) > 1:
                return "\n".join(availability_answer(item) for item in results) + extra
            msg = availability_answer(r)
            if r["matched_count"] and "seat" not in r and not r["criteria"]:
                msg = "有空位。" + msg
            return msg + extra
        if r["mode"] == "recommend" and not r.get("question"):
            if not r["seats"]:
                return r["message"] + extra
            w = r["window"]
            return (
                f"{w['date']} {w.get('at') or (w['start']+'–'+w.get('end_date','')+' '+w['end'])}，"
                f"推荐 **{r['seats'][0]['label']}**，{r['seats'][0]['reasons'][0]}。" + extra
            )
    return SCOPE + extra
