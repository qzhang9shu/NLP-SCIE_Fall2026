from datetime import datetime
from library_layout import layout
from database import init,rows
from simulation import reset,change,tick
from database import connect
from tools import query_seat_status,query_seat_attributes

def test_layout():
    r=layout(); assert len(r)==694; assert len({x[0] for x in r})==694
    assert [sum(x[1]==f for x in r) for f in range(1,6)]==[20,167,167,167,173]
def test_status():
    init(); t=datetime(2026,12,9,7); reset(t)
    with connect() as c: change(c,'F1-L01-01','away',t)
    assert next(r for r in query_seat_status(t)['seats'] if r['id']=='F1-L01-01')['status']=='away'
    assert all(r['status']=='closed' for r in query_seat_status(t.replace(hour=22))['seats'])
def test_attributes():
    init(); assert len(query_seat_attributes(power='independent')['seats'])==488
