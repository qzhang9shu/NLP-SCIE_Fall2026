"""把回锅队列改回「上一组刚学的新词」。

旧逻辑取的是最后 20 条日志，复习日志也占位，结果 5 个新词能堆出十几个回锅。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from core import database, settings_repo, study_log_repo, word_repo
from web.routes.api import _today

BOOK = "CET4-1039"

database.init_db()
today = _today()

logs = [l for l in study_log_repo.get_all(BOOK) if l.ts.startswith(today)]
new_names = [l.word for l in logs if (l.mode or "") == "new"]
tail = new_names[-20:]

by_name = {w.word: w for w in word_repo.get_all(BOOK)}
ids = [by_name[n].id for n in tail if n in by_name]

old = settings_repo.get("recycle")
print("旧队列：", old)
print("新队列：", ids, "（", tail, "）")

settings_repo.set("recycle", json.dumps(ids))
settings_repo.set("recycle_date", today)
print("已写回")
