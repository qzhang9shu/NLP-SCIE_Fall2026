"""Only explicit seat commands cause movement. The scene makes the final reservation."""
import re
import unicodedata

ROOMS = ('101','201','301')
FLOORS = ('一楼','二楼','三楼')


def seat_command(text, current, rows):
    t = re.sub(r'\s+', '', unicodedata.normalize('NFKC',text))
    if '《' in t or not re.search(r'坐下|就坐|落座|入座|找座阅读|选座|找(?:一?个|个)?(?:空闲的?|空)?(?:位置|座位)|起身|离座|释放座位|站起来|换座', t):
        return None
    if re.search(r'规定|规则|多久|超过|如何|怎么|为什么|几分钟|什么时候|还有|多少|是否|能否|[吗?]',t):
        return None
    if re.search(r'不要|不想|别|取消|不用|暂不|不能|不去|不坐|不选|先不|不需要|无需|如果|假如',t):
        return None, '没有移动或释放座位。需要时请明确告诉我要去哪个区。'
    if re.search(r'借|还书|推荐.*书|计划',t):
        return None, '请把选座和图书操作分开提出，本轮没有变更座位或借阅。'
    if re.search('起身|离座|释放座位|站起来',t):
        return dict(action='stand',index=current,area=None), '已发出起身指令，请以场景里的座位状态为准。'
    floors = re.findall(r'(\d+|[零一二三四五六七八九十两]+)[层楼]|(?<!\d)(\d{3})(?!\d)', t)
    indices = set()
    for floor, number in floors:
        if number in ROOMS:
            indices.add(ROOMS.index(number))
        elif floor in ('1','2','3','一','二','两','三'):
            indices.add('一二三123'.index(floor.replace('两','二'))%3)
        else:
            return None, '只开放 101、201、301 三个阅览室，请指定其中一间。'
    areas = set(re.findall(r'([A-Z])区', t.upper()))
    if len(indices)>1 or len(areas)>1 or areas-set('ABCD') or re.search(r'\d+区|[A-D]-?\d+号?',t.upper()):
        return None, '请只选一间阅览室和一个分区（A 到 D），精确座号请在场景内点击空椅。'
    index = next(iter(indices),current)
    candidates = rows[index*4:index*4+4]
    if not candidates[0]['open']:
        return None, f'{ROOMS[index]} 室已闭馆，暂时无法入座。'
    if areas:
        candidates = [row for row in candidates if row['area'][0] in areas]
    best = max(candidates,key=lambda row:row['selectable_seats'])
    if not best['selectable_seats']:
        return None, f"{ROOMS[index]} 室{best['area'] if areas else ''}没有可选座位，请换个区域或稍后再试。"
    return dict(action='seat',index=index,area=best['area'][0]), f"已请求前往 {ROOMS[index]} 室{best['area']}。场景会重新核对空椅，显示“阅读中”才表示已坐下。"


def dispatch(command, history):
    action, answer = command
    yield {'type':'stage','label':'本地座位指令 · 核对分区与可选座位'}
    yield {'type':'tool','tool':'seat_request','arguments':action or {},
           'result':{'success':bool(action),'message':answer,'pending_scene':bool(action)}}
    yield {'type':'delta','text':answer}
    yield {'type':'done','history':history,'tokens':0}
