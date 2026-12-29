"""知阅 V4 · 本机三室动态模拟与课程实验。"""
import hashlib
import re
import sqlite3
from contextlib import closing
import json
import os
import secrets
import threading
import time
import webbrowser
from datetime import datetime
from flask import Flask, Response, jsonify, render_template, request, session, abort, stream_with_context
import catalog
import runtime_v3
import library_agent as core
import providers as profiles
from runtime_v3 import generate, models
from experiments import CASES, grade

import loans
from pathlib import Path

app = Flask(__name__)
app.register_blueprint(loans.bp)
app.register_blueprint(catalog.bp)
keyfile = Path(__file__).with_name('.session-key')
if not keyfile.exists():
    with keyfile.open('xb') as f:
        f.write(secrets.token_bytes(32))
app.config.update(SECRET_KEY=keyfile.read_bytes(), SESSION_COOKIE_NAME='zhiyue_collection_v4', SESSION_REFRESH_EACH_REQUEST=False,
                  SESSION_COOKIE_SAMESITE='Strict', MAX_CONTENT_LENGTH=32768)
app.json.ensure_ascii = False
lock = threading.Lock()
rooms = {}
variants = ('schema', 'role', 'fewshot', 'aliases', 'full')


@app.before_request
def guard():
    if request.host.split(':')[0] not in ('127.0.0.1', 'localhost'):
        abort(403)
    if request.method == 'POST' and (request.headers.get('Origin') != request.host_url.rstrip('/')
                                     or not isinstance(request.get_json(silent=True), dict)):
        abort(403)
    if not request.path.startswith('/static/'):
        if 'user' not in session:
            session.permanent = True
            session['user'] = secrets.token_hex(16)


@app.after_request
def privacy(response):
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"
    return response


@app.errorhandler(ValueError)
def bad_input(error):
    return jsonify(error=str(error)), 400


@app.errorhandler(OSError)
def storage_error(error):
    return jsonify(error='读取配置失败，请检查磁盘或 Windows 账户。'), 500


def provider(name):
    if name == 'local':
        return None
    if name not in ('deepseek', 'custom'):
        raise ValueError('服务商无效。')
    config = profiles.load()[name]
    if not config.get('version') or config['version'] != request.json.get('version'):
        raise ValueError('请先在 API 设置中确认并保存配置。')
    return config


def my_rooms():
    return rooms.setdefault(session['user'], {})


@app.get('/')
def home():
    return render_template('library.html')


@app.get('/admin')
def admin():
    return render_template('admin.html')


@app.get('/workspace')
def workspace():
    return render_template('index.html')


@app.post('/api/loans/prepare')
def prepare():
    return jsonify(loans.propose(session['user'],request.json.get('action'),request.json.get('title')))


import seat_actions
from seat_actions import FLOORS, ROOMS


def room_rows(counts, reserved=None, opened=None):
    reserved = [0]*12 if reserved is None else reserved
    opened = [True]*3 if opened is None else opened
    if (not isinstance(opened,list) or len(opened)!=3 or any(type(x) is not bool for x in opened)
            or any(not isinstance(v,list) or len(v)!=12 for v in (counts,reserved))
            or any(type(x) is not int or type(y) is not int or not 0 <= y <= x <= 6 for x,y in zip(counts,reserved))):
        raise ValueError('请提供三个房间的 12 个分区，且每区 0 ≤ 预留 ≤ 空椅 ≤ 6。')
    return [dict(floor=FLOORS[i//4],room=ROOMS[i//4],area='ABCD'[i%4]+'区',total_seats=6,
                 available_seats=n,seated=6-n,reserved_seats=reserved[i],open=opened[i//4],
                 selectable_seats=n-reserved[i] if opened[i//4] else 0) for i,n in enumerate(counts)]


def live_seats(counts=None, reserved=None, opened=None):
    # 工作台和模拟场景共享读者的最后一份有效快照，评测永远使用固定数据。
    with closing(sqlite3.connect(app.config.get('LOANS_DB_PATH', loans.DB_PATH))) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS room_state(owner TEXT PRIMARY KEY, counts TEXT NOT NULL)')
        if counts is not None:
            seats = room_rows(counts, reserved, opened)
            snapshot = dict(counts=counts, reserved=reserved, opened=opened)
            db.execute('INSERT OR REPLACE INTO room_state VALUES (?,?)', (session['user'], json.dumps(snapshot)))
            return seats
        row = db.execute('SELECT counts FROM room_state WHERE owner=?', (session['user'],)).fetchone()
        return room_rows(**json.loads(row[0])) if row else room_rows([6]*12)


@app.post('/api/seats')
def publish():
    return jsonify(seats=live_seats(request.json.get('vacancies', []),request.json.get('reserved'),request.json.get('opened')))


@app.get('/api/live')
@app.get('/api/start')
def start():
    import hashlib
    s = loans.snapshot(session['user'])
    data = dict(scope=hashlib.sha256(session['user'].encode()).hexdigest()[:24], seats=live_seats(),
                books=s['books'], loans=s['loans'], rooms=[r['view'] for r in list(my_rooms().values())])
    if request.path == '/api/start':
        saved = profiles.load()
        data['profiles'] = {k:dict(base=v['base'],model=v['model'],configured=bool(v['key']),version=v.get('version')) for k,v in saved.items()}
        if session.get('admin'):
            data['cases'] = [{k:c[k] for k in ('id','group','split','question','first')} for c in CASES]
    return jsonify(data)


@app.post('/api/config/<action>')
def configure(action):
    body = request.json.copy()
    name = body.get('mode')
    if name not in ('deepseek','custom'):
        raise ValueError('请选择在线接口。')
    if action == 'models':
        body['model'] = 'list'
    with lock:
        saved = profiles.load()
        config = profiles.profile(name,body,saved[name])
        if action == 'save':
            config['version'] = secrets.token_hex(12)
            saved[name] = config
            profiles.save(saved)
            return jsonify(ok=True)
    if action == 'models':
        return jsonify(models=models(config))
    if action == 'test':
        events = list(generate('请调用 query_seats 查询三楼所有区域空位并简短回答。', [], config))
        if not any(e['type']=='tool' and e['tool']=='query_seats' and e['result'].get('success')
                   and e['result'].get('queried_floor')=='三楼' for e in events):
            raise ValueError('接口已响应，但没有成功查询三楼。请确认模型支持工具调用。')
        return jsonify(message='连接及座位工具调用通过。')
    abort(404)


def stream(events):
    def encode():
        try:
            for event in events:
                yield 'data: ' + json.dumps(event,ensure_ascii=False) + '\n\n'
        except ValueError as exc:
            yield 'data: '+json.dumps(dict(type='error',message=str(exc)))+'\n\n'
        except Exception:
            yield 'data: '+json.dumps(dict(type='error',message='请求未完成，请检查模型兼容性和网络后重试。'))+'\n\n'
    return Response(stream_with_context(encode()),mimetype='text/event-stream')


@app.post('/api/chat')
def chat():
    body = request.json
    text = body.get('message')
    if not isinstance(text,str) or not 1 <= len(text.strip()) <= 500:
        raise ValueError('请输入 1–500 字。')
    mode = body.get('mode','local')
    config = provider(mode)
    version = config['version'] if config else None
    store = my_rooms()
    owner = session['user']
    # Query snapshots are read-only: delayed requests must never rewind the shared room.
    floor_index = body.get('floorIndex',2)
    if type(floor_index) is not int or floor_index not in range(3):
        raise ValueError('无效房间。')
    seats = (room_rows(body['vacancies'],body.get('reserved'),body.get('opened'))
             if 'vacancies' in body else live_seats())
    command = seat_actions.seat_command(text,floor_index,seats)
    if body.get('room') is not None and not isinstance(body['room'],str):
        raise ValueError('会话编号无效。')
    rid = body.get('room') or secrets.token_hex(10)
    room = store.get(rid)
    if body.get('room') and not room:
        raise ValueError('会话已失效，请新建对话。')
    if not room:
        view = dict(id=rid,mode=mode,version=version,model=config['model'] if config else None,turns=[])
        room = dict(view=view,history=[],busy=threading.Lock())
    view = room['view']
    if (mode,version) != (view['mode'],view['version']):
        raise ValueError('接口配置发生变化，请新建对话，原记录仍可查看。')

    def events():
        if not room['busy'].acquire(False):
            raise ValueError('上一条消息仍在处理。')
        seat_token = core.current_seats.set(seats)
        floor_token = core.active_floor.set(floor_index)
        try:
            started = time.perf_counter()
            turn = dict(question=text,time=datetime.now().isoformat(timespec='seconds'),answer='',trace=[])
            history = room['history'].copy()
            if command is not None:
                turn['seat_action'] = command[0]
                replies = seat_actions.dispatch(command, history)
            else:
                replies = generate(text,history,config,owner=owner)
            for event in replies:
                kind = event['type']
                if kind == 'done':
                    turn.update(tokens=event.get('tokens'),ms=round((time.perf_counter()-started)*1000))
                    turn['suggestions'] = (['这个房间还有多少空位？','推荐几本适合自习时看的书']
                                           if command else runtime_v3.suggestions(text,turn['answer'],turn['trace']))
                    room['history'] = event['history']
                    view['turns'].append(turn)
                    store[rid] = room
                    yield dict(type='done',room=rid,turn=turn)
                    return
                if kind == 'reset':
                    turn['answer'] = ''
                if kind == 'delta':
                    turn['answer'] += event['text']
                else:
                    event['ms'] = round((time.perf_counter()-started)*1000)
                    turn['trace'].append(event)
                yield event
            raise ValueError('回答中断。')
        finally:
            core.active_floor.reset(floor_token)
            core.current_seats.reset(seat_token)
            room['busy'].release()
    return stream(events())


@app.post('/api/delete')
def delete():
    my_rooms().pop(request.json.get('room'),None)
    return jsonify(ok=True)


@app.post('/api/evaluate')
def evaluate():
    catalog.require_admin()
    body = request.json
    mode = body.get('mode','local')
    variant = body.get('variant','full')
    config = provider(mode)
    if config and body.get('confirm') is not True:
        raise ValueError('在线评测可能计费，请先确认。')
    selected = [c for c in CASES if c['id'] in body.get('ids',[])]
    if variant not in variants or not selected:
        raise ValueError('请选择测试用例和提示词方案。')

    def events():
        for case in selected:
            yield dict(type='begin',id=case['id'])
            history, tokens, calls, reply = [],0,[],''
            started = time.perf_counter()
            questions = ([case['first']] if case['first'] else []) + [case['question']]
            for question in questions:
                calls, reply = [],''
                if not question.strip() or len(question) > 500:
                    reply = '请输入 1–500 字。'
                    continue
                for e in generate(question,history,config,variant):
                    if e['type']=='reset':
                        reply = ''
                    elif e['type']=='tool':
                        calls.append(e)
                    elif e['type']=='delta':
                        reply += e['text']
                    elif e['type']=='done':
                        history = e['history']
                        tokens = tokens + e['tokens'] if tokens is not None and e.get('tokens') is not None else None
            scores = grade(case,calls,reply)
            yield dict(type='score',case=case,calls=calls,reply=reply,scores=scores,tokens=tokens,
                       ms=round((time.perf_counter()-started)*1000))
        yield dict(type='done')
    return stream(events())


if __name__ == '__main__':
    port = int(os.getenv('LIBRARY_PORT','5044'))
    if os.getenv('OPEN_LIBRARY') == '1':
        threading.Timer(1,webbrowser.open,args=(f'http://127.0.0.1:{port}',)).start()
    app.run(host='127.0.0.1',port=port,debug=False)
