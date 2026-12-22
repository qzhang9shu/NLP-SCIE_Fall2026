"""把今天答错、还没过对的词补回补考队列。

旧规则是「补考再错就交给明天」，队列里会留下一个没过的词却显示今天结束了。
新规则要求一直排到答对为止，这个脚本负责把旧数据补上。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
from core import database, settings_repo, study_log_repo, word_repo

TODAY = "2026-12-21"

database.init_db()

logs = [l for l in study_log_repo.get_all() if l.ts.startswith(TODAY)]
last = {}
for log in logs:
    last[log.word] = log

wrong = [w for w, log in last.items() if (log.quality or 0) < 4 and (log.mode or "") in ("new", "review", "retry", "recycle")]
print("今天最后一条还是错的词：", wrong)

by_name = {w.word: w for w in word_repo.get_all()}
ids = []
tries = {}
for name in wrong:
    word = by_name.get(name)
    if not word:
        continue
    ids.append(word.id)
    tries[word.id] = 2  # 已经过了一遍正课加一遍补考

settings_repo.set("retry", json.dumps({"date": TODAY, "ids": ids, "tries": {str(k): v for k, v in tries.items()}}))
print("写回队列：", ids, tries)
