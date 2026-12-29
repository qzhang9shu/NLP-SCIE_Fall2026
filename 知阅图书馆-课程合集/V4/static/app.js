const $=id=>document.getElementById(id), all=s=>document.querySelectorAll(s);
const esc=s=>String(s).replace(/[&<>"']/g,c=>`&#${c.charCodeAt(0)};`);
const icon=name=>`<i data-lucide="${name}"></i>`;
const icons=()=>lucide.createIcons();
const labels={local:'离线规则',deepseek:'DeepSeek',custom:'自定义'};
let db,room,busy=false,page=1,seatChart,toastTimer;
let mode='local', preference, syncMode;
let floorIndex=2;
let livePending=false,loanPending=false,transactionPending=false,inventoryEpoch=0,roomSnapshot='',pendingProposal=null;
const actionNames={borrow:'借阅',return:'归还',renew:'续借'};
const storageKey=kind=>`zy301.${kind}.${db.scope}`;
const floorKey=()=>`zy.floor.${db.scope}`;
const floorName=i=>['一楼 101','二楼 201','三楼 301'][i];
function setFloor(index,save=true){floorIndex=Math.max(0,Math.min(2,Number(index)||0));$('floorSelect').value=String(floorIndex);$('scopeTitle').textContent=`知阅图书馆 · ${floorName(floorIndex)} 综合阅览室`;if(save&&db)localStorage.setItem(floorKey(),String(floorIndex));overview(false)}
function restoreFloor(){const value=localStorage.getItem(floorKey());setFloor(value===null?2:value,false)}
const safeJSON=value=>JSON.stringify(value,(key,item)=>key==='token'?undefined:item,2);
async function get(path){const response=await fetch('/api/'+path,{cache:'no-store'});const data=await response.json();if(!response.ok||data.error)throw Error(data.error||`服务错误 ${response.status}`);return data}
function rememberRoom(id){if(id)localStorage.setItem(storageKey('room'),id);else localStorage.removeItem(storageKey('room'))}
function compatible(r){return r&&r.mode===mode&&r.version===(db.profiles[mode]?.version??null)}
function restoreRoom(){
  if(busy)return;
  const id=localStorage.getItem(storageKey('room')),candidate=db.rooms.find(r=>r.id===id);
  if(candidate&&!compatible(candidate))return;
  if(id&&!candidate)return;
  const snapshot=safeJSON(candidate||null);
  if((room?.id||null)!==(candidate?.id||null)||snapshot!==roomSnapshot)openRoom(candidate||null,false);
}
let occupancy,lastSeatSignature='';
function syncSeats(force=false){
  const s=occupancy.readSeats(db.scope);
  const floors=['一楼','二楼','三楼'],codes=['101','201','301'];
  const fallback=()=>floors.flatMap((floor,i)=>'ABCD'.split('').map(area=>({floor,room:codes[i],area:area+'区',total_seats:6,available_seats:6,seated:0,reserved_seats:0,selectable_seats:6,open:true})));
  const rows=s?s.free.map((n,i)=>{const f=Math.floor(i/4),area='ABCD'[i%4],open=Array.isArray(s.opened)?!!s.opened[f]:!!s.open;return {floor:floors[f],room:codes[f],area:area+'区',total_seats:6,available_seats:n,seated:s.seated[i],reserved_seats:s.reserved[i],selectable_seats:open?s.available[i]:0,open}}):(db.seats?.length?db.seats:fallback());
  const signature=JSON.stringify([rows,s?.readers,s?.paused,s?.chairs,s?.opened]);
  $('map').dataset.snapshot=s?occupancy.seatVersion(s):'';
  if(!force&&lastSeatSignature===signature)return;
  const changedSeats=JSON.stringify(db.seats)!==JSON.stringify(rows);
  lastSeatSignature=signature;db.seats=rows;
  $('liveStatus').textContent=s?occupancy.describe(s)+(s.paused?' · 暂停':''):'最近快照 · 打开虚拟图书馆场景启动模拟';
  if(!force&&!changedSeats)return;
  overview(force);
  if(seatChart){
    const ordered=[...rows].sort((a,b)=>b.available_seats-a.available_seats);
    seatChart.data.labels=ordered.map(s=>s.floor+s.area);
    const series=seatChart.data.datasets[0];
    series.data=ordered.map(s=>s.available_seats);
    series.backgroundColor=ordered.map(s=>pct(s)>=50?'#249875':pct(s)>=20?'#dc993e':'#d46960');
    seatChart.update('none');
  }else if(!$('seats').hidden)plotSeats();
}
function applyLive(data){
  const changed=JSON.stringify(db.books)!==JSON.stringify(data.books);
  if(data.scope!==db.scope){room=null;roomSnapshot='';$('feed').replaceChildren();trace(null)}
  Object.assign(db,{books:data.books,rooms:data.rooms,scope:data.scope});
  if(!occupancy.readSeats(db.scope)){
    const incoming=Array.isArray(data.seats)&&data.seats.length?data.seats:null;
    const refresh=changed||JSON.stringify(db.seats)!==JSON.stringify(incoming||[]);
    if(incoming)db.seats=incoming;
    syncSeats(refresh);
  }else syncSeats(changed);
  restoreRoom();recent();
}
async function refreshLive(withProfiles=false){
  if(!db||livePending||document.hidden)return;
  livePending=true;const epoch=inventoryEpoch;
  try{const data=await get(withProfiles?'start':'live');if(epoch!==inventoryEpoch)return;
    if(data.profiles){db.profiles=data.profiles;const next=preference.readMode(db.profiles);if(next!==mode||(room&&!compatible(room))){if(busy)return;mode=next;rememberRoom(null);openRoom(null,false)}}
    applyLive(data);
  }catch(e){$('liveStatus').textContent='同步暂不可用：'+e.message}finally{livePending=false}
}
function renderLoans(loans){$('loanList').innerHTML=loans.length?loans.map(l=>`<article class="loan"><strong>${esc(l.title)}</strong><small>借阅日期 ${esc(l.borrowed_at||'—')} · 应还 ${esc(l.due||'—')}${l.renewed?' · 已续借':''}</small><div><button data-loan="return" data-title="${esc(l.title)}">归还</button><button data-loan="renew" data-title="${esc(l.title)}" ${l.renewed?'disabled':''}>续借</button></div></article>`).join(''):'<p class="muted">暂无借阅。可在馆藏详情中发起借阅。</p>'}
async function refreshLoans(){if(!db||loanPending||document.hidden)return;loanPending=true;const epoch=inventoryEpoch;try{const data=await get('loans');if(epoch!==inventoryEpoch)return;renderLoans(data.loans);if(data.books){db.books=data.books;overview()}}catch(e){$('loanStatus').textContent=e.message}finally{loanPending=false;if(epoch!==inventoryEpoch)refreshLoans()}}
function offerProposal(p){
  if(!p?.token||!actionNames[p.action])return toast('该操作没有有效的确认凭据，请重新发起');
  pendingProposal=p;$('proposalText').textContent=p.message||`${actionNames[p.action]}《${p.title}》`;
  $('proposalConfirm').textContent=`确认${actionNames[p.action]}`;if(!$('loanConfirm').open)$('loanConfirm').showModal();
}
async function prepareLoan(action,title){if(transactionPending)return;transactionPending=true;try{const result=await post('loans/prepare',{action,title});offerProposal(result.proposal||result)}catch(e){toast(e.message)}finally{transactionPending=false}}
$('loanConfirm').onclose=()=>{pendingProposal=null};
$('proposalConfirm').onclick=async()=>{
  if(!pendingProposal||transactionPending)return;transactionPending=true;$('proposalConfirm').disabled=true;
  try{const result=await post('loans/confirm',{token:pendingProposal.token});inventoryEpoch++;db.books=result.books;renderLoans(result.loans);overview();$('loanStatus').textContent=result.message;toast(result.message);localStorage.setItem(storageKey('inventory'),String(Date.now()));$('loanConfirm').close();await refreshLive()}
  catch(e){$('loanStatus').textContent=e.message;toast(e.message)}finally{transactionPending=false;$('proposalConfirm').disabled=false}
};
$('refreshLoans').onclick=refreshLoans;
function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,4500)}
async function post(path,body,receive,signal){
  const rsp=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});
  if(!rsp.ok)throw Error((await rsp.json().catch(()=>({}))).error||`服务错误 ${rsp.status}`);
  if(!receive)return rsp.json();
  const reader=rsp.body.pipeThrough(new TextDecoderStream()).getReader();let buffer='';
  while(true){const {value,done}=await reader.read();if(done)throw Error('连接已断开');buffer+=value;
    const frames=buffer.split('\n\n');buffer=frames.pop();
    for(const frame of frames){if(!frame.startsWith('data: '))continue;
      const e=JSON.parse(frame.slice(6));if(e.type==='error')throw Error(e.message);
      receive(e);if(e.type==='done')return;
    }
  }
}
function download(name,data,csv=false){
  const blob=new Blob([csv?'﻿'+data:safeJSON(data)],{type:csv?'text/csv;charset=utf-8':'application/json'});
  const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download=`${name}-${Date.now()}.${csv?'csv':'json'}`;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),3000);
}
function show(name){
  for(const s of all('main section'))s.hidden=s.id!==name;
  for(const b of all('nav button')){b.classList.toggle('active',b.dataset.page===name);if(b.dataset.page===name)$('heading').textContent=b.textContent}
  $('stats').hidden=false;if(innerWidth<=980)document.body.classList.remove('fold');
  if(name==='seats')plotSeats();if(name==='loans')refreshLoans();window.scrollTo(0,0);
}
function theme(dark){document.documentElement.classList.toggle('dark',dark);localStorage.setItem('theme',dark?'dark':'light');$('theme').innerHTML=icon(dark?'sun':'moon');icons();Chart.defaults.color=dark?'#b7cec4':'#596b65';for(const c of Object.values(Chart.instances))c.update()}
$('theme').onclick=()=>theme(!document.documentElement.classList.contains('dark'));
$('menu').onclick=$('shade').onclick=()=>document.body.classList.toggle('fold');
const stat=(label,value,symbol)=>`<div class="stat">${symbol?`<span>${icon(symbol)}</span>`:''}<div><small>${esc(label)}</small><b>${esc(value)}</b></div></div>`;
const tone=p=>p>=50?'var(--green)':p>=20?'var(--warm)':'var(--red)';
const pct=s=>100*s.available_seats/s.total_seats;
function meter(label,n,total){const p=n*100/total;return `<div class="row">${esc(label)}<div class="spacer"></div><small>${n} / ${total}　${p.toFixed(1)}%</small></div><span class="track"><i style="width:${p}%;--tone:${tone(p)}"></i></span>`}
function overview(withBooks=true){
  const sum=(rows,k)=>rows.reduce((n,r)=>n+r[k],0);
  $('stats').innerHTML=stat('全馆已坐 / 总席',`${sum(db.seats,'seated')} / ${sum(db.seats,'total_seats')}`,'armchair')+stat('全馆空椅（含预留）',sum(db.seats,'available_seats'),'circle-check')+stat('全馆可选座位',sum(db.seats,'selectable_seats'),'armchair')+stat('馆藏书目',db.books.length,'book-marked');
  $('floors').replaceChildren();$('map').replaceChildren();
  for(const floor of ['一楼','二楼','三楼']){
    const seats=db.seats.filter(s=>s.floor===floor),n=sum(seats,'available_seats'),t=sum(seats,'total_seats'),idx=['一楼','二楼','三楼'].indexOf(floor);
    $('floors').insertAdjacentHTML('beforeend',`<button class="floor ${idx===floorIndex?'active':''}" data-floor="${idx}">${meter(floor,n,t)}</button>`);
  }
  $('floorCardTitle').textContent=`${['101','201','301'][floorIndex]} 空闲率`;
  for(const floor of ['一楼','二楼','三楼']){
    const seats=db.seats.filter(s=>s.floor===floor),n=sum(seats,'available_seats'),t=sum(seats,'total_seats');
    $('map').insertAdjacentHTML('beforeend',`<h3>${floor} ${seats[0]?.room||''} 室　<small>空椅 ${n} / ${t} · 预留 ${sum(seats,'reserved_seats')}</small></h3><div class="zones">`+seats.map(s=>`<button class="zone" style="--tone:${tone(100*s.selectable_seats/6)}" data-ask="${floor}${s.area}还有空位吗"><strong>${s.area} · 已坐 ${s.seated}</strong><b>空 ${s.available_seats} / ${s.total_seats}</b><span>预留 ${s.reserved_seats} · 可选 ${s.selectable_seats}${s.open?'':' · 未开放'}</span></button>`).join('')+'</div>');
  }
  if(!withBooks){icons();return}
  const selectedTag=$('tag').value,tags=new Set(db.books.flatMap(b=>b.tags||[]));if(selectedTag)tags.add(selectedTag);
  $('tag').replaceChildren(new Option('全部分类',''),...[...tags].map(tag=>new Option(tag,tag)));$('tag').value=selectedTag;
  shelf();icons();
}
function plotSeats(){if(seatChart)return;const seats=[...db.seats].sort((a,b)=>b.available_seats-a.available_seats);
  seatChart=new Chart($('seatChart'),{type:'bar',data:{labels:seats.map(s=>s.floor+s.area),datasets:[{label:'空位',data:seats.map(s=>s.available_seats),backgroundColor:seats.map(s=>pct(s)>=50?'#249875':pct(s)>=20?'#dc993e':'#d46960'),borderRadius:6}]},options:{animation:false,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{y:{beginAtZero:true,max:6}}}})}
function bookCard(b){const id=db.books.findIndex(x=>x.title===b.title&&x.author===b.author);const color=['#305c50','#875947','#334966','#9d7541','#596947'][id%5],status=b.status_label||({normal:'正常',damaged:'破损',repair:'修复中',reference:'仅供阅览'}[b.status]||'正常');return `<button class="book" data-book="${id}"><div class="cover" style="--cover:${color}">${esc(b.title.slice(0,16))}</div><span><strong>${esc(b.title)}</strong><small>${esc(b.author)} · ${esc((b.tags||[]).join(' / '))}</small><span class="stock">${esc(status)} · ${b.available_copies?'可借 '+b.available_copies+' 本':'无可借副本'} · 馆藏 ${b.total_copies}</span></span></button>`}
function shelf(){const q=$('query').value.toLowerCase().trim();const list=db.books.filter(b=>(b.title+' '+b.author).toLowerCase().includes(q)&&(!$('tag').value||(b.tags||[]).includes($('tag').value))&&(!$('available').checked||b.available_copies));
  if($('sort').selectedIndex)list.sort((a,b)=>b.available_copies-a.available_copies);
  const pages=Math.max(1,Math.ceil(list.length/12));page=Math.min(page,pages);$('count').textContent=`${list.length} 条结果`;
  $('shelf').innerHTML=list.slice((page-1)*12,page*12).map(bookCard).join('')||'没有匹配的图书，请调整筛选条件。';$('pageNo').textContent=`${page} / ${pages}`;$('prev').disabled=page===1;$('next').disabled=page===pages;
}
for(const field of ['query','available','sort','tag'])$(field).oninput=()=>{page=1;shelf()};
$('prev').onclick=()=>{page--;shelf()};$('next').onclick=()=>{page++;shelf()};
function bookInfo(b){$('bookInfo').innerHTML=bookCard(b)+`<p>已借出 ${b.borrowed} 本 · 全馆模拟馆藏</p><button data-loan="borrow" data-title="${esc(b.title)}" ${b.available_copies&&!['damaged','repair','reference'].includes(b.status)?'':'disabled'}>发起借阅</button><button data-author="${esc(b.author)}">同作者作品</button><button data-ask="推荐几本${esc(b.tags?.[0]||'')}书">同类推荐</button>`;if(!$('detail').open)$('detail').showModal()}
function trace(turn){$('trace').innerHTML=turn?turn.trace.map(e=>`<div class="step">${esc(e.label||e.tool)}　<small>+${e.ms} ms</small>${e.type==='tool'?`<details><summary>参数与返回结果</summary><pre>${esc(safeJSON({arguments:e.arguments,result:e.result}))}</pre></details>`:''}</div>`).join('')+`<small>${turn.ms==null?'执行中…':`本轮 ${turn.ms} ms · ${turn.tokens??(mode==='local'?0:'未报告')} tokens`}</small>`:'提问后在这里查看实际工具调用和返回结果。'}
function bubble(type,text){const n=document.createElement('div');n.className=type;n.textContent=text;$('feed').append(n);return n}
function finish(n,t,allowAction=false){
  n.innerHTML=DOMPurify.sanitize(marked.parse(t.answer,{breaks:true}),{ALLOWED_TAGS:['p','em','strong','ul','li','ol','pre','code','br','table','thead','tbody','tr','td','th','h1','h2','h3','blockquote','hr'],ALLOWED_ATTR:[]});
  for(const e of t.trace){
    const proposal=e.result?.proposal;
    if(proposal){const card=document.createElement('div');card.className='proposal';const text=document.createElement('p');text.textContent=proposal.message||`${actionNames[proposal.action]||'操作'}《${proposal.title}》`;const confirmButton=document.createElement('button');confirmButton.textContent='查看并确认';confirmButton.onclick=()=>offerProposal(proposal);card.append(text,confirmButton);n.append(card)}
    if(!e.result?.success||!Array.isArray(e.result.data))continue;
    const data=e.result.data;let html='';
    if(e.tool==='query_books')html=data.slice(0,3).map(bookCard).join('')+(data.length>3?`<details><summary>其余 ${data.length-3} 本</summary>${data.slice(3).map(bookCard).join('')}</details>`:'');
    if(['query_seats','recommend_seat'].includes(e.tool))html=`<small>${esc(t.time?.slice(11,19)||'本轮')} 查询快照 · ${e.tool==='query_seats'?'空椅（含预留）':'可选座位'}，当前数据见座位概览</small>`+data.map(s=>`<div class="result">${meter(s.floor+s.area,s.available_seats,s.total_seats)}</div>`).join('')+'<button data-page="seats">查看区域分布 ↗</button>';
    n.insertAdjacentHTML('beforeend',html);
  }
  const b=document.createElement('button');b.textContent=`本轮轨迹 · ${t.ms} ms`;b.onclick=()=>{trace(t);if(innerWidth<761)$('trace').scrollIntoView()};n.append(b);
  if(Array.isArray(t.suggestions)&&t.suggestions.length){const follow=document.createElement('div');follow.className='followups';t.suggestions.forEach(q=>{const button=document.createElement('button');button.textContent=q;button.dataset.ask=q;follow.append(button)});n.append(follow)}
  if(allowAction&&t.seat_action){const action=t.seat_action;const button=document.createElement('button');button.className='seat-action';button.textContent=action.action==='seat'?'前往场景入座':'前往场景离座';button.onclick=()=>{sessionStorage.setItem('zy.pendingSeat.'+db.scope,JSON.stringify(action));location.href='/'};n.append(button)}
}
function recent(){
  $('recent').innerHTML=[...db.rooms].reverse().map(r=>`<button data-room="${r.id}" class="${r.id===room?.id?'active':''}">${esc(r.turns[0]?.question||'新对话')}</button>`).join('')||'<small>　暂无对话</small>';
  $('current').textContent=room?.model||db.profiles[mode]?.model||labels.local;
  $('download').disabled=$('delete').disabled=!room;
}
function openRoom(r,explicit=true){if(busy)return toast('请等待本轮完成');if(r&&!compatible(r))return toast('运行模式或接口版本不同，请切换回原设置或新建对话');room=r;roomSnapshot=safeJSON(r||null);if(explicit)rememberRoom(r?.id);recent();if(explicit)show('chat');const feed=$('feed');feed.innerHTML='';
  if(!r)feed.innerHTML=`<div class="welcome"><img src="/static/desk.svg" alt=""><h1>想从哪一层开始探索？</h1><p>三层阅览室共 72 席，座位和开放状态与虚拟场景同步。也可以查找馆藏、了解借阅规则，或让助手帮你规划一次自习。</p><div class="chips">${['当前房间还有多少空位？','全馆哪里人少？','推荐几本计算机入门书','给我制定一周历史阅读计划，每天半小时'].map(q=>`<button data-ask="${q}">${q} ↗</button>`).join('')}</div></div>`;
  else for(const t of r.turns){bubble('user',t.question);finish(bubble('bot',''),t,false)}
  trace(r?.turns.at(-1));feed.scrollTop=feed.scrollHeight;
}
$('new').onclick=()=>openRoom(null);
$('download').onclick=()=>download('知阅对话',{mode:room.mode,model:room.model,turns:room.turns});
$('delete').onclick=async()=>{if(busy||!room||!confirm('删除当前对话及上下文？'))return;try{const id=room.id;await post('delete',{room:id});db.rooms=db.rooms.filter(r=>r.id!==id);openRoom(null)}catch(e){toast(e.message)}};
const input=document.querySelector('textarea');
let checkingChat=false;
async function ask(text){if(!text.trim()||busy||checkingChat)return;
  checkingChat=true;
  try{const latest=await get('start');db.profiles=latest.profiles;const next=preference.readMode(db.profiles);
    if(next!==mode||(room&&!compatible(room))){mode=next;rememberRoom(null);openRoom(null,false)}
    applyLive(latest);
  }catch(e){toast('无法核对当前接口设置：'+e.message);return}finally{checkingChat=false}
  if(busy)return;
  if(room&&!compatible(room))return toast('接口已变更，请新建对话');
  show('chat');busy=true;$('send').disabled=true;input.value='';document.querySelector('.welcome')?.remove();bubble('user',text);
  const n=bubble('bot','正在请求…'),feed=$('feed'),t={answer:'',trace:[]};feed.scrollTop=feed.scrollHeight;trace(t);
  const version=db.profiles[mode]?.version??null;
  try{await post('chat',{message:text,mode,version,room:room?.id,floorIndex,...occupancy.payload(occupancy.readSeats(db.scope))},e=>{
    if(e.type==='done'){
      inventoryEpoch++;
      if(!room){room={id:e.room,mode,model:db.profiles[mode]?.model||null,version,turns:[]};db.rooms.push(room)}
      room.turns.push(e.turn);db.rooms=db.rooms.filter(r=>r.id!==room.id);db.rooms.push(room);roomSnapshot=safeJSON(room);rememberRoom(room.id);recent();finish(n,e.turn,true);trace(e.turn);
    }else if(e.type==='delta'){t.answer+=e.text;n.textContent=t.answer}
    else{if(e.type==='reset')t.answer='';t.trace.push(e);trace(t);if(!t.answer)n.textContent=e.label||`正在执行 ${e.tool}…`}
    feed.scrollTop=feed.scrollHeight;
  })}catch(e){n.textContent='请求未完成：'+e.message;$('trace').textContent=e.message}
  finally{busy=false;await syncMode?.();$('send').disabled=false;input.focus();refreshLoans()}
}
$('ask').onsubmit=e=>{e.preventDefault();ask(input.value)};
input.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();ask(input.value)}};
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;const a=b.dataset;
  if('close' in a)b.closest('dialog').close();
  if(a.page)show(a.page);
  if(a.floor!==undefined)setFloor(a.floor);
  if(a.room)openRoom(db.rooms.find(r=>r.id===a.room));
  if(a.ask){$('detail').close();ask(a.ask)}
  if(a.book&&db.books[Number(a.book)])bookInfo(db.books[Number(a.book)]);
  if(a.loan){$('detail').close();if(a.loan==='borrow'&&(!db.books.some(x=>x.title===a.title&&x.available_copies&&!['damaged','repair','reference'].includes(x.status))))return toast('该书当前不可借阅。');prepareLoan(a.loan,a.title)}
  if(a.author){$('detail').close();$('query').value=a.author;$('tag').value='';$('available').checked=false;page=1;shelf();show('books')}
});
function fillSettings(){const name=$('provider').value,p=db.profiles[name];$('online').hidden=$('online').disabled=!p;$('base').value=p?.base||'';$('base').readOnly=name==='deepseek';$('key').value='';$('key').placeholder=p?.configured?'已加密保存，留空沿用':'填写该地址专用密钥';$('model').value=p?.model||'';$('models').replaceChildren();$('feedback').textContent=''}
$('base').oninput=()=>{$('key').value='';$('key').placeholder='地址改变，请重新填写密钥';$('models').replaceChildren()};
for(const button of all('.settings'))button.onclick=()=>{if(busy)return toast('请等待本轮完成');$('provider').value=mode;fillSettings();$('config').showModal()};
$('provider').onchange=fillSettings;$('config').onclose=()=>{$('key').value=''};
async function configure(action){const name=$('provider').value;
  const body={mode:name,key:$('key').value,model:$('model').value,base:$('base').value};
  if(action==='test'&&!confirm('将在线发送三楼座位查询，可能产生费用。继续？'))return;
  const controls=all('#config button,#config input,#config select');controls.forEach(b=>b.disabled=true);$('config').oncancel=e=>e.preventDefault();$('feedback').textContent='正在处理…';
  try{const result=name==='local'?{}:await post('config/'+action,body);
    if(action==='save'){
      const updated=await (await fetch('/api/start')).json();if(updated.error)throw Error(updated.error);
      db.profiles=updated.profiles;preference.saveMode(name,db.profiles);mode=name;$('config').close();openRoom(null);return;
    }
    if(action==='models'){$('models').replaceChildren(...result.models.map(m=>new Option(m,m)));$('feedback').textContent=`已获取 ${result.models.length} 个模型，清空模型输入框后选择或手动输入。`}
    else $('feedback').textContent=result.message;
  }catch(e){$('feedback').textContent=e.message+' 可手动填写模型 ID。'}finally{controls.forEach(b=>b.disabled=false);$('config').oncancel=null}
}
$('list').onclick=()=>configure('models');$('test').onclick=()=>configure('test');$('settingsForm').onsubmit=e=>{e.preventDefault();configure('save')};
window.addEventListener('DOMContentLoaded',async()=>{try{db=await (await fetch('/api/start')).json();if(db.error)throw Error(db.error);preference=await import('/static/preference.js');mode=preference.readMode(db.profiles);
  syncMode=preference.watchMode((profiles,next)=>{
    if(busy)return false;
    db.profiles=profiles;
    if(mode!==next || (room&&room.version!==(profiles[next]?.version??null))){rememberRoom(null);mode=next;openRoom(null,false);toast('运行模式已更新，旧对话保留在最近对话中。')}
    mode=next;recent();
  });
  occupancy=await import('/static/occupancy.js');
  $('floorSelect').onchange=()=>setFloor($('floorSelect').value);
  theme(localStorage.getItem('theme')==='dark');restoreFloor();syncSeats(true);openRoom(null,false);restoreRoom();refreshLoans();refreshLive();
  window.addEventListener('storage',e=>{if(e.key==='zhiyue.301.'+db.scope)syncSeats()});
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)syncSeats()});
  setInterval(()=>refreshLive(),2000);
  const resume=async()=>{if(document.hidden)return;await syncMode?.();await refreshLive(true);restoreRoom();refreshLoans()};
  window.addEventListener('focus',resume);document.addEventListener('visibilitychange',resume);
  window.addEventListener('storage',async e=>{if(e.key===floorKey()&&e.newValue!==null)setFloor(e.newValue,false);if(!e.key||e.key===storageKey('room')){await refreshLive();restoreRoom()}if(!e.key||e.key===storageKey('inventory')){inventoryEpoch++;refreshLive();refreshLoans()}});}catch(e){toast('初始化失败：'+e.message);console.error(e)}});
