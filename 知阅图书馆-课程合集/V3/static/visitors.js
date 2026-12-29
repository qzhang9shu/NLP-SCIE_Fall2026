// Each floor owns its seats, routes and queues. Nothing here writes the reader's loans.
const zones='ABCD', lanes=[-4.04,-.16,3.57], desks={borrow:[-1.92,5.08],return:[3.06,5.08]};
const names=['小麦','云朵','阿木','团团','小青','豆子','秋梨','可可','桃子','小鹿','果果','星星','夏天','小白','南瓜','小墨'];
const pick=a=>a[Math.floor(Math.random()*a.length)];
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const seatCode=s=>zones[s.area]+'-'+(s.index+1);
function seats(){return Array.from({length:24},(_,n)=>{
  const area=Math.floor(n/6),index=n%6,sign=index%2?1:-1;
  const x=(area%2?4.9:-4.9)+(Math.floor(index/2)-1)*1.45,z=area<2?-1.91:1.59;
  return {area,index,pos:[x,z+sign*1.08],gate:[x,lanes[Math.floor(area/2)+(sign>0?1:0)]],owner:null};
})}
// The rectangular tables occupy both wings. Only the center aisle connects rows.
function route(from,to){
  const [x,z]=from,[u,v]=to;
  if(Math.abs(z-v)<.01||Math.max(Math.abs(x),Math.abs(u))<1.95)return [to];
  const path=[];
  if(z>4.1&&Math.abs(x)>1.94)path.push([1.48,z]);
  const lane=v<z?-.62:.62;
  path.push([lane,z],[lane,v],to);return path;
}
export function simulation({make,scene,clock,notice,books}){
  let active=0,now=0,seq=0,rate=1,paused=false,lastUpdate=-1;
  const log=[],pool=[],levels=Array.from({length:3},(_,i)=>({seats:seats(),people:[],limit:[12,16,9][i],next:0,borrow:[],return:[],open:true,borrowed:[],cart:[]}));
  const player={name:'你',pos:[1.18,5.83],path:[],state:'自由活动',wait:0,me:true,level:0};
  function record(i,msg){log.unshift(`${String(Math.floor(now/60)).padStart(2,'0')}:${String(Math.floor(now%60)).padStart(2,'0')} · ${i+1}F　${msg}`);log.length=Math.min(45,log.length)}
  function go(p,target,state,arrive){p.state=state;p.path=route(p.pos,target);p.arrive=arrive;p.wait=0;p.stuck=0}
  function hold(p,state,duration,then){p.state=state;p.wait=duration;p.arrive=then;p.path=[]}
  function release(p){if(!p.seat)return;const s=p.seat;if(p.state==='阅读中')p.pos=[...s.gate];s.owner=null;p.seat=null;record(p.level,`${p.name} 释放 ${seatCode(s)}`)}
  function leave(p){release(p);go(p,[-.63,6.35],'离馆',()=>{p.gone=true;record(p.level,p.name+' 离馆')})}
  function line(p,kind){const l=levels[p.level];go(p,[kind==='borrow'?-.76:1.12,3.57],'前往服务台',()=>{l[kind].push(p);p.state='排队';p.arrive=null})}
  function queue(l,kind){const q=l[kind];q.forEach((p,j)=>{
    if(p.place===j)return;p.place=j;
    const [x,z]=desks[kind],dest=j===0?[x,z]:[kind==='borrow'?-1.55:2.34,4.25-(j-1)*.84];
    if(j>3)dest[0]=kind==='borrow'?-1.55:1.48;
    go(p,dest,'排队',()=>{if(j!==0)return;
      hold(p,kind==='borrow'?'登记借阅':'办理归还',2.3,()=>{
        q.shift();if(kind==='borrow'){l.borrowed.push(p.book);record(p.level,`${p.name} 借出《${p.book}》`)}
        else{l.cart.push(p.book);record(p.level,`${p.name} 归还《${p.book}》`);p.book=null}
        leave(p);
      });
    });
  })}
  function sit(p,s,instant=false){
    if(!s||s.owner)return false;
    release(p);s.owner=p;p.seat=s;
    const enter=()=>{p.pos=[...s.pos];p.book ||= pick(books).title;
      hold(p,'阅读中',p.me?Infinity:14+Math.random()*35,()=>{release(p);if(Math.random()<.38)line(p,'borrow');else{p.book=null;leave(p)}});
      if(!instant)record(p.level,`${p.name} 入座 ${seatCode(s)}`);
    };
    if(instant)enter();else go(p,s.gate,'前往座位',enter);return true;
  }
  function browse(p){const l=levels[p.level],shelf=Math.floor(Math.random()*3);
    go(p,[(shelf-1)*5.25+Math.random()*2-1,lanes[0]],'前往书架',()=>{
      hold(p,'选书中',2+Math.random()*3,()=>{
        p.book=pick(books.filter(b=>b.section===shelf)).title;
        const empty=l.seats.filter(s=>!s.owner);
        if(!empty.length||Math.random()<.45)line(p,'borrow');else sit(p,pick(empty));
      });
    });
  }
  function visitor(i,initial=false){const l=levels[i],id=seq++;
    const p={slot:Array.from({length:26},(_,k)=>k+1).find(k=>!l.people.some(v=>v.slot===k)),id,name:names[id%names.length]+(id>=16?Math.floor(id/16):''),level:i,pos:[.64,6.3],path:[],wait:0,speed:1.25+Math.random()*.6};l.people.push(p);
    if(initial){sit(p,pick(l.seats.filter(s=>!s.owner)),true);return}
    record(i,p.name+' 入馆');go(p,[.64,3.57],'入馆',()=>{
      if(l.borrowed.length&&Math.random()<.65){p.book=l.borrowed.shift();line(p,'return')}
      else if(Math.random()<.27){go(p,[pick([-1.44,1.44]),pick(lanes)],'逛馆',()=>hold(p,'休息',2,()=>browse(p)))}
      else browse(p);
    });
  }
  levels.forEach((l,i)=>{for(let j=0;j<l.limit-4;j++)visitor(i,true);visitor(i);l.people.at(-1).pos=[.64,4.2];visitor(i);l.next=1.8});
  function tick(p,l,dt){if(p.gone)return;
    if(p.wait>0){p.wait-=dt;if(p.wait<=0)p.arrive?.();return}
    if(!p.path.length)return;
    const dest=p.path[0],d=dist(p.pos,dest),step=dt*(p.speed||3.1);
    if(d<=step){p.pos=[...p.path.shift()];if(!p.path.length){const done=p.arrive;p.arrive=null;done?.()}return}
    const dx=(dest[0]-p.pos[0])/d,dz=(dest[1]-p.pos[1])/d;
    const next=[p.pos[0]+step*dx,p.pos[1]+step*dz];
    if(!p.me&&p.stuck<.8&&l.people.some(other=>other!==p&&other.state!=='阅读中'&&dist(next,other.pos)<.62&&dist(p.pos,other.pos)>dist(next,other.pos)&&(!other.path.length||other.id<p.id))){p.stuck+=dt;return}
    p.pos=next;p.angle=Math.atan2(dx,dz);
  }
  function vacancies(){return levels.flatMap(l=>Array.from(zones,(_,i)=>l.seats.filter(s=>s.area===i&&!s.owner).length))}
  function display(){const l=levels[active];const visible=[player];for(const p of l.people)visible[p.slot]=p;
    while(pool.length<visible.length){const actor=make(pool.length);pool.push(actor)}
    pool.forEach((a,i)=>{const p=visible[i];a.g.visible=!!p;if(!p)return;
      a.g.userData.person=p;const reading=p.state==='阅读中',walking=p.path.length>0;
      a.g.position.set(p.pos[0],reading?.55:.035,p.pos[1]);a.g.rotation.y=reading?(p.seat.index%2?Math.PI:0):p.state==='选书中'?Math.PI:walking?p.angle||0:0;
      a.body.position.y=walking?.08*Math.abs(Math.sin(now*10+i)):.02*Math.sin(now*3+i);
      a.body.rotation.x=reading?.16+.09*Math.sin(now*1.6+i):0;
      a.feet.forEach((f,k)=>f.position.z=walking?.04+.18*Math.sin(now*10+i+k*Math.PI):.05);
      a.book.visible=!!p.book;a.book.rotation.x=reading?-1.12+.11*Math.sin(now*2):0;
      a.g.scale.setScalar(reading?.73:.82);
    });
    if(now-lastUpdate>.25||lastUpdate<0){lastUpdate=now;clock(active,l,vacancies(),log,player)}
    return player.pos;
  }
  function freeSeat(area){const list=levels[active].seats.filter(s=>!s.owner&&(!area||zones[s.area]===area));return list.sort((a,b)=>dist(a.gate,player.pos)-dist(b.gate,player.pos))[0]}
  function playerSeat(s){if(!levels[active].open)return notice('本层已闭馆');if(!sit(player,s))return notice('没有可用座位');notice('已为你留座 '+seatCode(s));lastUpdate=-1}
  function stand(){release(player);hold(player,'自由活动',Infinity,null);lastUpdate=-1}
  function controls(action){const l=levels[active];
    if(action==='pause')paused=!paused;
    if(action==='add'||action==='rush'){l.open=true;l.limit=action==='rush'?24:Math.min(26,Math.max(l.limit,l.people.length)+1);l.next=now}
    if(action==='closeHall'){l.open=!l.open;if(!l.open){stand();l.borrow=[];l.return=[];for(const p of l.people)leave(p)}else l.next=now}
    lastUpdate=-1;return paused;
  }
  return {vacancies,controls,log,player,stand,seat:area=>playerSeat(freeSeat(area)),setRate(n){rate=n},
    change(i){if(i!==active){stand();active=player.level=i;player.pos=[1.18,5.83]}lastUpdate=-1;display()},
    person(p){notice(`${p.name} · ${p.state}${p.seat?' · '+seatCode(p.seat):''}${p.book?' · 《'+p.book+'》':''}`)},
    click(x,z){if(Math.abs(x)>8.6||z>6.3||z< -4.55)return;
      const nearest=levels[active].seats.find(s=>dist(s.pos,[x,z])<.66);
      if(nearest){playerSeat(nearest);return}
      if(Math.abs(x)>1.95){z=lanes.reduce((a,b)=>Math.abs(a-z)<Math.abs(b-z)?a:b);x=Math.max(-7.48,Math.min(7.48,x))}
      stand();go(player,[x,z],'走动中',stand);
    },
    update(dt){let left=paused?0:dt*rate;while(left>0){const step=Math.min(left,.055);left-=step;now+=step;
      levels.forEach((l,i)=>{
        if(l.open&&l.people.length<l.limit&&now>=l.next){visitor(i);l.next=now+1.8+Math.random()*2}
        queue(l,'borrow');queue(l,'return');for(const p of l.people)tick(p,l,step);l.people=l.people.filter(p=>!p.gone);
        if(l.cart.length&&(!l.shelve||now>l.shelve)){l.shelve=now+6;record(i,`馆员整理《${l.cart.shift()}》`)}
      });tick(player,levels[active],step);
    }return display()}
  };
}
