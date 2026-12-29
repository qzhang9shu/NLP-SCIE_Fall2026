const $=id=>document.getElementById(id), all=s=>document.querySelectorAll(s);
const esc=s=>String(s).replace(/[&<>"']/g,c=>`&#${c.charCodeAt(0)};`);
const icon=name=>`<i data-lucide="${name}"></i>`;
const icons=()=>lucide.createIcons();
const labels={local:'离线规则',deepseek:'DeepSeek',custom:'自定义'};
let db,room,busy=false,page=1,seatChart,toastTimer;
let mode=sessionStorage.getItem('mode')||'local';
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
  const blob=new Blob([csv?'﻿'+data:JSON.stringify(data,null,2)],{type:csv?'text/csv;charset=utf-8':'application/json'});
  const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download=`${name}-${Date.now()}.${csv?'csv':'json'}`;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),3000);
}
function show(name){
  for(const s of all('main section'))s.hidden=s.id!==name;
  for(const b of all('nav button')){b.classList.toggle('active',b.dataset.page===name);if(b.dataset.page===name)$('heading').textContent=b.textContent}
  $('stats').hidden=name==='lab';if(innerWidth<=980)document.body.classList.remove('fold');
  if(name==='seats')plotSeats();window.scrollTo(0,0);
}
function theme(dark){document.documentElement.classList.toggle('dark',dark);localStorage.setItem('theme',dark?'dark':'light');$('theme').innerHTML=icon(dark?'sun':'moon');icons();Chart.defaults.color=dark?'#b7cec4':'#596b65';for(const c of Object.values(Chart.instances))c.update()}
$('theme').onclick=()=>theme(!document.documentElement.classList.contains('dark'));
$('menu').onclick=$('shade').onclick=()=>document.body.classList.toggle('fold');
const stat=(label,value,symbol)=>`<div class="stat">${symbol?`<span>${icon(symbol)}</span>`:''}<div><small>${esc(label)}</small><b>${esc(value)}</b></div></div>`;
const tone=p=>p>=50?'var(--green)':p>=20?'var(--warm)':'var(--red)';
const pct=s=>100*s.available_seats/s.total_seats;
function meter(label,n,total){const p=n*100/total;return `<div class="row">${esc(label)}<div class="spacer"></div><small>${n} / ${total}　${p.toFixed(1)}%</small></div><span class="track"><i style="width:${p}%;--tone:${tone(p)}"></i></span>`}
function overview(){
  const sum=(rows,k)=>rows.reduce((n,r)=>n+r[k],0), free=sum(db.seats,'available_seats'),total=sum(db.seats,'total_seats');
  $('stats').innerHTML=stat('全馆座位',total.toLocaleString(),'armchair')+stat('空余座位',free,'circle-check')+stat('馆藏书目',db.books.length,'book-marked')+stat('全馆空闲率',(free*100/total).toFixed(1)+'%','chart-pie');
  for(const floor of new Set(db.seats.map(s=>s.floor))){
    const seats=db.seats.filter(s=>s.floor===floor),n=sum(seats,'available_seats'),t=sum(seats,'total_seats');
    $('floors').insertAdjacentHTML('beforeend',`<button class="floor" data-ask="${floor}还有多少空位">${meter(floor,n,t)}</button>`);
    $('map').insertAdjacentHTML('beforeend',`<h3>${floor}　<small>${n} 个空位</small></h3><div class="zones">`+seats.map(s=>`<button class="zone" style="--tone:${tone(pct(s))}" data-ask="${floor}${s.area}还有空位吗"><strong>${s.area}</strong><b>${s.available_seats} / ${s.total_seats}</b>${pct(s)>=50?'充足':pct(s)>=20?'适中':'紧张'}</button>`).join('')+'</div>');
  }
  for(const tag of new Set(db.books.flatMap(b=>b.tags)))$('tag').add(new Option(tag,tag));
  shelf();icons();
}
function plotSeats(){if(seatChart)return;const seats=[...db.seats].sort((a,b)=>b.available_seats-a.available_seats);
  seatChart=new Chart($('seatChart'),{type:'bar',data:{labels:seats.map(s=>s.floor+s.area),datasets:[{label:'空位',data:seats.map(s=>s.available_seats),backgroundColor:seats.map(s=>pct(s)>=50?'#249875':pct(s)>=20?'#dc993e':'#d46960'),borderRadius:6}]},options:{maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{y:{beginAtZero:true}}}})}
function bookCard(b){const id=db.books.findIndex(x=>x.title===b.title&&x.author===b.author);const color=['#305c50','#875947','#334966','#9d7541','#596947'][id%5];return `<button class="book" data-book="${id}"><div class="cover" style="--cover:${color}">${esc(b.title.slice(0,16))}</div><span><strong>${esc(b.title)}</strong><small>${esc(b.author)} · ${esc(b.tags.join(' / '))}</small><span class="stock">${b.available_copies?'可借 '+b.available_copies+' 本':'已全部借出'} · 馆藏 ${b.total_copies}</span></span></button>`}
function shelf(){const q=$('query').value.toLowerCase().trim();const list=db.books.filter(b=>(b.title+' '+b.author).toLowerCase().includes(q)&&(!$('tag').value||b.tags.includes($('tag').value))&&(!$('available').checked||b.available_copies));
  if($('sort').selectedIndex)list.sort((a,b)=>b.available_copies-a.available_copies);
  const pages=Math.max(1,Math.ceil(list.length/12));page=Math.min(page,pages);$('count').textContent=`${list.length} 条结果`;
  $('shelf').innerHTML=list.slice((page-1)*12,page*12).map(bookCard).join('')||'没有匹配的图书，请调整筛选条件。';$('pageNo').textContent=`${page} / ${pages}`;$('prev').disabled=page===1;$('next').disabled=page===pages;
}
for(const field of ['query','available','sort','tag'])$(field).oninput=()=>{page=1;shelf()};
$('prev').onclick=()=>{page--;shelf()};$('next').onclick=()=>{page++;shelf()};
function bookInfo(b){$('bookInfo').innerHTML=bookCard(b)+`<p>已借出 ${b.borrowed} 本 · 本地模拟馆藏</p><button data-author="${esc(b.author)}">同作者作品</button><button data-ask="推荐几本${esc(b.tags[0])}书">同类推荐</button>`;if(!$('detail').open)$('detail').showModal()}
function trace(turn){$('trace').innerHTML=turn?turn.trace.map(e=>`<div class="step">${esc(e.label||e.tool)}　<small>+${e.ms} ms</small>${e.type==='tool'?`<details><summary>参数与返回结果</summary><pre>${esc(JSON.stringify({arguments:e.arguments,result:e.result},null,2))}</pre></details>`:''}</div>`).join('')+`<small>${turn.ms==null?'执行中…':`本轮 ${turn.ms} ms · ${turn.tokens??(mode==='local'?0:'未报告')} tokens`}</small>`:'提问后在这里查看实际工具调用和返回结果。'}
function bubble(type,text){const n=document.createElement('div');n.className=type;n.textContent=text;$('feed').append(n);return n}
function finish(n,t){
  n.innerHTML=DOMPurify.sanitize(marked.parse(t.answer,{breaks:true}),{ALLOWED_TAGS:['p','em','strong','ul','li','ol','pre','code','br','table','thead','tbody','tr','td','th','h1','h2','h3','blockquote','hr'],ALLOWED_ATTR:[]});
  for(const e of t.trace){if(!e.result?.success||!Array.isArray(e.result.data))continue;
    const data=e.result.data;let html='';
    if(e.tool==='query_books')html=data.slice(0,3).map(bookCard).join('')+(data.length>3?`<details><summary>其余 ${data.length-3} 本</summary>${data.slice(3).map(bookCard).join('')}</details>`:'');
    if(['query_seats','recommend_seat'].includes(e.tool))html=data.map(s=>`<div class="result">${meter(s.floor+s.area,s.available_seats,s.total_seats)}</div>`).join('')+'<button data-page="seats">查看区域分布 ↗</button>';
    n.insertAdjacentHTML('beforeend',html);
  }
  const b=document.createElement('button');b.textContent=`本轮轨迹 · ${t.ms} ms`;b.onclick=()=>{trace(t);if(innerWidth<761)$('trace').scrollIntoView()};n.append(b);
}
function recent(){
  $('recent').innerHTML=[...db.rooms].reverse().map(r=>`<button data-room="${r.id}" class="${r===room?'active':''}">${esc(r.turns[0].question)}</button>`).join('')||'<small>　暂无对话</small>';
  $('current').textContent=room?.model||db.profiles[mode]?.model||labels.local;
  $('download').disabled=$('delete').disabled=!room;
}
function openRoom(r){if(busy)return toast('请等待本轮完成');room=r;if(r)mode=r.mode;recent();show('chat');const feed=$('feed');feed.innerHTML='';
  if(!r)feed.innerHTML=`<div class="welcome"><img src="/static/desk.svg" alt=""><h1>今天想找座位，还是找本书？</h1><p>我是知阅，可以帮你查空位、找馆藏、了解馆规。</p><div class="chips">${['三楼还有空位吗','哪个区域最空','有《百年孤独》吗','图书馆几点开门'].map(q=>`<button data-ask="${q}">${q} ↗</button>`).join('')}</div></div>`;
  else for(const t of r.turns){bubble('user',t.question);finish(bubble('bot',''),t)}
  trace(r?.turns.at(-1));feed.scrollTop=feed.scrollHeight;
}
$('new').onclick=()=>openRoom(null);
$('download').onclick=()=>download('知阅对话',{mode:room.mode,model:room.model,turns:room.turns});
$('delete').onclick=async()=>{if(busy||!confirm('删除当前对话及上下文？'))return;await post('delete',{room:room.id});db.rooms=db.rooms.filter(r=>r!==room);openRoom(null)};
const input=document.querySelector('textarea');
async function ask(text){if(!text.trim()||busy)return;
  if(room&&room.version!==(db.profiles[mode]?.version??null))return toast('接口已变更，请新建对话');
  show('chat');busy=true;$('send').disabled=true;input.value='';document.querySelector('.welcome')?.remove();bubble('user',text);
  const n=bubble('bot','正在请求…'),feed=$('feed'),t={answer:'',trace:[]};feed.scrollTop=feed.scrollHeight;trace(t);
  const version=db.profiles[mode]?.version??null;
  try{await post('chat',{message:text,mode,version,room:room?.id},e=>{
    if(e.type==='done'){
      if(!room){room={id:e.room,mode,model:db.profiles[mode]?.model||null,version,turns:[]};db.rooms.push(room)}
      room.turns.push(e.turn);recent();finish(n,e.turn);trace(e.turn);
    }else if(e.type==='delta'){t.answer+=e.text;n.textContent=t.answer}
    else{if(e.type==='reset')t.answer='';t.trace.push(e);trace(t);if(!t.answer)n.textContent=e.label||`正在执行 ${e.tool}…`}
    feed.scrollTop=feed.scrollHeight;
  })}catch(e){n.textContent='请求未完成：'+e.message;$('trace').textContent=e.message}
  finally{busy=false;$('send').disabled=false;input.focus()}
}
$('ask').onsubmit=e=>{e.preventDefault();ask(input.value)};
input.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();ask(input.value)}};
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;const a=b.dataset;
  if('close' in a)b.closest('dialog').close();
  if(a.page)show(a.page);
  if(a.room)openRoom(db.rooms.find(r=>r.id===a.room));
  if(a.ask){$('detail').close();ask(a.ask)}
  if(a.book)bookInfo(db.books[Number(a.book)]);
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
      db.profiles=updated.profiles;mode=name;sessionStorage.setItem('mode',name);$('config').close();openRoom(null);return;
    }
    if(action==='models'){$('models').replaceChildren(...result.models.map(m=>new Option(m,m)));$('feedback').textContent=`已获取 ${result.models.length} 个模型，清空模型输入框后选择或手动输入。`}
    else $('feedback').textContent=result.message;
  }catch(e){$('feedback').textContent=e.message+' 可手动填写模型 ID。'}finally{controls.forEach(b=>b.disabled=false);$('config').oncancel=null}
}
$('list').onclick=()=>configure('models');$('test').onclick=()=>configure('test');$('settingsForm').onsubmit=e=>{e.preventDefault();configure('save')};
window.addEventListener('DOMContentLoaded',async()=>{try{db=await (await fetch('/api/start')).json();if(db.error)throw Error(db.error);if(!db.profiles[mode]?.version)mode='local';theme(localStorage.getItem('theme')==='dark');overview();openRoom(null);setupLab()}catch(e){toast('初始化失败：'+e.message);console.error(e)}});
