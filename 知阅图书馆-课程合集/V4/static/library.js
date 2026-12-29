import {createRoom} from './room.js';
const $=id=>document.getElementById(id), feed=$('feed'), input=$('ask').querySelector('input');
const floors=[{name:'101',label:'一层 · 安静阅览'},{name:'201',label:'二层 · 社科阅览'},{name:'301',label:'三层 · 综合阅览'}], shelves=['文学与艺术','历史与人文','科学与技术'];
const verbs={borrow:'借阅',return:'归还',renew:'续借'};
let state,db,world,floor=0,room=null,busy=false,mode='local',timer;
function node(tag,text,parent,cls=''){const el=document.createElement(tag);el.textContent=text;el.className=cls;parent.append(el);return el}
function btn(text,parent,fn){const b=node('button',text,parent);b.onclick=fn;return b}
function renderAnswer(m,text){
  m.replaceChildren();
  const pattern=/\d+\s*\/\s*\d+(?:\s*个)?|\d{4}-\d{2}-\d{2}|\d+(?:\.\d+)?\s*(?:个座位|个|本|天|分钟|%)/g;
  let index=0;
  for(const match of text.matchAll(pattern)){
    m.append(text.slice(index,match.index));
    node('span',match[0],m,'counts');index=match.index+match[0].length;
  }
  m.append(text.slice(index));
}
function say(text,mine=false){const m=node('div',text,feed,'msg'+(mine?' me':''));if(!mine)renderAnswer(m,text);feed.scrollTop=feed.scrollHeight;return m}
const reading=document.createElement('button');reading.id='reading';reading.textContent='Aa';reading.title='切换大字号';reading.setAttribute('aria-label',reading.title);$('clear').before(reading);
function readingSize(large){document.body.classList.toggle('large-type',large);reading.setAttribute('aria-pressed',String(large))}
readingSize(localStorage.getItem('large-type')==='1');
reading.onclick=()=>{const large=!document.body.classList.contains('large-type');readingSize(large);localStorage.setItem('large-type',large?'1':'0')};
function warn(e){const t=$('toast');t.textContent=e.message||e;t.hidden=false;clearTimeout(timer);timer=setTimeout(()=>t.hidden=true,4200)}
async function api(path,data){const r=await fetch('/api/'+path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{});const json=await r.json();if(!r.ok)throw Error(json.error||'请重试');return json}
let roomKey,stockKey,floorKey,shown=0,lastInventory,queued,writing=false;
import {describe, payload} from './occupancy.js';
function scenePayload(snapshot){if(!snapshot)return null;const p=payload(snapshot);return {vacancies:p.vacancies||p.free||[],reserved:p.reserved||[],opened:p.opened??p.open??true};}
async function publish(snapshot){
  const data=scenePayload(snapshot);if(!data)return;
  queued=data;if(writing)return;
  writing=true;
  try{while(queued){const data=queued;queued=null;await api('seats',data)}}
  catch{warn('座位暂未同步，正在重试');setTimeout(()=>{const latest=world?.sim.snapshot();if(latest)publish(latest)},2000)}
  finally{writing=false}
}
function store(s){state=s;$('count').textContent=s.loans.length;lastInventory=JSON.stringify([s.loans,s.books]);world?.sim?.setBooks?.(s.books.map(b=>({title:b.title,section:category(b)})))}
function notifyStock(s){store(s);localStorage.setItem(stockKey,String(Date.now()))}
function resetChat(){room=null;shown=0;localStorage.removeItem(roomKey);feed.replaceChildren();say('新对话已开始，借阅记录保留。');initialGuidance()}
let syncing=false;
async function syncLive(){
  if(syncing||busy||document.hidden||!roomKey)return;
  syncing=true;
  try{
    const data=await api('live');if(busy||data.scope!==db.scope)return;
    if(JSON.stringify([data.loans,data.books])!==lastInventory){
      const personal=JSON.stringify(data.loans)!==JSON.stringify(state.loans);
      const updated=await api('loans');store(updated);
      if($('sheet').open){if($('title').textContent.startsWith('我的借阅'))mine();else $('sheet').close()}
      if(!personal)say('馆藏信息已更新，请重新打开书架查看。');
      else if(updated.events.length){const e=updated.events[0];say(e.message);world?.walk(e.action==='return'?'return':'desk','借阅已更新')}
      else say('借阅数据已重置。');
    }
    if(busy)return;
    const r=data.rooms.find(r=>r.id===localStorage.getItem(roomKey)&&r.mode===mode&&r.version===(db.profiles[mode]?.version??null));
    if(!r){if(room){room=null;shown=0;feed.replaceChildren();say('工作台已切换会话。');initialGuidance()}return}
    if(room!==r.id){room=r.id;shown=0;feed.replaceChildren();initialGuidance()}
    for(const t of r.turns.slice(shown)){
      say(t.question,true);say(t.answer);
      for(const e of t.trace.filter(e=>e.type==='tool'))tool(e,true);
      suggestions(t.suggestions);
    }
    shown=r.turns.length;
  }catch(e){warn(e)}finally{syncing=false}
}
function category(b){const t=(b.tags||[])[0];return ['文学','艺术'].includes(t)?0:['历史','经济学','哲学','社会学','心理学','政治学','教育'].includes(t)?1:2}
function shelfId(title){const b=state.books.find(b=>b.title===title);return b?'s'+category(b):'desk'}
function switchFloor(i){floor=Math.max(0,Math.min(2,Number(i)||0));localStorage.setItem(floorKey,String(floor));if(world)world.floor(floor);else $('summary').textContent='静态数据';Array.from($('floors').children).forEach((b,j)=>{b.classList.toggle('on',floor===j);b.setAttribute('aria-pressed',String(floor===j))})}
function initFloors(){const host=$('floors');host.replaceChildren();floors.forEach((f,i)=>{const b=node('button',f.name,host);b.type='button';b.title=f.label;b.setAttribute('aria-label',f.label);b.onclick=()=>switchFloor(i)})}
let simReady=false,pendingChecked=false;
function executeSeat(action){
  if(!action||!['seat','stand'].includes(action.action)||![0,1,2].includes(action.index))return;
  if(!world||!simReady)return say('当前场景未就绪，暂未移动。请开启 WebGL 后重试。');
  if(action.action==='stand'){world.sim.stand();return}
  if(!['A','B','C','D',null].includes(action.area))return;
  switchFloor(action.index);world.sim.seat(action.area||undefined);
}
function consumePending(){
  if(!simReady)return;
  const key='zy.pendingSeat.'+db.scope, raw=sessionStorage.getItem(key);
  if(!raw)return;
  sessionStorage.removeItem(key);
  try{executeSeat(JSON.parse(raw))}catch{warn('选座请求无效，请重试')}
}
function clock(i,l,counts,log,player,snapshot){
  const open=snapshot.open??snapshot.opened??l.open, available=snapshot.available||snapshot.vacancies||[];
  $('summary').textContent=`${floors[i].name} · 可选 ${open?available.reduce((a,b)=>a+b,0):0} / 24`;
  $('live').textContent=describe(snapshot)+`　｜　你：${player.state}${player.seat?' '+ 'ABCD'[player.seat.area]+'-'+(player.seat.index+1):''}`;
  $('pause').textContent=l.paused?'继续':'暂停';$('speed').value=String(l.rate);
  $('closeHall').textContent=l.open?'闭馆':'开馆';$('caption').textContent=log[0]||'点击地面走动或选择座位';
}
function controls(){
  const sim=world.sim;$('sim').hidden=false;
  for(const id of ['pause','add','rush','closeHall'])$(id).onclick=()=>{$('pause').textContent=sim.controls(id)?'继续':'暂停'};
  $('speed').onchange=()=>sim.setRate(Number($('speed').value));
  $('log').onclick=()=>{const el=panel('模拟动态 · 最近 45 条');node('p','读者包含你，不含馆员。坐下才扣空椅，起身即释放；黄点表示已预留，不能重复选择。NPC 借还只作场景演示，不改动你的个人库存。',el);for(const line of sim.log)node('p',line,el)};
  btn('找座阅读',$('sim').firstElementChild,()=>sim.seat());btn('起身',$('sim').firstElementChild,sim.stand);
  say('点击地面走动，点击访客查看状态。试试“去A区坐下看书”或“起身”。本室24席，空椅包含黄点预留座，读者人数不含馆员。');
}
function panel(title){$('title').textContent=title;$('body').replaceChildren();if(!$('sheet').open)$('sheet').showModal();return $('body')}
function suggestions(items){const host=$('suggestions');host.replaceChildren();for(const text of (Array.isArray(items)?items:[]).slice(0,5)){const b=node('button',text,host);b.onclick=()=>ask(text)}}
function initialGuidance(){suggestions(['推荐几本历史书','给我制定7天计算机学习计划，每天30分钟','我的借阅'])}
function item(parent,b){if(!b)return;const row=node('div','',parent,'item'),info=node('div','',row);node('strong','《'+b.title+'》',info);node('small',`${b.author||'作者未详'} · ${b.status_label||'可借'} ${b.available_copies}/${b.total_copies}`,info);
  const loan=state.loans.find(l=>l.title===b.title);
  const restricted=b.status&&b.status!=='normal',canBorrow=b.available_copies>0&&!restricted;
  if(loan){node('small',`到期 ${loan.due} ${loan.renewed?'· 已续借':''}`,info);if(!loan.renewed&&!restricted)btn('续借',row,()=>prepare('renew',b.title));btn('归还',row,()=>prepare('return',b.title))}
  else btn(canBorrow?'借一本':restricted?'不可外借':'无可借副本',row,()=>prepare('borrow',b.title)).disabled=!canBorrow;
}
function browse(i){const body=panel(i===undefined?'全部书目':shelves[i]);const search=node('input','',body);search.placeholder='搜索书名或作者';const list=node('div','',body);
  search.oninput=()=>{list.replaceChildren();for(const b of state.books)if((i===undefined||category(b)===i)&&(b.title+b.author).toLowerCase().includes(search.value.trim().toLowerCase()))item(list,b);if(!list.children.length)node('p','未找到，试试其他关键词。',list)};search.oninput()}
function mine(){const body=panel(`我的借阅 · ${state.loans.length}/10`);node('p','模拟本科生 · 借期 30 天，可续借一次 15 天。',body);for(const l of state.loans)item(body,state.books.find(b=>b.title===l.title));if(!state.loans.length)btn('还没有借书，去选一本 →',body,()=>browse());if(state.events.length)node('h4','最近办理',body);for(const e of state.events.slice(0,6))node('p',new Date(e.time).toLocaleString()+'　'+e.message,body)}
async function prepare(action,title){try{const p=await api('loans/prepare',{action,title});$('sheet').close();confirmLoan(p)}catch(e){$('sheet').close();warn(e)}}
function confirmLoan(p){$('prompt').textContent='模拟'+verbs[p.action];$('description').textContent=p.message+' 操作仅影响当前浏览器的模拟数据。';$('confirm').showModal();
  $('yes').onclick=async()=>{const b=$('yes');b.disabled=true;$('confirm').querySelector('[data-close]').disabled=true;$('confirm').oncancel=e=>e.preventDefault();try{const s=await api('loans/confirm',{token:p.token});notifyStock(s);$('confirm').close();
    const book=s.books.find(x=>x.title===s.title),l=s.loans.find(x=>x.title===s.title);
    say(`${s.message}\n当前可借 ${book.available_copies} 本。${l?'到期：'+l.due:''}`);
    if(s.action==='borrow')world?.walk(shelfId(s.title),'取到书啦',true,true);
    else world?.walk(s.action==='return'?'return':'desk',s.action==='return'?'已归还':'续借完成');
    for(const el of feed.querySelectorAll('[data-old]'))el.disabled=true;
  }catch(e){$('confirm').close();warn(e)}finally{b.disabled=false;$('confirm').querySelector('[data-close]').disabled=false;$('confirm').oncancel=null}};
}
function interact(id){if(busy)return; if(id.startsWith('s')){const i=+id[1];world?.walk(id,shelves[i]);browse(i)}else if(id==='desk'){world?.walk(id,'来选本书吧');browse()}else if(id==='return'){world?.walk(id,'查看借阅');mine()}else ask(floors[floor].name+id+'区还有空位吗')}
function floorIndex(value){return ({'一楼':0,'一层':0,'101':0,'二楼':1,'二层':1,'201':1,'三楼':2,'三层':2,'301':2})[String(value)]??-1}
function tool(e,replay=false){const r=e.result;const details=node('details','',feed);node('summary',`${e.tool} · ${r.success?'已查询':'未完成'} · ${e.ms} ms`,details);node('pre',JSON.stringify({参数:e.arguments,结果:r},(k,v)=>k==='token'?undefined:v,2),details);
  if(replay&&!r.proposal)return;
  if(!r.success){world?.walk('desk','请核对查询条件');return}
  if(r.proposal){const p=r.proposal;world?.walk(p.action==='borrow'?shelfId(p.title):p.action==='return'?'return':'desk','等待确认');const b=btn(`确认${verbs[p.action]}《${p.title}》`,say(''),()=>confirmLoan(p));b.dataset.old='1';return}
  if(e.tool==='query_books'&&r.data.length){const book=r.data[0];world?.walk(shelfId(book.title),'找到图书啦',true);const list=say('');for(const b of r.data.slice(0,3)){const x=btn(`${b.title} · 借一本`,list,()=>prepare('borrow',b.title));x.disabled=!b.available_copies;x.dataset.old='1';list.append(document.createElement('br'))}}
  else if(['recommend_seat','query_seats'].includes(e.tool)&&r.data.length){const s=r.recommendation||r.data.reduce((a,b)=>a.available_seats>=b.available_seats?a:b),index=floorIndex(s.floor);if(index===floor)world?.walk(s.area[0],s.floor+s.area+' · 空 '+s.available_seats)}
  else world?.walk('desk',e.tool==='get_my_loans'?'借阅已查好':'查到馆规啦');
}
async function ask(text){if(busy||!text.trim())return;input.value='';say(text,true);
  busy=true;const msg=say('正在查询…');$('ask').querySelector('button').disabled=true;
  try{const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode,version:db.profiles[mode]?.version,message:text,room,scene:true,floorIndex:floor,...scenePayload(world?.sim.snapshot())})});if(!r.ok)throw Error((await r.json()).error);
    const reader=r.body.pipeThrough(new TextDecoderStream()).getReader();let buffer='',answer='';
    while(true){const part=await reader.read();if(part.done)throw Error('连接已断开');buffer+=part.value;const frames=buffer.split('\n\n');buffer=frames.pop();for(const frame of frames){const e=JSON.parse(frame.slice(6));if(e.type==='error')throw Error(e.message);if(e.type==='tool')tool(e);if(e.type==='reset')answer='';if(e.type==='delta'){answer+=e.text;msg.textContent=answer}if(e.type==='done'){room=e.room;shown++;localStorage.setItem(roomKey,room);const turn=e.turn;renderAnswer(msg,turn.answer);suggestions(turn.suggestions);executeSeat(turn.seat_action);feed.scrollTop=feed.scrollHeight;return}feed.scrollTop=feed.scrollHeight}}
  }catch(e){msg.textContent=e.message;room=null}finally{busy=false;syncMode?.();$('ask').querySelector('button').disabled=false}}
import {readMode,watchMode} from './preference.js';
let syncMode;
async function init(){window.lucide?.createIcons();db=await api('start');store(await api('loans'));
  mode=readMode(db.profiles);$('mode').textContent=db.profiles[mode]?.model||'离线规则';
  syncMode=watchMode((profiles,next)=>{
    if(busy)return false;
    room=null;db.profiles=profiles;mode=next;
    $('mode').textContent=profiles[mode]?.model||'离线规则';
    say('运行模式已更新：'+$('mode').textContent+'。已开始新对话。');
  });
  initFloors();
  roomKey='zy301.room.'+db.scope;floorKey='zy.floor.'+db.scope;stockKey='zy301.inventory.'+db.scope;floor=Math.max(0,Math.min(2,Number(localStorage.getItem(floorKey)??2)||0));
  try{world=createRoom($('stage'),interact,{clock,scope:db.scope,publish,notice:say,books:state.books.map(b=>({title:b.title,section:category(b)}))});controls();world.floor(floor);world.sim.ready.then(()=>{simReady=true;consumePending()});}catch(e){console.error(e);$('stage').replaceChildren();const fallback=node('div','',$('stage'));node('p','当前浏览器未启用 WebGL，请开启硬件加速。也可以使用下方入口。',fallback);['s0','s1','s2','desk','return','A','B','C','D'].forEach((id,i)=>btn([...shelves,'借阅台','还书台','A区','B区','C区','D区'][i],fallback,()=>interact(id)))}
  switchFloor(floor);
  window.addEventListener('focus',syncLive);window.addEventListener('pageshow',syncLive);
  window.addEventListener('storage',e=>{if(e.key===stockKey||e.key===roomKey)syncLive();if(e.key===floorKey){const next=Number(e.newValue);if(Number.isInteger(next)&&next>=0&&next<=2)switchFloor(next)}});
  setInterval(syncLive,2500);syncLive();
  $('smaller').onclick=()=>world?.zoom(-.1);$('bigger').onclick=()=>world?.zoom(.1);$('home').onclick=()=>world?.zoom(0);
  $('mine').onclick=async()=>{store(await api('loans'));mine()};$('clear').onclick=()=>{if(!busy)resetChat()};
  $('reset').onclick=async()=>{if(!busy&&confirm('清空当前模拟读者的借阅和办理记录，并恢复库存？')){notifyStock(await api('loans/reset',{confirm:true}));resetChat();say('已恢复初始库存。')}};
  document.querySelectorAll('[data-q]').forEach(b=>b.onclick=()=>ask(b.dataset.q));document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());$('ask').onsubmit=e=>{e.preventDefault();ask(input.value)};
  say('你好，我是馆员小栗。点击书架挑一本书，或直接告诉我书名。\n\n借阅、续借和归还都需要你确认后才会生效。');initialGuidance();
}
init().catch(warn);
