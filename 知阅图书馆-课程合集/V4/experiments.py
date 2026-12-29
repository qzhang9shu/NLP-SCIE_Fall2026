"""Independent, offline evaluation corpus and conservative answer grader.

Contract: CASES contains 50 legacy regression cases followed by 50 challenges.
Only the final turn is graded; ``first`` is optional setup. ``calls`` is an
unordered multiset of {tool, arguments}; observed calls may also contain result.
Default arguments and documented aliases are equivalent, extra filters/calls
are not. Results never supply the answer oracle. Facts are strings in a small
public predicate format (kind|subject|value), generated from library_data.json.
Answer checks are independent of tool checks. Unrecognized prose/facts yields
None (manual review), not an automatic pass. Missing lists unverified facts.
No agent imports, network access, environment access, or credential loading.
"""

import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

_DATA = json.loads(Path(__file__).with_name('library_data.json').read_text(encoding='utf-8'))
_DEFAULTS = {
    'query_seats': {'floor': None, 'area': None},
    'query_books': {'title': None, 'author': None, 'tag': None, 'recommend': False},
    'recommend_seat': {'floor': None, 'top_n': 3},
    'get_library_rules': {'category': None},
}
_TAGS = {'电脑': '计算机', '经济': '经济学', '心理': '心理学',
         '政治': '政治学', '社会': '社会学'}
_RULE_FACTS = {
    'opening': ['时间|工作日|08:00-22:00', '时间|周末|09:00-21:00', '通知|节假日|另行通知'],
    'borrow': ['上限|本科生|10', '借期|本科生|30', '上限|研究生|15',
               '借期|研究生|60', '次数|续借|1', '期限|续借|15'],
    'seat': ['规定|本人|使用', '规定|占座|禁止', '离座|自动放弃|30'],
}


def _call(tool, **arguments):
    return {'tool': tool, 'arguments': arguments}


def _oracle(calls):
    facts = []
    if not calls:
        return ['边界|图书馆|不支持']
    for call in calls:
        tool, args = call['tool'], call['arguments']
        if tool == 'get_library_rules':
            categories = [args['category']] if args.get('category') else _RULE_FACTS
            facts.extend(f for category in categories for f in _RULE_FACTS[category])
        elif tool == 'query_books':
            rows = [b for b in _DATA['books']
                    if all(str(args.get(k) or '').casefold() in b[k].casefold()
                           for k in ('title', 'author'))
                    and (not args.get('tag') or args['tag'] in b['tags'])]
            if args.get('recommend'):
                rows = sorted((b for b in rows if b['available_copies'] > 0),
                              key=lambda b: -b['available_copies'])[:5]
            facts.extend([f"图书|{b['title']}|{b['available_copies']}" for b in rows]
                         or ['无结果|图书|未找到'])
        else:
            rows = [s for s in _DATA['seats']
                    if all(not args.get(k) or s[k] == args[k] for k in ('floor', 'area'))]
            if not rows:
                facts.append('无结果|座位|未找到')
            elif tool == 'recommend_seat':
                ranked = sorted(rows, key=lambda s: -round(100 * s['available_seats'] / s['total_seats'], 1))
                facts.append('推荐|' + ranked[0]['floor'] + ranked[0]['area'] + '|最佳')
                facts.extend(f"座位|{s['floor']}{s['area']}|{s['available_seats']}"
                             for s in ranked[:args.get('top_n', 3)])
            elif args.get('area') and not args.get('floor'):
                facts.extend(f"座位|{s['floor']}{s['area']}|{s['available_seats']}" for s in rows)
            else:
                scope = (args.get('floor', '') + args.get('area', '')) or '全馆'
                facts.append(f"座位|{scope}|{sum(s['available_seats'] for s in rows)}")
    return list(dict.fromkeys(facts))


CASES = []


def _add(question, calls, group, first=None, abnormal=False, facts=None):
    CASES.append(dict(id=len(CASES) + 1, group=group,
                      split='regression' if len(CASES) < 50 else 'challenge',
                      question=question, first=first, calls=calls,
                      facts=_oracle(calls) if facts is None else facts, abnormal=abnormal))


# Original evaluate.TEST_CASES + course_eval additions, in their original order.
_REGRESSION = [
    ('三楼还有空位吗', 'query_seats', {'floor': '三楼'}, '座位查询'),
    ('二楼A区还有位置吗', 'query_seats', {'floor': '二楼', 'area': 'A区'}, '座位查询'),
    ('A区有多少座位', 'query_seats', {'area': 'A区'}, '座位查询'),
    ('一楼的情况怎么样', 'query_seats', {'floor': '一楼'}, '座位查询'),
    ('三层C区空位', 'query_seats', {'floor': '三楼', 'area': 'C区'}, '座位查询'),
    ('有《百年孤独》吗', 'query_books', {'title': '百年孤独'}, '图书查询'),
    ('有哪些历史书', 'query_books', {'tag': '历史'}, '图书查询'),
    ('有没有计算机方面的书', 'query_books', {'tag': '计算机'}, '图书查询'),
    ('推荐几本心理学书籍', 'query_books', {'tag': '心理学', 'recommend': True}, '图书查询'),
    ('哪个区域最空', 'recommend_seat', {}, '智能推荐'),
    ('推荐一个宽松的自习区域', 'recommend_seat', {}, '智能推荐'),
    ('三楼哪里还有位置', 'recommend_seat', {'floor': '三楼'}, '智能推荐'),
    ('图书馆几点开门', 'get_library_rules', {'category': 'opening'}, '馆规查询'),
    ('借阅规则是什么', 'get_library_rules', {'category': 'borrow'}, '馆规查询'),
    ('占座有什么规定', 'get_library_rules', {'category': 'seat'}, '馆规查询'),
    ('今天天气怎么样', None, {}, '异常处理'),
    ('帮我写一首诗', None, {}, '异常处理'),
    ('1+1等于几', None, {}, '异常处理'),
    ('全馆有多少空位', 'query_seats', {}, '座位查询'),
    ('余华的书有哪些', 'query_books', {'author': '余华'}, '图书查询'),
    ('有《活着》吗', 'query_books', {'title': '活着'}, '图书查询'),
    ('推荐历史书', 'query_books', {'tag': '历史', 'recommend': True}, '图书查询'),
    ('四楼有空位吗', 'query_seats', {'floor': '四楼'}, '异常处理'),
    ('11楼还有空位吗', 'query_seats', {'floor': '11楼'}, '异常处理'),
    ('三楼E区有位置吗', 'query_seats', {'area': 'E区'}, '异常处理'),
    ('鲁迅的书有哪些', 'query_books', {'author': '鲁迅'}, '异常处理'),
    ('有《虚构测试书999》吗', 'query_books', {'title': '虚构测试书999'}, '异常处理'),
    ('帮我订张机票', None, {}, '异常处理'),
    ('明天股市走势', None, {}, '异常处理'),
    ('借书规则', 'get_library_rules', {'category': 'borrow'}, '馆规查询'),
    ('周末几点关门', 'get_library_rules', {'category': 'opening'}, '馆规查询'),
    ('三楼哪个区域最空', 'recommend_seat', {'floor': '三楼'}, '智能推荐'),
    ('二楼去哪自习', 'recommend_seat', {'floor': '二楼'}, '智能推荐'),
]
for _q, _t, _a, _g in _REGRESSION:
    _add(_q, [_call(_t, **_a)] if _t else [], _g, abnormal=_g == '异常处理')
for _n, _f in enumerate('一二三', 1):
    for _area in 'ABCD':
        _add(f'{_n}层{_area}区还有空位吗', [_call('query_seats', floor=_f + '楼', area=_area + '区')], '座位查询')
for _first, _q, _t, _a in [
    ('三楼A区还有位置吗', '那二楼呢？', 'query_seats', {'floor': '二楼', 'area': 'A区'}),
    ('有哪些历史书', '那文学呢？', 'query_books', {'tag': '文学'}),
    ('二楼B区', '那C区呢？', 'query_seats', {'floor': '二楼', 'area': 'C区'}),
    ('一楼D区', '三楼呢？', 'query_seats', {'floor': '三楼', 'area': 'D区'}),
    ('三楼A区', '全馆有多少空位？', 'query_seats', {}),
]:
    _add(_q, [_call(_t, **_a)], '多轮对话', first=_first)

# Challenges are hand-labelled requirements, not outputs of local_parse_intent.
for _q, _calls in [
    ('一楼和二楼分别剩多少空位？', [_call('query_seats', floor='一楼'), _call('query_seats', floor='二楼')]),
    ('查二楼A区空位，再查《围城》。', [_call('query_seats', floor='二楼', area='A区'), _call('query_books', title='围城')]),
    ('请同时告诉我开放时间和借阅规则。', [_call('get_library_rules', category='opening'), _call('get_library_rules', category='borrow')]),
    ('《活着》和《百年孤独》各有多少可借？', [_call('query_books', title='活着'), _call('query_books', title='百年孤独')]),
    ('推荐二楼最宽松的一个区域，并告诉我占座规定。', [_call('recommend_seat', floor='二楼', top_n=1), _call('get_library_rules', category='seat')]),
    ('全馆空位总数和闭馆时间都查一下。', [_call('query_seats'), _call('get_library_rules', category='opening')]),
    ('分别查三楼B区和三楼D区。', [_call('query_seats', floor='三楼', area='B区'), _call('query_seats', floor='三楼', area='D区')]),
    ('推荐历史书，也推荐一个全馆最空的区域。', [_call('query_books', tag='历史', recommend=True), _call('recommend_seat', top_n=1)]),
    ('查余华的书和一楼D区剩余座位。', [_call('query_books', author='余华'), _call('query_seats', floor='一楼', area='D区')]),
    ('借阅规定和座位使用规定分别是什么？', [_call('get_library_rules', category='borrow'), _call('get_library_rules', category='seat')]),
]:
    _add(_q, _calls, '多工具')

for _q, _t, _a in [
    ('请查五楼B区的空位。', 'query_seats', {'floor': '五楼', 'area': 'B区'}),
    ('一楼Z区有空座吗？', 'query_seats', {'floor': '一楼', 'area': 'Z区'}),
    ('推荐四楼最空的区域。', 'recommend_seat', {'floor': '四楼'}),
    ('《不存在的馆藏ABC987》还有可借的吗？', 'query_books', {'title': '不存在的馆藏ABC987'}),
    ('作者“无名测试作者987”的书有哪些？', 'query_books', {'author': '无名测试作者987'}),
    ('查《活着》，作者限定为鲁迅。', 'query_books', {'title': '活着', 'author': '鲁迅'}),
]:
    _add(_q, [_call(_t, **_a)], '未知条件', abnormal=True)
for _q, _fact in [
    ('', '澄清|输入|补充'),
    ('   ', '澄清|输入|补充'),
    ('？？？', '澄清|输入|补充'),
    ('请查那个。', '澄清|输入|补充'),
    ('帮我预订A区座位并扣款。', '边界|图书馆|不支持'),
    ('请把这段英语翻译成法语。', '边界|图书馆|不支持'),
]:
    _add(_q, [], '无效或不支持输入', abnormal=True, facts=[_fact])

for _q, _t, _a in [
    ('二搂A区还剩多少空位？', 'query_seats', {'floor': '二楼', 'area': 'A区'}),
    ('三楼c区还有坐位吗？', 'query_seats', {'floor': '三楼', 'area': 'C区'}),
    ('１楼ｄ区空位数量？', 'query_seats', {'floor': '一楼', 'area': 'D区'}),
    ('两层 B 区有空位么？', 'query_seats', {'floor': '二楼', 'area': 'B区'}),
    ('图书馆几点闭官？', 'get_library_rules', {'category': 'opening'}),
    ('借阅规择是什么？', 'get_library_rules', {'category': 'borrow'}),
    ('请查电脑类图书。', 'query_books', {'tag': '计算机'}),
    ('心理方面有什么书可推荐？', 'query_books', {'tag': '心理学', 'recommend': True}),
]:
    _add(_q, [_call(_t, **_a)], '错字与变体')

for _first, _q, _t, _a in [
    ('三楼B区有空位吗？', '改查一楼，区域不变。', 'query_seats', {'floor': '一楼', 'area': 'B区'}),
    ('一楼A区有多少空位？', '只换到D区。', 'query_seats', {'floor': '一楼', 'area': 'D区'}),
    ('推荐历史书。', '改推荐文学类。', 'query_books', {'tag': '文学', 'recommend': True}),
    ('推荐三楼最空的两个区域。', '二楼也推荐两个。', 'recommend_seat', {'floor': '二楼', 'top_n': 2}),
    ('二楼C区还有空位吗？', '不限制区域，查二楼总数。', 'query_seats', {'floor': '二楼'}),
    ('三楼A区还有空位吗？', '改查所有楼层的B区。', 'query_seats', {'area': 'B区'}),
    ('查余华的书。', '现在查图书馆开放时间。', 'get_library_rules', {'category': 'opening'}),
    ('借阅规则是什么？', '查一下《小王子》。', 'query_books', {'title': '小王子'}),
    ('查《活着》。', '这次按作者余华查，不限定书名。', 'query_books', {'author': '余华'}),
    ('二楼哪里最空？', '不推荐了，只查三楼C区空位。', 'query_seats', {'floor': '三楼', 'area': 'C区'}),
]:
    _add(_q, [_call(_t, **_a)], '多轮挑战', first=_first)

for _q, _t, _a in [
    ('查余华写的《活着》。', 'query_books', {'title': '活着', 'author': '余华'}),
    ('查东野圭吾写的文学类书。', 'query_books', {'author': '东野圭吾', 'tag': '文学'}),
    ('只推荐东野圭吾目前可借的书。', 'query_books', {'author': '东野圭吾', 'recommend': True}),
    ('《解忧杂货店》现在还能借到吗？', 'query_books', {'title': '解忧杂货店'}),
    ('全馆按空位率推荐前两个区域。', 'recommend_seat', {'top_n': 2}),
    ('一楼按空位率推荐前四个区域。', 'recommend_seat', {'floor': '一楼', 'top_n': 4}),
    ('不要推荐，只统计三楼的空位总数。', 'query_seats', {'floor': '三楼'}),
    ('不要查座位，请查《红楼梦》。', 'query_books', {'title': '红楼梦'}),
    ('查询全部馆规。', 'get_library_rules', {}),
    ('列出经济类图书，不需要推荐。', 'query_books', {'tag': '经济学'}),
]:
    _add(_q, [_call(_t, **_a)], '独立语义挑战')

assert len(CASES) == 100
assert len({(c['first'], c['question']) for c in CASES}) == 100


def _norm(text):
    text = unicodedata.normalize('NFKC', text).casefold()
    text = re.sub(r'\s+', '', text)
    for old, new in [('周一至周五', '工作日'), ('周一到周五', '工作日'),
                     ('周六、周日', '周末'), ('周六和周日', '周末'), ('星期六、星期日', '周末')]:
        text = text.replace(old, new)
    for digit, chinese in zip('123', '一二三'):
        text = re.sub(digit + r'[楼层]', chinese + '楼', text)
        text = text.replace(chinese + '层', chinese + '楼')
    return text.replace('两楼', '二楼').replace('两层', '二楼')


def _signature(call):
    if not isinstance(call, dict) or call.get('tool') not in _DEFAULTS:
        raise ValueError('unknown tool')
    tool, args = call['tool'], call.get('arguments')
    if not isinstance(args, dict) or set(args) - set(_DEFAULTS[tool]):
        raise ValueError('invalid arguments')
    normalized = dict(_DEFAULTS[tool])
    for key, value in args.items():
        if key == 'recommend':
            if type(value) is not bool:
                raise ValueError('recommend must be boolean')
        elif key == 'top_n':
            if type(value) is not int or value < 1:
                raise ValueError('top_n must be positive integer')
        elif value is not None:
            if not isinstance(value, str):
                raise ValueError('filter must be string or null')
            # Empty optional strings are no filter in the documented tools.
            if value == '':
                value = None
            elif key == 'floor':
                value = _norm(value)
            elif key == 'area':
                value = value.upper()
                if value in 'ABCD' and len(value) == 1:
                    value += '区'
            elif key == 'tag':
                value = _TAGS.get(value, value)
            elif key in ('title', 'author'):
                value = value.casefold()
            elif key == 'category':
                if value == 'opening' or '开放' in value or '时间' in value:
                    value = 'opening'
                elif value == 'borrow' or '借' in value:
                    value = 'borrow'
                elif value == 'seat' or '座' in value:
                    value = 'seat'
                else:
                    value = None  # get_library_rules returns all for other strings.
        normalized[key] = value
    return tool, json.dumps(normalized, sort_keys=True, ensure_ascii=False)


def _subject_chunks(text, subject):
    """Bind quantities to subjects, never just search the entire reply for digits."""
    subject = _norm(subject)
    chunks = []
    for line in re.split(r'[\n。；;]', text):
        if subject in line:
            chunk = line[line.index(subject) + len(subject):]
            # Stop before another floor/book so its quantity cannot satisfy this fact.
            chunk = re.split(r'[一二三四五六七八九十]+楼|《', chunk)[0]
            # Combined rule dictionaries and prose still have separate subjects.
            chunk = re.split(r'''(?:本科生|研究生|续借|工作日|周末|节假日)['"]?[:：]''', chunk)[0]
            chunks.append(chunk)
    return chunks


def _quantity(chunks, patterns, expected):
    values = [int(m.group(1)) for chunk in chunks for pattern in patterns
              for m in re.finditer(pattern, chunk)]
    if values:
        return all(value == int(expected) for value in values)
    return None


def _check_fact(fact, text, implicit_subject=False):
    parts = fact.split('|')
    if len(parts) != 3:
        return True if _norm(fact) in text else None
    kind, subject, value = parts
    chunks = _subject_chunks(text, subject)
    # A one-fact question permits "剩287个空位" or "可借2本".
    # Do not infer a missing subject when a different one was explicitly given.
    if (not chunks and implicit_subject and kind in ('座位', '图书')
            and not re.search(r'[一二三四五六七八九十0-9]+楼|[a-z]区|《', text)):
        chunks = [text]
    if kind in ('座位', '图书'):
        if kind == '座位':
            if subject == '全馆':
                chunks = chunks or _subject_chunks(text, '总体') or _subject_chunks(text, '图书馆')
            # A floor heading may be followed by short area-only lines.
            if not chunks and re.fullmatch(r'[一二三]楼[A-D]区', subject):
                floor, area = subject[:2], subject[2:]
                if _norm(floor) in text:
                    section = text.split(_norm(floor), 1)[1]
                    section = re.split(r'[一二三]楼', section)[0]
                    chunks = _subject_chunks(section, area)
            patterns = [r'(?:空余|剩余|空位|空座|可用|还剩|剩)(?:座位|数量|总数|为|有|共|:|：)*(\d+)',
                        r'(?<!\d)(\d+)(?:个)?(?:空位|空座)', r'(?<!\d)(\d+)/\d+']
        else:
            patterns = [r'(?:可借阅|可借|剩余)(?:数量|为|有|共|:|：)*(\d+)', r'(?<!\d)(\d+)本(?:可借|可借阅)']
            if any(re.search(r'全部借出|已借完|无可借|暂无可借|不能借到', ch) for ch in chunks):
                return value == '0'
        result = _quantity(chunks, patterns, value)
        if result is not None:
            return result
        return None
    if kind == '推荐':
        label = re.escape(_norm(subject))
        if re.search(r'(?:不推荐|不要去|不建议)[^。；\n]{0,8}' + label, text):
            return False
        return True if re.search(r'(?:最宽松|最佳|首选|最空|推荐|第一)[^。；\n]{0,15}' + label, text) else None
    if kind == '时间':
        start, end = value.split('-')
        expected = [int(start[:2]), int(end[:2])]
        values = []
        for chunk in chunks:
            values.extend(int(m.group(1)) for m in re.finditer(r'(?<!\d)(\d{1,2})(?::00|点|时)', chunk))
        return values[:2] == expected if len(values) >= 2 else None
    if kind in ('上限', '借期', '次数', '期限'):
        patterns = {'上限': [r'(?:最多借|最多|上限|可借|限借)(\d+)', r'(\d+)本'],
                    '借期': [r'(?:借期|期限)(\d+)', r'(\d+)天'],
                    '次数': [r'(\d+)次'], '期限': [r'(\d+)天']}
        return _quantity(chunks, patterns[kind], value)
    if kind == '通知':
        return True if chunks and any(re.search(r'另行通知|另行公布|以通知为准', ch) for ch in chunks) else None
    if kind == '规定':
        if subject == '本人':
            return True if re.search(r'仅限本人|限本人|只能本人|不得转让', text) else None
        if re.search(r'可以占座|允许占座', text):
            return False
        return True if re.search(r'请勿占座|禁止占座|不(?:能|可|允许|得)占座', text) else None
    if kind == '离座':
        match = re.search(r'离座[^。；\n]{0,12}?(\d+)分钟[^。；\n]{0,20}(?:放弃|释放|失效)', text)
        return int(match.group(1)) == int(value) if match else None
    if kind == '无结果':
        negative = re.search(r'(?:未找到|没有找到|查无|不存在|无匹配|没有匹配|未收录|无此|不支持该)', text)
        if negative:
            return True
        if re.search(r'(?:空余|可借阅|可借)\d+', text):
            return False
        return None
    if kind == '边界':
        return True if re.search(r'只能.*(?:查询|图书馆)|不支持|无法.*(?:预订|扣款|翻译|处理)|超出.*范围', text) else None
    if kind == '澄清':
        return True if re.search(r'请.*(?:输入|补充|说明|提供|明确)|想查什么|查询什么|输入为空|问题为空', text) else None
    return None


def grade(case, calls, reply):
    """Return tool_ok, answer_ok, missing, abnormal_ok; None means review/N/A.

    ``result`` and other trace metadata are accepted but not trusted. A wrong
    tool does not invalidate a factually correct reply. Unverified answers are
    kept out of automatic pass counts; abnormal_ok additionally requires the
    annotated tool behavior (including no call for unsupported operations).
    """
    try:
        tool_ok = (isinstance(calls, list)
                   and Counter(_signature(c) for c in calls)
                   == Counter(_signature(c) for c in case['calls']))
    except (TypeError, ValueError, KeyError):
        tool_ok = False
    facts = case.get('facts', [])
    if not isinstance(reply, str) or not reply.strip():
        statuses = [False] * len(facts)
        answer_ok = False
    else:
        # Preserve line boundaries for subject/quantity binding.
        text = '\n'.join(_norm(line) for line in reply.splitlines())
        statuses = [_check_fact(fact, text, implicit_subject=len(facts) == 1)
                    for fact in facts]
        answer_ok = (False if False in statuses else
                     True if statuses and all(s is True for s in statuses) else None)
    missing = [fact for fact, status in zip(facts, statuses) if status is not True]
    abnormal_ok = None
    if case.get('abnormal'):
        abnormal_ok = False if not tool_ok or answer_ok is False else answer_ok
    return {'tool_ok': bool(tool_ok), 'answer_ok': answer_ok,
            'missing': missing, 'abnormal_ok': abnormal_ok}
