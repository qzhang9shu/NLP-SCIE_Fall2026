from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
ROOT=Path(__file__).parent
DB=ROOT/'data'/'library.db'
TZ=ZoneInfo('Asia/Shanghai')
def now(): return datetime.now(TZ).replace(tzinfo=None)
BOOKS={1:'入口及学习区',2:'中外文学',3:'中外科研',4:'中外艺术',5:'功能性书籍：写作指导、语言学习'}
