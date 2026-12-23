import math

def groups(f):
    if f==1:
        for side,sign in [('L',-1),('R',1)]:
            for i in range(5): yield f'{side}{i+1:02}',2,sign*3.8,(i-2)*1.15,math.pi/2,side
        return
    for kind,n,r,angles in [('A',5,1.85,[270-i*36 for i in range(10)]),('B',8,3.48,[220-i*32.5 for i in range(9)]),('C',3,4.62,[225-i*20 for i in range(15)])]:
        if kind=='B': angles=[220-i*32.5 for i in range(9)] # ends 220 and -40, gap centered south
        if kind=='C': angles=[230-i*20 for i in range(15)]
        if kind=='A': angles=[252-i*36 for i in range(10)]
        for k,d in enumerate(angles,1):
            a=math.radians(d); yield f'{kind}{k:02}',n,r*math.cos(a),r*math.sin(a),a+math.pi/2,kind
    if f==5:
        # Re-number all round tables clockwise from the elevator.
        pass

def floor_groups(f):
    gs=list(groups(f))
    if f==5:
        gs.extend([('C16',3,-1.65,-4.05,0,'C'),('C17',3,1.65,-4.05,0,'C')])
        cs=sorted([g for g in gs if g[-1]=='C'],key=lambda g:(-90-math.degrees(math.atan2(g[3],g[2])))%360)
        gs=[g for g in gs if g[-1]!='C']+[(f'C{i:02}',*g[1:]) for i,g in enumerate(cs,1)]
    return gs

def layout():
    result=[]
    for f in range(1,6):
        for g,n,x,y,a,kind in floor_groups(f):
            for j in range(n):
                if kind=='B': u=(j%4-1.5)*.20; v=.26 if j<4 else -.26
                elif kind=='A': u=(j-2)*.18; v=0
                else: u=.29*math.cos(j*2*math.pi/n); v=.29*math.sin(j*2*math.pi/n)
                xx=x+u*math.cos(a)-v*math.sin(a); yy=y+u*math.sin(a)+v*math.cos(a)
                result.append((f'F{f}-{g}-{j+1:02}',f,g,j+1,kind,int(kind in 'LRC'),'independent' if kind in 'AB' else 'shared' if kind=='C' else 'none',int(kind in 'AB'),int(kind in 'LRC' or (kind=='A' and j in (0,4)) or (kind=='B' and j in (0,3,4,7))),xx,yy))
    return result
