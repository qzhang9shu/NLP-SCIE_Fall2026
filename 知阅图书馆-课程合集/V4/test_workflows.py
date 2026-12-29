"""Black-box flow tests: same JSON and SSE interfaces as the browser, no network."""
import json
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from web_app import app


class Workflows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        guard = patch.dict(app.config, LOANS_DB_PATH=str(Path(tmp.name)/'reader.db'))
        guard.start()
        self.addCleanup(guard.stop)
        self.user = app.test_client()
        self.room = None

    def post(self, path, **data):
        return self.user.post('/api/'+path, json=data, headers={'Origin':'http://localhost'})

    def ask(self, text, floor=2):
        result = self.post('chat',message=text,mode='local',room=self.room,floorIndex=floor)
        events = [json.loads(line[6:]) for line in result.text.splitlines() if line.startswith('data: ')]
        self.assertEqual(events[-1]['type'],'done',events[-1])
        self.room = events[-1]['room']
        turn = events[-1]['turn']
        self.assertTrue(turn['answer'] and turn['suggestions'])
        self.assertNotIn('\\n',turn['answer'])
        return turn

    def test_redo_inventory_and_checkout(self):
        self.assertIn('可借阅 2 本',self.ask('有《百年孤独》吗')['answer'])
        for q, action in [('帮我借一本','borrow'),('续借《百年孤独》','renew'),('还《百年孤独》','return')]:
            turn = self.ask(q)
            proposal = next(e['result']['proposal'] for e in turn['trace'] if e.get('tool'))
            self.assertEqual(proposal['action'], action)
            before = self.user.get('/api/loans').json
            self.assertEqual(len(before['loans']),int(action!='borrow'))
            confirmed = self.post('loans/confirm',token=proposal['token'])
            self.assertEqual(confirmed.status_code,200)
            self.assertEqual(self.post('loans/confirm',token=proposal['token']).status_code,400)
            if action=='borrow':
                self.assertIn('百年孤独',self.ask('我的借阅')['answer'])
                self.assertIn('可借阅 1 本',self.ask('有《百年孤独》吗')['answer'])
            elif action=='renew':
                self.assertIn('已续借',self.ask('我的借阅')['answer'])
                self.assertIn('一次',self.ask('再续借《百年孤独》')['answer'])
        self.assertIn('可借阅 2 本',self.ask('有《百年孤独》吗')['answer'])

    def test_room_scope_and_seat(self):
        rows=self.post('seats',vacancies=[1]*4+[3]*4+[5]*4,reserved=[1]*4+[0]*8,opened=[True,True,False]).json['seats']
        self.assertEqual(len(rows),12)
        for index,n in enumerate((4,12,20)):
            self.assertIn(f'空椅 {n} 把',self.ask('还有空位吗',index)['answer'])
        self.assertIn('72 席',self.ask('全馆空位')['answer'])
        self.assertIn('12 把',self.ask('201室还有空位吗')['answer'])
        self.assertIn('12 把',self.ask('那现在呢？')['answer'])
        for q in ['去101室A区坐下','去301室坐下','不要入座','去401室坐下','去201室Z区坐下','可以入座吗？']:
            self.assertFalse(self.ask(q).get('seat_action'),q)
        self.assertEqual(self.ask('去201室B区坐下')['seat_action']['area'],'B')
        self.assertEqual(self.ask('起身')['seat_action']['action'],'stand')

    def test_new_titles_and_interleaved_status(self):
        self.assertEqual(self.post('evaluate',ids=[1]).status_code,403)
        self.assertEqual(self.post('admin/setup',password=secrets.token_hex(16)).status_code,200)
        title='古籍整理入门'
        self.assertEqual(self.post('admin/books',title=title,author='测试作者',tags=['历史'],total_copies=1).status_code,200)
        self.assertIn('可借阅 1 本',self.ask(f'有《{title}》吗')['answer'])
        p=self.post('loans/prepare',action='borrow',title=title).json
        for status in ['damaged','repair','reference','normal']:
            self.assertEqual(self.post('admin/status',title=title,status=status,note='测试登记').status_code,200)
            book=next(b for b in self.user.get('/api/live').json['books'] if b['title']==title)
            self.assertEqual(book['available_copies'],int(status=='normal'))
            if status!='normal':
                self.assertEqual(self.post('loans/confirm',token=p['token']).status_code,400)
                self.assertIn(book['status_label'],self.ask(f'有《{title}》吗')['answer'])
                self.assertNotIn(title,self.ask('推荐几本历史书')['answer'])
        self.post('admin/logout')
        self.assertEqual(self.post('admin/status',title=title,status='repair').status_code,403)

    def test_student(self):
        r=self.ask('推荐几本关于编程的书')
        self.assertIn('Python',r['answer'])
        self.assertIn('例子',r['answer'])
        t=self.ask('借第一本');self.assertIn('Python',t['answer'])
        for q in ['先不要借《百年孤独》','可以借《围城》吗','还有空位吗','我不想还《围城》']:
            self.assertNotIn('proposal',str(self.ask(q)['trace']))
        t=self.ask('我想学Python，制定一个两周学习计划，每天半小时')
        self.assertIn('第 14 天',t['answer']);self.assertIn('30 分钟',t['answer'])
        self.assertIn('复述',t['answer']);self.assertIn('自测',t['answer'])
        self.assertIn('每天 20 分钟',self.ask('改为每天20分钟')['answer'])
        self.assertIn('3 天计划',self.ask('调整为三天')['answer'])
        self.assertIn('分钟',self.ask('制定7天历史阅读计划，每天0分钟')['answer'])
