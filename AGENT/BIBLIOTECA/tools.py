from database import rows
from simulation import is_open
from datetime import datetime
from config import BOOKS

def query_seat_status(t,floor=None,room=False,start=None,end=None,people=4):
    if floor is not None and floor not in range(1,6): raise ValueError('楼层必须为1—5')
    if room:
        if not 4<=people<=8: return {'error':'讨论室仅允许4—8人'}
        a=datetime.fromisoformat(start) if start else t; b=datetime.fromisoformat(end) if end else a
        if a.date()!=t.date() or b.date()!=a.date() or b<a or not is_open(a) or b.hour>22 or (b.hour==22 and (b.minute or b.second)): return {'error':'仅支持模拟当日开放时段'}
        rs=rows('SELECT * FROM rooms'); bookings=rows('SELECT * FROM bookings'); out=[]
        for r in rs:
            if floor and r['floor']!=floor: continue
            conflicts=[x for x in bookings if x['room']==r['id'] and x['start']<=a.isoformat()<x['end'] or x['room']==r['id'] and x['start']<b.isoformat() and x['end']>a.isoformat()]
            out.append(dict(r,available=not conflicts,bookings=[x for x in bookings if x['room']==r['id']]))
        return {'rooms':out,'time':t.isoformat()}
    if start or end:
        a=datetime.fromisoformat(start) if start else t
        b=datetime.fromisoformat(end) if end else a
        if a.replace(second=0,microsecond=0)!=t.replace(second=0,microsecond=0) or b>a:
            return {'time':t.isoformat(),'error':'普通座位仅支持当前状态查询，未来空位无法确认','seats':[]}
    rs=rows('SELECT id,floor,status,away_until FROM seats'); rs=[r for r in rs if floor is None or r['floor']==floor]
    if not is_open(t): rs=[dict(r,status='closed') for r in rs]
    return {'time':t.isoformat(),'seats':rs}

def query_seat_attributes(floor=None,window=None,power=None,lamp=None,aisle=None,kind=None):
    rs=rows('SELECT id,floor,grp,num,kind,window,power,lamp,aisle FROM seats'); filters=locals().copy(); filters.pop('rs')
    return {'seats':[r for r in rs if all(v is None or (k=='power' and v=='any' and r[k]!='none') or r[k]==v for k,v in filters.items())]}

def query_library_info(t): return {'time':t.isoformat(),'open':is_open(t),'hours':'07:00—22:00','floors':BOOKS,'seats':694,'rooms':6,'room_rule':'4—8人，预约不得超过22:00','away_rule':'普通30分钟，11—13及17—19时段60分钟，超时释放','simulation':True}

def adjacent(a,b):
    if a['grp']!=b['grp'] or a['floor']!=b['floor']: return False
    i,j=sorted([a['num'],b['num']]); k=a['kind']
    return i!=j and (k in 'LRC' or (k=='A' and j-i==1) or (k=='B' and j-i==1 and i!=4))
