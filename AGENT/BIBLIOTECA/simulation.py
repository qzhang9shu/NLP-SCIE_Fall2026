import random, math
from datetime import datetime,timedelta
from database import connect
from config import now

def is_open(t): return 7<=t.hour<22

def change(c,id,status,t):
    end=leave=away=None
    if status=='occupied':
        end=(t+timedelta(minutes=random.randint(30,360))).isoformat(); leave=(t+timedelta(minutes=random.randint(15,90))).isoformat()
    if status=='away':
        limit=60 if 11<=t.hour<13 or 17<=t.hour<19 else 30
        away=(t+timedelta(minutes=limit)).isoformat(); leave=(t+timedelta(minutes=random.randint(5,limit+10))).isoformat()
    c.execute('UPDATE seats SET status=?,until=?,leave_at=?,away_until=? WHERE id=?',(status,end,leave,away,id)); c.execute('INSERT INTO events VALUES(?,?,?)',(t.isoformat(),id,status))

def reset(t,scene='normal'):
    with connect() as c:
        c.execute("UPDATE seats SET status='free',until=NULL,leave_at=NULL,away_until=NULL"); c.execute('DELETE FROM bookings'); c.execute('DELETE FROM events')
        for room, in c.execute('SELECT id FROM rooms').fetchall():
            h=8
            while h<21:
                h+=random.randint(0,2); duration=random.choice([1,2,3]); e=min(22,h+duration)
                if h<e and random.random()<.75: c.execute('INSERT INTO bookings VALUES(?,?,?,?)',(room,t.replace(hour=h,minute=0,second=0,microsecond=0).isoformat(),t.replace(hour=e if e<24 else 23,minute=0,second=0,microsecond=0).isoformat(),random.randint(4,8)))
                h=e+1
        c.execute("INSERT OR REPLACE INTO meta VALUES('time',?)",(t.isoformat(),))
    tick(t,scene,initial=True)

def tick(t,scene='normal',initial=False):
    with connect() as c:
        old=c.execute("SELECT value FROM meta WHERE key='time'").fetchone()
        if old and datetime.fromisoformat(old[0]).date()!=t.date():
            pass # caller resets on date change
        c.execute("INSERT OR REPLACE INTO meta VALUES('time',?)",(t.isoformat(),))
        if not is_open(t):
            for r in c.execute("SELECT id FROM seats WHERE status!='free'").fetchall(): change(c,r[0],'free',t)
            return
        ts=t.isoformat()
        for r in c.execute("SELECT * FROM seats WHERE status!='free'").fetchall():
            if r['status']=='away':
                if r['away_until'] and r['away_until']<=ts: change(c,r['id'],'free',t)
                elif r['leave_at'] and r['leave_at']<=ts: change(c,r['id'],'occupied',t)
            elif r['until'] and r['until']<=ts: change(c,r['id'],'free',t)
            elif r['leave_at'] and r['leave_at']<=ts: change(c,r['id'],'away',t)
        h=t.hour+t.minute/60
        knots=[(7,0),(8,.25),(9,.55),(11,.75),(13,.65),(15,.85),(17,.80),(19,.85),(20,.70),(21,.40),(22,0)]
        rate=next((a+(b-a)*(h-x)/(y-x) for (x,a),(y,b) in zip(knots,knots[1:]) if x<=h<=y),0)
        rate={'normal':rate,'exam':min(.98,rate*1.65),'quiet':rate*.3,'full':1}[scene]
        free=c.execute("SELECT id,kind FROM seats WHERE status='free'").fetchall(); target=round(694*rate); delta=target-(694-len(free))
        if delta>0:
            for _ in range(min(len(free),delta if initial or scene=='full' else max(1,min(delta,15)))):
                r=random.choices(free,weights=[{'A':90,'B':100,'C':75,'L':40,'R':40}[r['kind']] for r in free])[0]; free.remove(r); change(c,r['id'],'occupied',t)
        elif delta<0:
            occupied=c.execute("SELECT id FROM seats WHERE status='occupied'").fetchall()
            for r in random.sample(occupied,min(len(occupied),-delta,15)): change(c,r[0],'free',t)
