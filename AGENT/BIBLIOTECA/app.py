import pandas as pd
import streamlit as st
from datetime import datetime,timedelta
import time,os
from config import now,BOOKS
from database import init,rows,connect
from simulation import reset,tick,change,is_open
from visualization import figure
from agent import run
st.set_page_config(page_title='LibraryAgent',layout='wide'); s=st.session_state
if not s.get("layout_v2_ready"): init(); s.layout_v2_ready=True
if 'clock' not in s:
    s.clock=now(); s.last=time.monotonic(); s.history=[]; s.logs=[]; s.highlights=[]; reset(s.clock)
if 'query_context' not in s: s.query_context={}
st.title('LibraryAgent · 智能图书馆座位查询助手'); st.caption('上海大学钱伟长图书馆概念原型 · 所有数据均为模拟')
with st.sidebar:
    key=st.text_input('DeepSeek API Key',type='password',placeholder='已配置 .env 可留空'); sim=st.toggle('模拟模式'); scene=st.selectbox('客流场景',['normal','exam','quiet','full'],format_func=lambda x:dict(normal='普通学习日',exam='考试周',quiet='低客流',full='满座')[x],disabled=not sim); speed=st.selectbox('时间倍速',[1,10,60,120],disabled=not sim); running=st.toggle('连续运行',value=False,disabled=not sim); fault=st.checkbox('接口故障模拟',disabled=not sim)
    d=st.date_input('模拟日期',s.clock.date(),disabled=not sim,key='edit_date'); tm=st.time_input('模拟时间',s.clock.time(),disabled=not sim,key='edit_time')
    if st.button('应用时间 / 重置场景',disabled=not sim): s.clock=datetime.combine(d,tm); reset(s.clock,scene); s.last=time.monotonic(); s.highlights=[]
    if st.button('推进5分钟',disabled=not sim):
        old=s.clock; s.clock+=timedelta(minutes=5); reset(s.clock,scene) if old.date()!=s.clock.date() else tick(s.clock,scene)
    if s.get('mode_signature') != (sim,running,speed):
        s.last=time.monotonic(); s.mode_signature=(sim,running,speed)
    if sim:
        seat=st.selectbox('手动修改座位',[r['id'] for r in rows('SELECT id FROM seats')]); state=st.selectbox('新状态',['free','occupied','away'])
        if st.button('应用座位状态',disabled=not is_open(s.clock)):
            with connect() as c: change(c,seat,state,s.clock)
def advance_clock():
    elapsed=time.monotonic()-s.last; s.last=time.monotonic()
    old=s.clock
    if not sim: s.clock=now()
    elif running: s.clock+=timedelta(seconds=elapsed*speed)
    if old.date()!=s.clock.date() or s.clock<old: reset(s.clock,scene if sim else 'normal')
    elif old.replace(second=0,microsecond=0)!=s.clock.replace(second=0,microsecond=0):
        tick(s.clock,scene if sim else 'normal')

a,b=st.columns([1.2,1])
with a:
    f=st.radio('楼层',[1,2,3,4,5],horizontal=True,format_func=lambda x:f'{x}F'); st.caption(BOOKS[f])
    @st.fragment(run_every=3 if (not sim or running) else None)
    def live_map():
        advance_clock()
        st.caption('当前时间：'+s.clock.strftime('%Y-%m-%d %H:%M:%S'))
        rs=rows('SELECT status,count(*) n FROM seats GROUP BY status'); counts={r['status']:r['n'] for r in rs}; opened=is_open(s.clock)
        for col,label,val in zip(st.columns(4),['开放状态','空闲','占用','暂离'],['开放中' if opened else '闭馆',counts.get('free',0) if opened else 0,counts.get('occupied',0) if opened else 0,counts.get('away',0) if opened else 0]): col.metric(label,val)
        st.plotly_chart(figure(f,s.clock,s.highlights),use_container_width=True)
        st.caption('蓝色描边：最近一次查询候选；悬停查看座位编号。')
        with st.expander('讨论室预约记录'): st.dataframe(rows('SELECT * FROM bookings ORDER BY start'))
        with st.expander('模拟事件日志'): st.dataframe(rows('SELECT * FROM events ORDER BY rowid DESC LIMIT 100'))
    live_map()
with b:
    st.subheader('图书馆 Agent')
    for m in s.history:
        with st.chat_message(m['role']): st.write(m['content'])
    q=st.chat_input('例如：三楼有没有两个相邻且有独立插座的空位？')
    if q:
        try:
            with st.spinner('正在调用工具查询…'): answer,logs,ids=run(q,s.clock,s.history[-24:],key or None,fault and sim,context=s.query_context)
        except Exception as e: answer='查询失败：'+str(e); logs=[]; ids=[]
        s.history.extend([{'role':'user','content':q},{'role':'assistant','content':answer}]); s.logs=logs; s.highlights=ids; st.rerun()
    if st.button('清空对话'): s.history=[]; s.query_context={}; s.logs=[]; s.highlights=[]; st.rerun()
    with st.expander('最近一次真实工具调用记录',expanded=True):
        for log in s.logs: st.json(log)
