"""按新口径重算今天的「再学一组」复习量。

旧算法用「今天之前学过的词」封顶，第一天这个数是 0，
点了加组只加新词、复习加出个 0。改成按学过的全部词重算一次。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from core import database, settings_repo, study_log_repo, word_repo
from web.routes.api import _tally, learned_pool, review_pool

BOOK = "CET4-1039"

database.init_db()

today = settings_repo.get("sim_date") or ""
import datetime

today = today.strip() if len(today.strip()) == 10 else datetime.date.today().isoformat()

kv = settings_repo.get_all()
if kv.get("extra_date") != today:
    print("今天没加过组，不用改")
    sys.exit(0)

extra_new = int(kv.get("extra_new") or 0)
extra_review = int(kv.get("extra_review") or 0)
print("改前：extra_new =", extra_new, " extra_review =", extra_review)

settings = settings_repo.load_settings()
base_new = max(0, int(settings.daily_goal_new))
base_review = max(0, int(settings.daily_goal_review))
ratio = base_review / base_new if base_new > 0 and base_review > 0 else (settings.daily_ratio or 2.5)

logs = [l for l in study_log_repo.get_all(BOOK) if l.ts.startswith(today)]
tally = _tally(logs)
served_review = tally["served_review"]

pool = learned_pool(BOOK)
base_part = min(base_review, review_pool(BOOK, today))
# 记账按比例算，加出来的复习量封顶是「手上有多少词能复习」；
# 和上一轮复习过的词重合也算数，所以不扣已经加过的部分
want = max(0, min(round(extra_new * ratio), pool))

print("学过的词 =", pool, " 基础一档 =", base_part, " 比例 =", round(ratio, 2))
print("按新口径应该是", want)

if want != extra_review:
    settings_repo.set("extra_review", str(want))
    print("已改成", want)
else:
    print("已经是这个数，不用动")
