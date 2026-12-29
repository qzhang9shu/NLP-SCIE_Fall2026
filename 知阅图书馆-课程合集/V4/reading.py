"""Offline study planner. All titles come from the current reader's catalogue."""
import re
from heapq import nsmallest

HINTS = {
    'Python编程从入门到实践':'适合第一次写程序，边读边改一个小例子，观察输入与输出。',
    '数学之美':'从生活中的问题切入，适合先理解数学和计算机如何配合。',
    '算法导论':'适合有编程基础后练习，建议从排序与复杂度分析开始。',
    '深入理解计算机系统':'想理解代码如何在机器上运行，可从数据表示入手。',
    '设计模式':'有项目经验后阅读更合适，试着比较两种组织代码的方法。',
    '自然语言处理综述':'适合先建立语言处理任务的概念图，再选一个任务深入。',
    '人类简史':'适合先搭建长时段的历史框架，再核对具体史料。',
    '史记':'从一篇人物传记开始，把个人选择放回时代背景。',
    '资治通鉴':'适合按年代梳理事件因果，可与纪传体史书对读。',
    '万历十五年':'适合练习从具体人物与制度的关系解释历史。',
    '明朝那些事儿':'叙事性较强，适合作为明史入门的阅读起点。',
    '红楼梦':'可结合人物关系观察家庭与社会生活；小说不等于史料。',
    '百年孤独':'适合边读边画家族关系图，辨认不同代际的人物。',
    '心理学与生活':'适合先建立心理学基础，再尝试解释日常行为。',
    '思考，快与慢':'从日常决策入手，区分直觉判断与审慎分析。',
    '活着':'可从叙述视角入手，观察个人命运与时代的关系。',
}
START = {'计算机':['Python编程从入门到实践','数学之美','自然语言处理综述'],
         '历史':['人类简史','明朝那些事儿','史记'], '心理学':['心理学与生活','思考，快与慢']}


def rank(book,topic):
    topic=topic or ''
    preferred=START.get(topic,[])
    title=book['title']
    priority=preferred.index(title) if title in preferred else len(preferred)
    return priority, topic not in title, topic not in book['tags'][:1], -book['available_copies'],title


def reason(book):
    tags=book['tags']
    if book['title'] in HINTS:
        return HINTS[book['title']]
    if len(tags)>1:
        return f'同时涉及{tags[0]}与{tags[1]}，可以比较两个角度对同一问题的解释。'
    return f"可从《{book['title']}》的目录选一个感兴趣的问题阅读，读后用一段话回应。"


def build(books,topic,days,minutes):
    if not isinstance(topic,str) or not topic.strip() or type(days)!=int or not 1<=days<=90 or type(minutes)!=int or not 10<=minutes<=480:
        return {'success':False,'message':'请提供主题、1–90 天的周期和每天 10–480 分钟的时长。','data':[]}
    words=topic.strip().casefold()
    possible=(b for b in books if b['available_copies']>0 and any(words in val.casefold() for val in [b['title'],*b['tags'],b['author']]))
    pick=nsmallest(min(3,1+days//5),possible,key=lambda b:rank(b,topic))
    if not pick:
        return {'success':False,'message':f'未找到“{topic}”相关的可借馆藏。请换个主题，或询问馆员是否可在馆内阅览。','data':[]}
    review=max(2,minutes//5)
    steps=['读下一小节，画出关键词之间的联系','选一处难点，写出一个例子和一个反例',
           '先闭书回忆，再对照原文找出遗漏','用自己的话向同学解释一个观点，并注明原文位置']
    plan=[]
    for day in range(1,days+1):
        book=pick[min(len(pick)-1,(day-1)*len(pick)//days)]
        if day==1: task='浏览目录，选一个想解决的问题，精读相关段落';output='写下问题和初步答案'
        elif day==days:task='不看笔记复述主要观点，再回到原文核对';output='整理一页总结及两个待解问题'
        elif day%7==0:task='回顾本周标记的内容，整理易混淆的概念';output='做一次三题自测并订正'
        else:task=steps[(day-2)%len(steps)];output='记下今天的收获和明天的起点'
        plan.append(dict(day=day,title=book['title'],minutes=minutes,task=f'{minutes-review} 分钟{task}；{review} 分钟{output}。'))
    return dict(success=True,topic=topic,days=days,minutes_per_day=minutes,books=[{k:b[k] for k in ('title','author','available_copies')} for b in pick],data=plan)


def number(s):
    if s.isdigit():return int(s)
    if '十' in s:
        a,_,b=s.partition('十');return 10*number(a or '一')+number(b or '零')
    return '零一二三四五六七八九'.find(s.replace('两','二'))


def parse(text,context,aliases):
    old=context.get('args',{}) if context.get('tool')=='build_study_plan' else {}
    request=re.search(r'(?:学习|阅读|读书|复习)(?:计划|安排|规划)|制定.{0,15}计划',text)
    adjust=old and re.search(r'改为|改成|换成|调整|缩短|延长|^每天',text)
    if not request and not adjust:return None
    digits=r'(\d+|[一二两三四五六七八九十]+)'
    span=re.search(digits+r'\s*(天|周|星期)',text)
    daily=re.search(digits+r'\s*(分钟|小时)',text)
    days=number(span[1])*(1 if span[2]=='天' else 7) if span else old.get('days',7)
    minutes=number(daily[1])*(60 if daily[2]=='小时' else 1) if daily else 30 if '半小时' in text else old.get('minutes_per_day')
    title=re.search('《([^》]+)》',text)
    topic=next((x for x in ['Python','自然语言处理','深度学习','算法','人工智能'] if x.lower() in text.lower()),None)
    topic=title[1] if title else topic or next((aliases[k] for k in sorted(aliases,key=len,reverse=True) if k in text),None)
    if not topic and old and adjust:topic=old.get('topic')
    if not topic and context.get('tool')=='query_books':topic=context['args'].get('tag') or context['args'].get('title')
    if not topic or minutes is None:
        return None,{'clarify':'请补充想学的主题和每天可用的时间，例如“帮我制定一周历史阅读计划，每天半小时”。'}
    if not 1<=days<=90 or not 10<=minutes<=480:
        return None,{'clarify':'计划可安排 1–90 天，每天 10–480 分钟。请调整学习时长后再试。'}
    return 'build_study_plan',dict(topic=topic,days=days,minutes_per_day=minutes)
