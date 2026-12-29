"""本机 Web 版配置；密钥使用当前 Windows 用户的 DPAPI 加密。"""
import ctypes as ct
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import requests
import library_agent as core

STORE = Path(__file__).with_name('.web-profiles.dat')
OFFICIAL = 'https://api.deepseek.com/v1'
LABELS = {'local': '离线规则模式', 'deepseek': 'DeepSeek 官方', 'custom': '自定义接口'}


class Blob(ct.Structure):
    _fields_ = [('size', ct.c_uint32), ('data', ct.c_void_p)]


def protect(data, decrypt=False):
    buf = ct.create_string_buffer(data)
    source = Blob(len(data), ct.addressof(buf))
    dest = Blob()
    api = ct.windll.crypt32
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not fn(ct.byref(source), None, None, None, None, 1, ct.byref(dest)):
        raise OSError('DPAPI')
    try:
        return ct.string_at(dest.data, dest.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(dest.data))


def load():
    if STORE.exists():
        return json.loads(protect(STORE.read_bytes(), True))
    key = core.API_KEY or ''
    return {'deepseek': {'base': OFFICIAL, 'model': core.MODEL, 'key': key if key.isascii() else ''},
            'custom': {'base': '', 'model': '', 'key': ''}}


def save(profiles):
    temp = STORE.with_suffix('.tmp')
    temp.write_bytes(protect(json.dumps(profiles).encode()))
    os.replace(temp, STORE)


def profile(name, body, saved):
    base = OFFICIAL if name == 'deepseek' else body.get('base', '')
    model, key = body.get('model'), body.get('key', '')
    if not all(isinstance(x, str) for x in (base, model, key)):
        raise ValueError('请填写地址和模型名称。')
    base = base.strip().rstrip('/').removesuffix('/chat/completions').rstrip('/')
    try:
        url = urlsplit(base)
        valid = (url.scheme == 'https' and url.hostname and url.port != 0 and not url.username
                 and '@' not in url.netloc and not url.query and not url.fragment and '\\' not in base
                 and not any(c.isspace() for c in base))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError('请使用可信的 HTTPS Base URL，不含账号、参数或片段。')
    if not model.strip():
        raise ValueError('请输入服务商提供的模型 ID。')
    key = key.strip() or (saved['key'] if base == saved['base'] else '')
    if not key or not all(33 <= ord(c) <= 126 for c in key):
        raise ValueError('请填写有效的 API Key。更改地址后需要重新输入。')
    return {'base': base, 'model': model.strip(), 'key': key}


class WebAgent(core.LibraryAgent):
    def __init__(self, config):
        super().__init__()
        self.config = config
        self.tokens = 0

    def call_deepseek(self, tools_to_use=None):
        payload = {'model': self.config['model'], 'messages': self.messages, 'stream': False}
        if tools_to_use:
            payload.update(tools=tools_to_use, tool_choice='auto')
        try:
            r = requests.post(self.config['base'] + '/chat/completions', json=payload,
                              headers={'Authorization': 'Bearer ' + self.config['key']},
                              timeout=(8, 60), allow_redirects=False)
        except requests.Timeout:
            raise ValueError('连接或响应超时，请稍后重试。') from None
        except requests.RequestException:
            raise ValueError('无法连接，请检查网络、证书和接口地址。') from None
        if r.status_code != 200:
            reason = {400: '检查模型和工具调用支持', 401: '密钥无效', 402: '余额不足',
                      403: '没有访问权限', 404: '检查地址或模型 ID', 429: '请求过多或额度不足'}
            raise ValueError(f'HTTP {r.status_code}：' + reason.get(r.status_code, '请检查服务商状态和地址'))
        try:
            data = r.json()
            msg = data['choices'][0]['message']
            if not msg.get('tool_calls') and not msg.get('content'):
                raise ValueError
            count = (data.get('usage') or {}).get('total_tokens')
            self.tokens = self.tokens + count if self.tokens is not None and type(count) is int else None
            return data
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ValueError('响应不符合 Chat Completions 格式，请检查接口和模型。') from None
