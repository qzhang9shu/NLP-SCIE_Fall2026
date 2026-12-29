"""301: physical empty chairs, walking reservations, read-only chat snapshots."""
import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import web_app


class SeatSync(unittest.TestCase):
    def test_seats_during_walk_and_after_arrival(self):
        app = web_app.app
        with TemporaryDirectory(dir=Path(__file__).parent) as tmp, patch.dict(app.config, LOANS_DB_PATH=str(Path(tmp)/'demo.db')):
            client = app.test_client()
            def post(path, **data):
                return client.post('/api/'+path, json=data, headers={'Origin':'http://localhost'})
            def ask(question, **snapshot):
                events = post('chat', message=question, mode='local', **snapshot).get_data(as_text=True)
                return next(e['result'] for line in events.splitlines() if line.startswith('data: ')
                            if (e:=json.loads(line[6:]))['type']=='tool')
            walking = dict(vacancies=[6]*8+[4,3,2,1], reserved=[0]*8+[2,0,0,0])
            row = post('seats', **walking).json['seats'][8]
            self.assertEqual((row['seated'],row['available_seats'],row['selectable_seats']),(2,4,2))
            self.assertEqual(ask('哪个区域最空')['recommendation']['area'],'B区')
            post('seats', vacancies=[6]*8+[3,3,2,1], reserved=[0]*8+[1,0,0,0])
            self.assertEqual(ask('三楼A区空位',**walking)['data'][0]['available_seats'],4)
            self.assertEqual(ask('三楼A区空位')['data'][0]['available_seats'],3)
            self.assertEqual(post('seats',vacancies=[0]*12,reserved=[1]*12).status_code,400)
            post('seats',vacancies=[6]*12,opened=[True,True,False])
            self.assertFalse(ask('哪个区域最空')['success'])
