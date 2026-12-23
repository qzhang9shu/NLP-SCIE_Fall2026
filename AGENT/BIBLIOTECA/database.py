import sqlite3
from config import DB
from library_layout import layout

def connect():
    DB.parent.mkdir(exist_ok=True); c=sqlite3.connect(DB,timeout=20); c.row_factory=sqlite3.Row; return c

def init():
    with connect() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS seats(id TEXT PRIMARY KEY,floor INTEGER,grp TEXT,num INTEGER,kind TEXT,window INTEGER,power TEXT,lamp INTEGER,aisle INTEGER,x REAL,y REAL,status TEXT DEFAULT 'free',until TEXT,leave_at TEXT,away_until TEXT); CREATE TABLE IF NOT EXISTS rooms(id TEXT PRIMARY KEY,floor INTEGER); CREATE TABLE IF NOT EXISTS bookings(room TEXT,start TEXT,end TEXT,people INTEGER,PRIMARY KEY(room,start)); CREATE TABLE IF NOT EXISTS events(time TEXT,id TEXT,event TEXT); CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);''')
        c.executemany('INSERT INTO seats(id,floor,grp,num,kind,window,power,lamp,aisle,x,y) VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET x=excluded.x,y=excluded.y',layout())
        c.executemany('INSERT OR IGNORE INTO rooms VALUES(?,?)',[(f'F{f}-D{i:02}',f) for f in (2,3,4) for i in (1,2)])

def rows(sql,args=()):
    with connect() as c: return [dict(r) for r in c.execute(sql,args)]
