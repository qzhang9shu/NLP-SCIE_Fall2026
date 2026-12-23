import pandas as pd
import math
import plotly.graph_objects as go
from database import rows
from simulation import is_open
from library_layout import floor_groups

def figure(f,t,highlights=()):
    fig=go.Figure()
    def circle(x,y,r,fill,line='#64748b'):
        fig.add_shape(type='circle',x0=x-r,y0=y-r,x1=x+r,y1=y+r,fillcolor=fill,line=dict(color=line,width=1),layer='below')
    def rect(x,y,w,h,a,fill):
        pts=[(x+u*math.cos(a)-v*math.sin(a),y+u*math.sin(a)+v*math.cos(a)) for u,v in [(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)]]
        fig.add_shape(type='path',path='M '+' L '.join(f'{u},{v}' for u,v in pts)+' Z',fillcolor=fill,line=dict(color='#8c765d',width=1),layer='below')
    def label(x,y,text,size=10): fig.add_annotation(x=x,y=y,text=text,showarrow=False,font=dict(size=size,color='#263548'))
    circle(0,0,5.2,'#f7f9fc'); circle(0,0,1.15,'#dce3eb'); label(0,0,'贯通挑空',13)
    if f>1:
        for i in range(12):
            a=i*math.pi/6; rect(2.65*math.cos(a),2.65*math.sin(a),.62,.23,a+math.pi/2,'#b8a184')
    rect(0,-4.22,1.15,.85,0,'#cbd5e1'); label(0,-4.22,'电梯',12)
    if f in (2,3,4):
        for i,x in enumerate([-1.55,1.55],1):
            rect(x,-4.0,1.05,1.05,0,'#d8b4fe'); label(x,-4.0,f'D{i:02}',12)
    for g,n,x,y,a,k in floor_groups(f):
        if k=='A':
            tx=x-.23*math.cos(a-math.pi/2); ty=y-.23*math.sin(a-math.pi/2); rect(tx,ty,.94,.24,a,'#e2c39c'); label(tx,ty,g,9)
        elif k=='B': rect(x,y,.86,.30,a,'#d3b38e'); label(x,y,g,9)
        else: circle(x,y,.17,'#e2c39c','#8c765d'); label(x,y,g,8)
    rs=rows('SELECT * FROM seats WHERE floor=?',(f,)); colors={'free':'#36a269','occupied':'#d65b5b','away':'#e9b949','closed':'#999999'}
    for state,color in colors.items():
        rr=[r for r in rs if (r['status'] if is_open(t) else 'closed')==state]
        fig.add_trace(go.Scatter(x=[r['x'] for r in rr],y=[r['y'] for r in rr],mode='markers',name={'free':'空闲','occupied':'占用','away':'暂离','closed':'闭馆'}[state],text=[r['id']+' | '+r['power'] for r in rr],hovertemplate='%{text}<extra></extra>',marker=dict(size=8,color=color,line=dict(width=[3 if r['id'] in highlights else 0 for r in rr],color='#2563eb'))))
    fig.update_layout(height=650,paper_bgcolor='#f7f9fc',plot_bgcolor='#f7f9fc',font=dict(color='#263548'),xaxis=dict(range=[-5.5,5.5],visible=False,constrain='domain'),yaxis=dict(range=[-5.5,5.5],visible=False,scaleanchor='x',scaleratio=1,constrain='domain'),margin=dict(l=8,r=8,t=8,b=8),legend=dict(orientation='h'),uirevision=f'floor-{f}'); return fig
