"""课题二：通过 Flask 测试客户端执行离线问答，不连接模型、不读取在线会话。"""
import json
import re
from pathlib import Path
from evaluate import TEST_CASES, CONTEXT_TESTS

DATA = json.loads(Path(__file__).with_name('library_data.json').read_text(encoding='utf8'))
CASES = TEST_CASES + [
    ('全馆有多少空位', 'query_seats', {}, '座位查询'),
    ('余华的书有哪些', 'query_books', {'author':'余华'}, '图书查询'),
    ('有《活着》吗', 'query_books', {'title':'活着'}, '图书查询'),
    ('推荐历史书', 'query_books', {'tag':'历史','recommend':True}, '图书查询'),
    ('四楼有空位吗', 'query_seats', {'floor':'四楼'}, '异常处理'),
    ('11楼还有空位吗', 'query_seats', {'floor':'11楼'}, '异常处理'),
    ('三楼E区有位置吗', 'query_seats', {'area':'E区'}, '异常处理'),
    ('鲁迅的书有哪些', 'query_books', {'author':'鲁迅'}, '异常处理'),
    ('有《虚构测试书999》吗', 'query_books', {'title':'虚构测试书999'}, '异常处理'),
    ('帮我订张机票', None, {}, '异常处理'),
    ('明天股市走势', None, {}, '异常处理'),
    ('借书规则', 'get_library_rules', {'category':'borrow'}, '馆规查询'),
    ('周末几点关门', 'get_library_rules', {'category':'opening'}, '馆规查询'),
    ('三楼哪个区域最空', 'recommend_seat', {'floor':'三楼'}, '智能推荐'),
    ('二楼去哪自习', 'recommend_seat', {'floor':'二楼'}, '智能推荐'),
] + [(f'{n}层{a}区还有空位吗', 'query_seats', {'floor':f+'楼','area':a+'区'}, '座位查询')
     for n,f in enumerate('一二三',1) for a in 'ABCD']
FOLLOW = CONTEXT_TESTS + [
    ('二楼B区', '那C区呢？', 'query_seats', {'floor':'二楼','area':'C区'}),
    ('一楼D区', '三楼呢？', 'query_seats', {'floor':'三楼','area':'D区'}),
    ('三楼A区', '全馆有多少空位？', 'query_seats', {}),
]
RULES = {'opening':['周一至周五：08:00 - 22:00','周六、周日：09:00 - 21:00','节假日：另行通知'],
         'borrow':['本科生：最多借 10 本，借期 30 天','研究生：最多借 15 本，借期 60 天','续借：可续借 1 次，续期 15 天'],
         'seat':['座位仅限本人使用','请勿占座','离座超过 30 分钟视为自动放弃']}


def facts(tool, args):
    # 独立从原始数据生成核对点，不从被测接口的返回值生成答案。
    if not tool:
        return ['抱歉','只能','图书馆']
    if tool == 'get_library_rules':
        return RULES[args['category']]
    if tool == 'query_books':
        rows = [b for b in DATA['books'] if args.get('title','') in b['title']
                and args.get('author','') in b['author'] and (not args.get('tag') or args['tag'] in b['tags'])]
        if args.get('recommend'):
            rows = sorted([b for b in rows if b['available_copies']], key=lambda b:-b['available_copies'])[:5]
        if not rows:
            return ['未找到匹配的图书','换个关键词']
        expected = [] if args.get('recommend') else [f'找到 {len(rows)} 本相关图书']
        for b in rows:
            n = b['available_copies']
            status = f'可借阅 {n} 本' if n else '目前全部借出'
            expected.append(f"《{b['title']}》—— 作者：{b['author']} | {status}")
        return expected
    rows = [s for s in DATA['seats'] if all(s[k] == v for k,v in args.items())]
    if not rows:
        return ['未找到匹配的座位','一楼、二楼或三楼','A区、B区、C区、D区']
    if tool == 'recommend_seat':
        top = sorted(rows,key=lambda s:-s['available_seats']/s['total_seats'])[:3]
        return ['最宽松：'+top[0]['floor']+top[0]['area']] + [
            f"{s['floor']}{s['area']}：空余 {s['available_seats']}/{s['total_seats']} 个（空位率 {100*s['available_seats']/s['total_seats']:.1f}%）" for s in top]
    n = sum(s['available_seats'] for s in rows)
    total = sum(s['total_seats'] for s in rows)
    if len(rows) == 1:
        return [f"{args['floor']}{args['area']}共有 {total} 个座位，目前空余 {n} 个，已占用 {total-n} 个"]
    summary = [] if 'area' in args else [f"{args['floor']}共有 {total} 个座位，目前空余 {n} 个" if args else f'共 {total} 个座位，空余 {n} 个']
    for s in rows:
        label = ('' if 'floor' in args else s['floor']) + s['area']
        summary.append(label+'：'+('空余 ' if args else '')+f"{s['available_seats']}/{s['total_seats']}")
    return summary


def run(app):
    cases = [(None,*case) for case in CASES] + [(*case,'多轮对话') for case in FOLLOW]
    results = []
    for first, question, tool, args, group in cases:
        client = app.test_client()
        def ask(q):
            return client.post('/api/chat', json={'message':q,'mode':'local'}, headers={'Origin':'http://localhost'}).get_json() or {}
        try:
            if first:
                ask(first)
            data = ask(question)
        finally:
            client.post('/api/clear',headers={'Origin':'http://localhost'})
        calls = data.get('tool_calls', [])
        actual = [(c['tool'], c['arguments']) for c in calls]
        correct = actual == ([(tool,args)] if tool else [])
        reply = data.get('reply','')
        missing = [f for f in facts(tool,args) if f not in reply]
        answer = bool(data.get('ok') and not missing)
        results.append(dict(group=group,first=first,question=question,expected=tool,args=args,actual=actual,
                            tool_ok=correct,answer_ok=answer,missing=missing,reply=reply,ms=data.get('elapsed_ms')))
    def score(rows, fields):
        return {'passed':sum(all(r[f] for f in fields) for r in rows),'total':len(rows)}
    scores = {'工具与参数准确率':score([r for r in results if r['expected']],['tool_ok']),
              '任务完成率（回答核对点）':score([r for r in results if r['group']!='异常处理'],['answer_ok']),
              '异常处理通过率':score([r for r in results if r['group']=='异常处理'],['tool_ok','answer_ok']),
              '多轮追问通过率':score([r for r in results if r['first']],['tool_ok','answer_ok'])}
    return dict(mode='local',scores=scores,results=results)


if __name__ == '__main__':
    from web_app import app
    report = run(app)
    print(report['scores'])
    for r in report['results']:
        if not (r['answer_ok'] and r['tool_ok']):
            print(r['question'], r['actual'], r['missing'][:2])
