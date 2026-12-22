import json
import re
from datetime import datetime
from itertools import combinations
from ai_service import client, model
from prompts import SYSTEM
from tools import query_seat_status, query_seat_attributes, query_library_info, adjacent

def schema(name, desc, props):
    return {'type':'function','function':{'name':name,'description':desc,'parameters':{'type':'object','properties':props,'additionalProperties':False}}}
I={'type':'integer'}; B={'type':'boolean'}; S={'type':'string'}
TOOLS=[schema('query_seat_status','动态状态；普通座位仅当前，讨论室可查当日预约；count为相邻座位数。传入完整条件。',{'floor':I,'room':B,'start':S,'end':S,'people':I,'count':I}),schema('query_seat_attributes','静态属性筛选，传入完整条件；取消条件则省略该参数',{'floor':I,'window':B,'power':{'type':'string','enum':['none','shared','independent','any']},'lamp':B,'aisle':B,'kind':{'type':'string','enum':['A','B','C','L','R']}}),schema('query_library_info','运营信息、藏书楼层及规则',{})]

def fail(reason,logs,model_msg=None):
    """统一失败出口：如实告知失败原因 + 给出用户指引；不输出任何座位数量，避免编造。"""
    msg=(model_msg or '').strip()
    if re.search(r'[A-Z]\d{2}|共有\s*\d+\s*(个|组|张)|找到\s*\d+\s*(个|组)|\d+\s*(个|组)\s*(空闲|可用|空位)', msg): msg=''
    if not msg: msg='查询工具未能完成请求'+(('：'+reason) if reason else '。')
    hint=('\n\n提示：如需继续，可调整条件后重新提问（如换楼层、放宽相邻座位数或改查当前时段），或稍后重试。')
    return msg+hint,logs,[]

def run(question,t,history=(),key=None,fault=False,context=None):
    api=client(key)
    previous=dict(context or {})
    msgs=[{'role':'system','content':SYSTEM+' 当前模拟时间：'+t.isoformat()+'。上次成功查询条件（仅用于理解追问，不代表当前状态）：'+json.dumps(previous,ensure_ascii=False)}]+list(history)+[{'role':'user','content':question}]
    logs=[]; highlights=[]; status=None; attrs=None; sp=None; ap=None; failed=False; count=1; joint=None
    status_res=None; status_params=None; attrs_res=None; attrs_params=None
    for _ in range(6):
        m=api.chat.completions.create(model=model(),messages=msgs,tools=TOOLS,temperature=0).choices[0].message
        if not m.tool_calls:
            # Complete missing read-only queries before formatting the answer.
            seat_request = (ap is not None or sp is not None) and not (sp or {}).get('room')
            if seat_request and not fault:
                p = dict(sp or {})
                filters = dict(ap or {})
                floor = filters.get('floor') or p.get('floor')
                if floor is not None:
                    p['floor'] = floor; filters['floor'] = floor
                if '靠窗' in question:
                    if re.search(r'不用靠窗|不需要靠窗|取消靠窗', question): filters.pop('window', None)
                    elif '不靠窗' in question: filters['window'] = False
                    else: filters['window'] = True
                if 'window' not in filters and ap is None and 'window' in (previous.get('attributes') or {}) and not re.search(r'不用靠窗|不需要靠窗|取消靠窗',question):
                    filters['window'] = previous['attributes']['window']
                try:
                    count = max(1,min(8,int(p.get('count',1))))
                    args2 = {k:v for k,v in p.items() if k != 'count'}
                    if status_res is not None and status_params == args2:
                        result = status_res
                    else:
                        result = query_seat_status(t, **args2)
                        logs.append({'tool':'query_seat_status','arguments':args2,'result':result,'source':'program_validation'})
                    if result.get('error'):
                        return fail(result['error'],logs,m.content)
                    if attrs_res is not None and attrs_params == filters:
                        ar = attrs_res
                    else:
                        ar = query_seat_attributes(**filters)
                        logs.append({'tool':'query_seat_attributes','arguments':filters,'result':ar,'source':'program_validation'})
                    free = {r['id'] for r in result['seats'] if r['status']=='free'}
                    candidates = [r for r in ar['seats'] if r['id'] in free]
                    ids = [r['id'] for r in candidates]
                    sets = []
                    if count>1:
                        grouped = {}
                        for r in candidates: grouped.setdefault((r['floor'],r['grp']),[]).append(r)
                        for g in grouped.values():
                            for combo in combinations(sorted(g,key=lambda r:r['num']),count):
                                if all(adjacent(a,b) for a,b in zip(combo,combo[1:])): sets.append([r['id'] for r in combo])
                    joint = (len(sets),[],sets[:3]) if count>1 else (len(ids),ids[:3],[])
                    highlights = [i for g in sets[:3] for i in g] if count>1 else ids[:3]
                    ap,sp = filters,p
                    failed = False
                except Exception as e:
                    logs.append({'tool':'program_validation','arguments':{},'result':{'error':str(e)},'source':'program_validation'})
                    return fail(str(e),logs,m.content)
            if context is not None and not failed and (sp is not None or ap is not None):
                context.clear(); context.update({'status':sp,'attributes':ap})
            if failed:
                return fail(None,logs,m.content)
            if joint is not None and not failed:
                n, ids, groups = joint
                floor=(ap or {}).get('floor') or (sp or {}).get('floor')
                place=f'{floor}楼' if floor else '全馆'
                labels=[]
                for k,v in (ap or {}).items():
                    if k=='window': labels.append('靠窗' if v else '非靠窗')
                    elif k=='power': labels.append({'any':'有插座','independent':'独立插座','shared':'共享插座','none':'无插座'}[v])
                    elif k=='lamp': labels.append('有台灯' if v else '无台灯')
                    elif k=='aisle': labels.append('靠过道' if v else '非靠过道')
                    elif k=='kind': labels.append(v+'区')
                conditions='、'.join([place]+labels+['当前空闲'])
                if count>1:
                    answer=f'截至模拟时间 {t:%Y-%m-%d %H:%M:%S}，符合「{conditions}」的{count}人相邻座位组合共有 {n} 组。'
                    if groups: answer+='\n\n推荐：'+'；'.join('、'.join(g) for g in groups[:3])
                else:
                    answer=f'截至模拟时间 {t:%Y-%m-%d %H:%M:%S}，符合「{conditions}」的座位共有 {n} 个。'
                    if ids: answer+='\n\n推荐座位：'+'、'.join(ids[:3])
                if not n: answer+='\n\n目前没有符合全部条件的空位。'
                answer+='\n\n座位状态实时变化，暂离座位不计入空位。'
                return answer,logs,highlights
            return m.content or '未返回答案',logs,highlights
        msgs.append({'role':'assistant','content':m.content or '', 'tool_calls':[{'id':x.id,'type':'function','function':{'name':x.function.name,'arguments':x.function.arguments}} for x in m.tool_calls]})
        for call in m.tool_calls:
            name=call.function.name; args={}
            try:
                args=json.loads(call.function.arguments); p=dict(args)
                if fault: raise RuntimeError('模拟接口故障')
                if name=='query_seat_status':
                    joint=None; sp=dict(p); count=max(1,min(8,int(p.pop('count',1))))
                    result=query_seat_status(t,**p); status=result.get('seats'); highlights=[r['id'] for r in result.get('rooms',[]) if r['available']]
                    status_res=result; status_params=dict(p)
                elif name=='query_seat_attributes':
                    ap=dict(p); result=query_seat_attributes(**p); attrs=result['seats']
                    attrs_res=result; attrs_params=dict(p)
                elif name=='query_library_info': result=query_library_info(t)
                else: raise ValueError('未知工具')
                compact=dict(result)
                if isinstance(result.get('seats'),list):
                    compact.pop('seats'); compact['total']=len(result['seats'])
                    if name=='query_seat_status': compact['free_count']=sum(r['status']=='free' for r in result['seats'])
                if result.get('error'): failed=True; highlights=[]
                if status is not None and not failed and name!='query_library_info':
                    free={r['id'] for r in status if r['status']=='free'}
                    pool=attrs if attrs is not None else query_seat_attributes()['seats']
                    candidates=[r for r in pool if r['id'] in free]
                    if count>1:
                        groups={}
                        for r in candidates: groups.setdefault((r['floor'],r['grp']),[]).append(r)
                        sets=[]
                        for g in groups.values():
                            for combo in combinations(sorted(g,key=lambda r:r['num']),count):
                                if all(adjacent(a,b) for a,b in zip(combo,combo[1:])): sets.append([r['id'] for r in combo])
                        highlights=[i for g in sets[:5] for i in g]; compact.update(matching_groups=len(sets),recommended_groups=sets[:3]); joint=(len(sets),[],sets[:3]); highlights=[i for g in sets[:3] for i in g]
                    elif attrs is not None or ap is None:
                        highlights=[r['id'] for r in candidates[:3]]; compact.update(matching_free=len(candidates),recommended_ids=highlights); joint=(len(candidates),highlights,[])
                if joint is not None and name!='query_library_info': compact['joint_result_note']='候选已经由程序按全部静态条件与实时空闲状态取交集，无需再次筛选。'
                logs.append({'tool':name,'arguments':args,'result':result,'returned_to_ai':compact})
            except Exception as e:
                failed=True; compact={'error':str(e)}; logs.append({'tool':name,'arguments':args,'result':compact}); highlights=[]
            msgs.append({'role':'tool','tool_call_id':call.id,'content':json.dumps(compact,ensure_ascii=False)})
    return '工具调用达到上限，请缩小查询范围。',logs,[]
