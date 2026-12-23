"""Local itinerary bookmarks. Only the server can produce a savable draft."""

import json
import secrets
from datetime import date, timedelta

from library import USER, LibraryError, local_time
from planner import FIELDS


def attach_draft(dialog, response, now):
    itinerary = response.get("itinerary")
    if not itinerary or itinerary["compare"] or not any(s["status"] == "ready" for s in itinerary["stops"]):
        return response
    # Keep a separate version for each reply. A later edit must not change
    # what the save button on an earlier card refers to.
    stops, specs = [], []
    for stop, original in zip(itinerary["stops"], dialog.specs, strict=True):
        window = stop.get("window")
        spec = {k: v for k, v in original.items() if k in FIELDS and k != "book"}
        if stop["venue"]:
            spec["venue"] = stop["venue"]
        if window and not window.get("now"):
            spec["date"] = window["date"]
        specs.append(spec)
        seats = stop["seats"] if stop.get("arrival_only") else stop["seats"][:1]
        stops.append(
            dict(
                index=stop["index"],
                venue=stop["venue"],
                name=stop["name"],
                status=stop["status"],
                window=window,
                seats=[],
                positions=[{k: s[k] for k in ("id", "floor", "venue", "label")} for s in seats],
            )
        )
    plan_id = secrets.token_hex(16)
    snapshot = dict(
        stops=stops,
        specs=specs,
        day=now.date().isoformat(),
        **{k: itinerary[k] for k in ("legs", "meters", "minutes")}
    )
    dialog.plan_drafts[plan_id] = json.dumps(snapshot, ensure_ascii=False)
    response["plan_id"] = plan_id
    return response


def save(db, dialog, body, now):
    plan_id, title = body.get("plan_id"), body.get("title")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 60:
        raise LibraryError("invalid_title", "请输入 1–60 个字的行程名称。")
    if not isinstance(plan_id, str) or plan_id not in dialog.plan_drafts:
        raise LibraryError("invalid_plan", "这份规划已失效，请重新查询后保存。")
    db.execute(
        "INSERT INTO saved_itineraries VALUES (?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
        (plan_id, USER, title.strip(), int(now.timestamp()), dialog.plan_drafts[plan_id]),
    )
    db.commit()
    return plan_id


def read_plan(row, now):
    data = json.loads(row["data"])
    days = [date.fromisoformat(s["window"]["date"]) for s in data["stops"] if s["window"]]
    start = min(days, default=date.fromisoformat(data["day"]))
    last = max(
        [start]
        + [
            date.fromisoformat(s["window"].get("end_date", s["window"]["date"]))
            for s in data["stops"]
            if s["window"]
        ]
    )
    return dict(
        id=row["id"],
        title=row["title"],
        saved_at=local_time(row["created_at"]).isoformat(),
        start=start.isoformat(),
        days=(last - start).days + 1,
        today=now.date().isoformat(),
        **data
    )


def list_plans(db, now):
    rows = db.execute(
        "SELECT * FROM saved_itineraries WHERE owner=? ORDER BY created_at DESC, rowid DESC", (USER,)
    )
    return [{k: v for k, v in read_plan(row, now).items() if k != "specs"} for row in rows]


def remove(db, plan_id):
    count = db.execute("DELETE FROM saved_itineraries WHERE id=? AND owner=?", (plan_id, USER)).rowcount
    if not count:
        raise LibraryError("missing_plan", "未找到该行程，请刷新列表。")
    db.commit()


def reopen(db, plan_id, target_day, now):
    row = db.execute("SELECT * FROM saved_itineraries WHERE id=? AND owner=?", (plan_id, USER)).fetchone()
    if not row:
        raise LibraryError("missing_plan", "未找到该行程，请刷新列表。")
    saved = read_plan(row, now)
    tomorrow = now.date() + timedelta(days=1)
    if target_day not in (now.date().isoformat(), tomorrow.isoformat()) or (
        target_day == tomorrow.isoformat() and saved["days"] > 1
    ):
        raise LibraryError("invalid_day", "仅可选择今天或明天，跨日行程请从今天开始。")
    shift = date.fromisoformat(target_day) - date.fromisoformat(saved["start"])
    for spec in saved["specs"]:
        # Preserve default periods for later conversational edits. Never
        # replay the original request to create a pending booking.
        for obj in (spec, spec.get("window")):
            if isinstance(obj, dict):
                for field in ("date", "end_date"):
                    if field in obj:
                        try:
                            obj[field] = (date.fromisoformat(obj[field]) + shift).isoformat()
                        except (TypeError, ValueError, OverflowError):
                            raise LibraryError("invalid_day", "行程日期无效，请重新规划。") from None
    return saved["specs"]
