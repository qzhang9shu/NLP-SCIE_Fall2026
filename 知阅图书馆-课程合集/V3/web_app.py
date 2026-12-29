"""知阅 V3 · 本机单用户课程演示。"""
import json
import os
import secrets
import threading
import time
import webbrowser
from datetime import datetime
from flask import Flask, Response, jsonify, render_template, request, session, abort
import library_agent as core
import providers as profiles
from runtime_v3 import generate, models
from experiments import CASES, grade

app = Flask(__name__)
app.config.update(SECRET_KEY=secrets.token_hex(32), SESSION_COOKIE_NAME='zhiyue_collection_v3',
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
        session.setdefault('user', secrets.token_hex(16))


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
    return render_template('index.html')


@app.get('/scene')
def scene():
    return render_template('scene.html')


@app.get('/api/start')
def start():
    saved = profiles.load()
    public = {k:dict(base=v['base'], model=v['model'], configured=bool(v['key']), version=v.get('version'))
              for k,v in saved.items()}
    return jsonify(profiles=public, seats=core.seats_data, books=core.books_data,
                   cases=[{k:c[k] for k in ('id','group','split','question','first')} for c in CASES],
                   rooms=[r['view'] for r in list(my_rooms().values())])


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
    return Response(encode(),mimetype='text/event-stream')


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
        try:
            started = time.perf_counter()
            turn = dict(question=text,time=datetime.now().isoformat(timespec='seconds'),answer='',trace=[])
            for event in generate(text,room['history'].copy(),config):
                kind = event['type']
                if kind == 'done':
                    turn.update(tokens=event.get('tokens'),ms=round((time.perf_counter()-started)*1000))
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
            room['busy'].release()
    return stream(events())


@app.post('/api/delete')
def delete():
    my_rooms().pop(request.json.get('room'),None)
    return jsonify(ok=True)


@app.post('/api/evaluate')
def evaluate():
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
    port = int(os.getenv('LIBRARY_PORT','5033'))
    if os.getenv('OPEN_LIBRARY') == '1':
        threading.Timer(1,webbrowser.open,args=(f'http://127.0.0.1:{port}',)).start()
    app.run(host='127.0.0.1',port=port,debug=False)
