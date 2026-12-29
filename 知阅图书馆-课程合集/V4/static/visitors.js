import {occupancy} from './occupancy.js';
// One durable, lock-owned 301 simulation per origin/scope. NPC books are cosmetic.
const zones='ABCD', lanes=[-4.04,-.16,3.57];
const names=['小麦','云朵','阿木','团团','小青','豆子','秋梨','可可','桃子','小鹿','果果','星星','夏天','小白','南瓜','小墨'];
const pick=a=>a[Math.floor(Math.random()*a.length)];
const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
const seatCode=s=>zones[s.area]+'-'+(s.index+1);
function seats(){return Array.from({length:24},(_,n)=>{
  const area=Math.floor(n/6),index=n%6,sign=index%2?1:-1;
  const x=(area%2?4.9:-4.9)+(Math.floor(index/2)-1)*1.45,z=area<2?-1.91:1.59;
  return {area,index,pos:[x,z+sign*1.08],gate:[x,lanes[Math.floor(area/2)+(sign>0?1:0)]],owner:null};
})}
function route(from,to){
  const [x,z]=from,[u,v]=to;
  if(Math.abs(z-v)<.01||Math.max(Math.abs(x),Math.abs(u))<1.95)return [[...to]];
  const path=[];
  if(z>4.1&&Math.abs(x)>1.94)path.push([1.48,z]);
  const lane=v<z?-.62:.62;
  path.push([lane,z],[lane,v],[...to]);return path;
}
export function simulation({make,clock=()=>{},notice=()=>{},books=[],scope='default',publish=()=>{},roomIndex=2,isActive=()=>true}){
  let catalog=books;
  const roomNames=['一楼101阅览室','二楼201阅览室','三楼301综合阅览室'],roomName=roomNames[roomIndex]||roomNames[2];
  if(!navigator.locks)throw Error('阅览室场景需要支持 Web Locks 的安全上下文浏览器');
  const key='zhiyue.301.'+scope+'.room'+roomIndex, commandKey=key+'.command';
  const client=crypto.randomUUID(),pool=[],pending=new Map();
  const channel=typeof BroadcastChannel==='function'?new BroadcastChannel(key):null;
  let state=null,leader=false,disposed=false,suspended=false,acquiring=false,releaseLock=null,requestAbort=null;
  let timer=null,retryTimer=null,acquireTimer=null,lastTime=0,lastCounts='',view=null;
  let resolveReady;const ready=new Promise(resolve=>{resolveReady=resolve});
  function report(error){try{notice(error.message||String(error))}catch{}}
  function safe(fn,...args){try{Promise.resolve(fn(...args)).catch(report)}catch(e){report(e)}}
  function read(){
    let raw=localStorage.getItem(key);
    if(!raw&&roomIndex===2)raw=localStorage.getItem('zhiyue.301.'+scope);
    if(!raw)return null;
    const s=JSON.parse(raw);
    if(s.version!==1||s.room!==roomName&&!(roomIndex===2&&s.room==='三楼301综合阅览室')||s.seats?.length!==24||!Array.isArray(s.people)||!s.player||!Array.isArray(s.processed))throw Error(roomName+' 场景存档无效，未覆盖原存档');
    return s;
  }
  function accept(s){
    if(!s)return;
    state=s;view=null;
    for(const id of s.processed)pending.delete(id);
    if(pool.length&&isActive())display();
    resolveReady();
  }
  accept(read());
  function initial(){return {version:1,room:roomName,revision:0,now:0,seq:0,rate:1,paused:false,
    seats:seats(),people:[],limit:12,next:1.8,borrow:[],return:[],open:true,borrowed:[],cart:[],shelve:0,log:[],processed:[],
    player:{id:'player',name:'你',pos:[1.18,5.83],path:[],state:'自由活动',wait:null,action:null,seat:null,me:true,level:0}}}
  function vacancies(){return state?occupancy(state).free:[6,6,6,6]}
  function record(msg){state.log.unshift(`${String(Math.floor(state.now/60)).padStart(2,'0')}:${String(Math.floor(state.now%60)).padStart(2,'0')} · ${roomName}　${msg}`);state.log.length=Math.min(45,state.log.length)}
  function go(p,target,status,action){p.state=status;p.path=route(p.pos,target);p.action=action;p.wait=0;p.stuck=0}
  function hold(p,status,duration,action){p.state=status;p.wait=duration;p.action=action;p.path=[]}
  function release(p){
    if(p.seat===null)return;
    const s=state.seats[p.seat];if(p.state==='阅读中')p.pos=[...s.gate];
    s.owner=null;p.seat=null;record(`${p.name} 释放 ${seatCode(s)}`);
  }
  function stand(){release(state.player);hold(state.player,'自由活动',null,null)}
  function leave(p){release(p);go(p,[-.63,6.35],'离馆','gone')}
  function line(p,kind){p.kind=kind;p.place=null;go(p,[kind==='borrow'?-.76:1.12,3.57],'前往服务台','enqueue')}
  function book(section){return pick(catalog.filter(b=>section===undefined||b.section===section))?.title||'馆藏读物'}
  function enter(p){const s=state.seats[p.seat];p.pos=[...s.pos];p.book ||= book();hold(p,'阅读中',p.me?null:14+Math.random()*35,'readDone');record(`${p.name} 入座 ${seatCode(s)}`)}
  function sit(p,index,instant=false){
    const s=state.seats[index];if(!s||s.owner!==null)return false;
    release(p);s.owner=p.id;p.seat=index;
    if(instant)enter(p);else go(p,s.gate,'前往座位','sit');return true;
  }
  function browse(p){p.shelf=Math.floor(Math.random()*3);go(p,[(p.shelf-1)*5.25+Math.random()*2-1,lanes[0]],'前往书架','browse')}
  // Persist action names, never callbacks: a reload resumes the exact route/wait/queue.
  function arrive(p){
    const action=p.action;p.action=null;
    switch(action){
      case 'gone':p.gone=true;record(p.name+' 离馆');break;
      case 'stand':stand();break;
      case 'sit':enter(p);break;
      case 'readDone':release(p);if(Math.random()<.38)line(p,'borrow');else{p.book=null;leave(p)}break;
      case 'enqueue':state[p.kind].push(p.id);p.state='排队';break;
      case 'service':hold(p,p.kind==='borrow'?'登记借阅':'办理归还',2.3,'served');break;
      case 'served':{
        state[p.kind]=state[p.kind].filter(id=>id!==p.id);
        if(p.kind==='borrow'){state.borrowed.push(p.book);record(`${p.name} 借出《${p.book}》`)}
        else{state.cart.push(p.book);record(`${p.name} 归还《${p.book}》`);p.book=null}
        leave(p);break;
      }
      case 'browse':hold(p,'选书中',2+Math.random()*3,'choose');break;
      case 'choose':{
        p.book=book(p.shelf);const empty=state.seats.map((s,i)=>s.owner===null?i:-1).filter(i=>i>=0);
        if(!empty.length||Math.random()<.45)line(p,'borrow');else sit(p,pick(empty));break;
      }
      case 'rest':hold(p,'休息',2,'startBrowse');break;
      case 'startBrowse':browse(p);break;
      case 'entry':
        if(state.borrowed.length&&Math.random()<.65){p.book=state.borrowed.shift();line(p,'return')}
        else if(Math.random()<.27)go(p,[pick([-1.44,1.44]),pick(lanes)],'逛馆','rest');
        else browse(p);break;
    }
  }
  function visitor(instant=false){
    const id=state.seq++;
    const p={slot:Array.from({length:26},(_,k)=>k+1).find(k=>!state.people.some(v=>v.slot===k)),id,name:names[id%names.length]+(id>=16?Math.floor(id/16):''),level:0,pos:[.64,6.3],path:[],wait:0,seat:null,action:null,stuck:0,speed:1.25+Math.random()*.6};
    state.people.push(p);
    if(instant){sit(p,pick(state.seats.map((s,i)=>s.owner===null?i:-1).filter(i=>i>=0)),true);return}
    record(p.name+' 入馆');go(p,[.64,3.57],'入馆','entry');
  }
  function queue(kind){state[kind].forEach((id,j)=>{
    const p=state.people.find(p=>p.id===id);if(!p||p.place===j)return;p.place=j;
    const dest=j===0?(kind==='borrow'?[-1.92,5.08]:[3.06,5.08]):[kind==='borrow'?-1.55:2.34,4.25-(j-1)*.84];
    if(j>3)dest[0]=kind==='borrow'?-1.55:1.48;
    go(p,dest,'排队',j===0?'service':null);
  })}
  function tick(p,dt){
    if(p.gone||p.wait===null)return;
    if(p.wait>0){p.wait=Math.max(0,p.wait-dt);if(p.wait===0)arrive(p);return}
    if(!p.path.length)return;
    const dest=p.path[0],d=dist(p.pos,dest),step=dt*(p.speed||3.1);
    if(d<=step){p.pos=[...p.path.shift()];if(!p.path.length)arrive(p);return}
    const dx=(dest[0]-p.pos[0])/d,dz=(dest[1]-p.pos[1])/d,next=[p.pos[0]+step*dx,p.pos[1]+step*dz];
    if(!p.me&&p.stuck<.8&&state.people.some(other=>other!==p&&other.state!=='阅读中'&&dist(next,other.pos)<.62&&dist(p.pos,other.pos)>dist(next,other.pos)&&(!other.path.length||other.id<p.id))){p.stuck+=dt;return}
    p.pos=next;p.angle=Math.atan2(dx,dz);
  }
  function advance(dt){let left=state.paused?0:dt*state.rate;while(left>0){
    const step=Math.min(left,.055);left-=step;state.now+=step;
    if(state.open&&state.people.length<state.limit&&state.now>=state.next){visitor();state.next=state.now+1.8+Math.random()*2}
    queue('borrow');queue('return');for(const p of state.people)tick(p,step);
    state.people=state.people.filter(p=>!p.gone);tick(state.player,step);
    if(state.cart.length&&state.now>state.shelve){state.shelve=state.now+6;record(`馆员整理《${state.cart.shift()}》`)}
  }}
  function emit(message){channel?.postMessage(message)}
  function commit(force=false){
    state.revision++;view=null;
    if(isActive())display();
    localStorage.setItem(key,JSON.stringify(state));
    emit({type:'snapshot',state});
    const snapshot=occupancy(state),signature=[...snapshot.chairs,snapshot.readers,snapshot.open,snapshot.paused].join(',');
    if(force||signature!==lastCounts){lastCounts=signature;safe(publish,snapshot)}
    resolveReady();
  }
  function playerSeat(index){if(!state.open)return '本室已闭馆';if(!sit(state.player,index))return '没有可用座位';return '已为你留座 '+seatCode(state.seats[index])}
  function apply(command){
    const {action,args=[]}=command;let message;
    if(action==='seat'){
      const area=args[0];const free=state.seats.map((s,i)=>({s,i})).filter(({s})=>s.owner===null&&(!area||zones[s.area]===area)).sort((a,b)=>dist(a.s.gate,state.player.pos)-dist(b.s.gate,state.player.pos));
      message=playerSeat(free[0]?.i);
    }else if(action==='stand')stand();
    else if(action==='rate'){if(Number.isFinite(args[0])&&args[0]>0&&args[0]<=20)state.rate=args[0]}
    else if(action==='controls'){
      const name=args[0];
      if(name==='pause')state.paused=!state.paused;
      if(name==='add'||name==='rush'){state.open=true;state.limit=name==='rush'?24:Math.min(26,Math.max(state.limit,state.people.length)+1);state.next=state.now}
      if(name==='closeHall'){state.open=!state.open;if(!state.open){stand();state.borrow=[];state.return=[];for(const p of state.people)leave(p)}else state.next=state.now}
    }else if(action==='click'){
      let [x,z]=args;if(!Number.isFinite(x)||!Number.isFinite(z)||Math.abs(x)>8.6||z>6.3||z< -4.55)return;
      const index=state.seats.findIndex(s=>dist(s.pos,[x,z])<.66);
      if(index>=0)message=playerSeat(index);
      else{if(Math.abs(x)>1.95){z=lanes.reduce((a,b)=>Math.abs(a-z)<Math.abs(b-z)?a:b);x=Math.max(-7.48,Math.min(7.48,x))}stand();go(state.player,[x,z],'走动中','stand')}
    }
    return message;
  }
  function fail(e){stopLeader();disposed=true;clearInterval(retryTimer);report(e)}
  function execute(command){
    if(!leader||state.processed.includes(command.id))return;
    try{
      const message=apply(command);state.processed.push(command.id);state.processed=state.processed.slice(-512);commit();pending.delete(command.id);
      if(message){if(command.client===client)safe(notice,message);else emit({type:'notice',client:command.client,message})}
    }catch(e){fail(e)}
  }
  function send(command){if(leader)execute(command);else{
    emit({type:'command',command});
    // Also supports browsers without BroadcastChannel; a nonce retriggers storage events.
    localStorage.setItem(commandKey,JSON.stringify({command,nonce:crypto.randomUUID()}));
  }}
  function dispatch(action,...args){
    if(disposed||suspended)return;
    const command={id:crypto.randomUUID(),client,action,args};pending.set(command.id,command);
    try{send(command)}catch(e){fail(e)}
  }
  function stopLeader(){clearInterval(timer);timer=null;leader=false;releaseLock?.();releaseLock=null}
  function receive(message){
    if(disposed||suspended)return;
    if(message.type==='snapshot'&&!leader&&(!state||message.state.revision>state.revision))accept(message.state);
    if(message.type==='command')execute(message.command);
    if(message.type==='notice'&&message.client===client)safe(notice,message.message);
    if(message.type==='visible'&&leader&&document.hidden)stopLeader();
  }
  if(channel)channel.onmessage=e=>receive(e.data);
  function storage(e){
    try{
      if(e.key===key&&e.newValue&&!leader){const s=read();if(s&&(!state||s.revision>state.revision))accept(s)}
      if(e.key===commandKey&&e.newValue){const m=JSON.parse(e.newValue);if(m.visible){if(leader&&document.hidden)stopLeader()}else execute(m.command)}
    }catch(e){fail(e)}
  }
  function claimVisible(){if(document.hidden||disposed||suspended)return;emit({type:'visible'});try{localStorage.setItem(commandKey,JSON.stringify({visible:true,nonce:crypto.randomUUID()}))}catch(e){fail(e)}}
  async function acquire(){
    if(disposed||suspended||acquiring)return;
    acquiring=true;
    requestAbort=new AbortController();
    try{await navigator.locks.request(key,{signal:requestAbort.signal},async()=>{
      if(disposed||suspended)return;
      accept(read());
      if(!state){state=initial();for(let j=0;j<8;j++)visitor(true);visitor();state.people.at(-1).pos=[.64,4.2];visitor()}
      leader=true;lastCounts='';
      const released=new Promise(resolve=>{releaseLock=resolve});
      commit(true);lastTime=performance.now();
      for(const command of pending.values())execute(command);
      timer=setInterval(()=>{
        if(!leader)return;
        try{const time=performance.now(),dt=Math.min(.2,(time-lastTime)/1000);lastTime=time;if(!state.paused){advance(dt);commit()}}catch(e){fail(e)}
      },100);
      await released;
    })}catch(e){if(e.name!=='AbortError')fail(e)}
    finally{acquiring=false;requestAbort=null;if(!disposed&&!suspended)acquireTimer=setTimeout(acquire,document.hidden?1200:0)}
  }
  function visibility(){if(document.hidden&&leader)stopLeader();else claimVisible()}
  function pagehide(){suspended=true;requestAbort?.abort();clearTimeout(acquireTimer);stopLeader()}
  function pageshow(){if(!suspended||disposed)return;suspended=false;accept(read());claimVisible();acquire()}
  window.addEventListener('storage',storage);document.addEventListener('visibilitychange',visibility);
  window.addEventListener('pagehide',pagehide);window.addEventListener('pageshow',pageshow);
  retryTimer=setInterval(()=>{if(disposed||suspended)return;claimVisible();for(const command of pending.values()){try{send(command)}catch(e){fail(e);break}}},700);
  claimVisible();acquire();
  function getView(){
    if(!state)return null;if(view)return view;
    const list=[state.player,...state.people].map(p=>({...p,seat:null}));
    const byId=new Map(list.map(p=>[p.id,p]));
    const ss=state.seats.map(s=>({...s,owner:byId.get(s.owner)||null}));
    [state.player,...state.people].forEach((p,i)=>{list[i].seat=p.seat===null?null:ss[p.seat]});
    view={player:list[0],level:{...state,seats:ss,people:list.slice(1),borrow:state.borrow.map(id=>byId.get(id)),return:state.return.map(id=>byId.get(id))}};return view;
  }
  function display(){
    const v=getView();if(!v)return [1.18,5.83];
    const visible=[v.player];for(const p of v.level.people)visible[p.slot]=p;
    while(pool.length<visible.length)pool.push(make(pool.length));
    pool.forEach((a,i)=>{const p=visible[i];a.g.visible=!!p;if(!p){delete a.g.userData.person;return;}
      a.g.userData.person=p;const reading=p.state==='阅读中',walking=p.path.length>0,now=state.now;
      a.g.position.set(p.pos[0],reading?.55:.035,p.pos[1]);a.g.rotation.y=reading?(p.seat.index%2?Math.PI:0):p.state==='选书中'?Math.PI:walking?p.angle||0:0;
      a.body.position.y=walking?.08*Math.abs(Math.sin(now*10+i)):.02*Math.sin(now*3+i);
      a.body.rotation.x=reading?.16+.09*Math.sin(now*1.6+i):0;
      a.feet.forEach((f,k)=>f.position.z=walking?.04+.18*Math.sin(now*10+i+k*Math.PI):.05);
      a.book.visible=!!p.book;a.book.rotation.x=reading?-1.12+.11*Math.sin(now*2):0;a.g.scale.setScalar(reading?.73:.82);
    });
    const snapshot=occupancy(state);
    clock(0,v.level,snapshot.free,state.log,v.player,snapshot);return v.player.pos;
  }
  return {ready,vacancies,snapshot:()=>state?occupancy(state):null,get log(){return state?.log||[]},get player(){return getView()?.player},
    controls(action){dispatch('controls',action);return state?.paused||false},stand(){dispatch('stand')},seat(area){dispatch('seat',area)},setRate(n){dispatch('rate',n)},
    change(){display()},setBooks(list){catalog=Array.isArray(list)?list:[]},person(p){notice(`${p.name} · ${p.state}${p.seat?' · '+seatCode(p.seat):''}${p.book?' · 《'+p.book+'》':''}`)},click(x,z){dispatch('click',x,z)},update:display,
    dispose(){disposed=true;pagehide();clearInterval(retryTimer);channel?.close();window.removeEventListener('storage',storage);document.removeEventListener('visibilitychange',visibility);window.removeEventListener('pagehide',pagehide);window.removeEventListener('pageshow',pageshow)}
  };
}
