"""无需联网、无需密钥，使用实际 SDK 和内存 HTTP 响应。"""
import json
import unittest
from unittest.mock import patch
import httpx
from runtime_v3 import generate, models, _execute, _prompt, VARIANTS
from web_app import app


class TestAgent(unittest.TestCase):
    def test_sdk(self):
        config = dict(base='https://example.invalid/v1', key='mock-only', model='test')
        requests = []
        def response(request):
            if request.method == 'GET':
                return httpx.Response(200, json={'object':'list','data':[{'id':'test','object':'model'}]})
            data = json.loads(request.content)
            requests.append(data)
            if len(requests) == 1:
                tool = dict(index=0,id='call1',type='function',function=dict(name='query_seats',arguments=json.dumps({'floor':'三楼'})))
                delta, reason = {'tool_calls':[tool]},'tool_calls'
            else:
                delta, reason = {'content':'三楼空余287个'},'stop'
            part = dict(id='1',model='test',created=1,object='chat.completion.chunk',choices=[dict(index=0,delta=delta,finish_reason=reason)],usage=dict(total_tokens=13,prompt_tokens=10,completion_tokens=3))
            return httpx.Response(200,headers={'content-type':'text/event-stream'},text='data: '+json.dumps(part)+'\n\ndata: [DONE]\n\n')
        with patch.object(httpx.HTTPTransport, 'handle_request', lambda self, request: response(request)):
            self.assertEqual(models(config),['test'])
            events = list(generate('三楼空位',[],config))
        self.assertEqual(len(requests),2)
        self.assertEqual(requests[1]['messages'][-1]['tool_call_id'],'call1')
        self.assertEqual(events[-1]['tokens'],26)
        self.assertEqual(events[-2]['text'],'三楼空余287个')
        self.assertNotIn('mock-only',str(events))

    def test_rules(self):
        self.assertEqual(len(set(map(_prompt,VARIANTS))),5)
        self.assertFalse(_execute('recommend_seat',{'top_n':-1})['success'])
        self.assertFalse(_execute('query_books',{'other':'x'})['success'])
        self.assertIn('百年孤独',list(generate('百年孤单',[]))[-2]['text'])
        tools = [e['tool'] for e in generate('三楼哪里人少，顺便推荐几本历史书',[]) if e['type']=='tool']
        self.assertEqual(tools,['recommend_seat','query_books'])

    def test_web(self):
        a,b = app.test_client(),app.test_client()
        self.assertEqual(a.post('/api/chat',json={'message':'test'}).status_code,403)
        headers={'Origin':'http://localhost'}
        a.post('/api/chat',json={'message':'三楼空位'},headers=headers).get_data()
        self.assertEqual(len(a.get('/api/start').json['rooms']),1)
        self.assertEqual(b.get('/api/start').json['rooms'],[])
        self.assertNotIn('cases',a.get('/api/start').json)
        self.assertEqual(a.post('/api/evaluate',json={'mode':'custom','ids':[1]},headers=headers).status_code,403)


if __name__ == '__main__':
    unittest.main()
