// The same committed positions drive WebGL, the dashboard and chat snapshots.
export function occupancy(state) {
  const seated=[0,0,0,0], reserved=[0,0,0,0], chairs=Array(24).fill('free');
  const readers=[state.player,...state.people];
  for(const p of readers){
    if(!Number.isInteger(p.seat)||state.seats[p.seat]?.owner!==p.id)continue;
    const status=p.state==='阅读中'?'seated':'reserved';
    chairs[p.seat]=status;
    (status==='seated'?seated:reserved)[Math.floor(p.seat/6)]++;
  }
  const free=seated.map(n=>6-n),held=reserved.reduce((a,b)=>a+b),open=state.open;
  const available=free.map((n,i)=>open?n-reserved[i]:0);
  const sitting=seated.reduce((a,b)=>a+b);
  return {seated,reserved,chairs,free,available,sitting,held,readers:readers.length,
    standing:readers.length-sitting,open,paused:state.paused,revision:state.revision};
}
export function describe(s){
  const room=s.rooms?.[s.activeRoom??2];
  if(room)return `全馆读者 ${s.readers}（含你） · 已坐 ${s.sitting} · 未坐 ${s.standing}　｜　空椅 ${s.free.reduce((a,b)=>a+b,0)} · 预留 ${s.held} · 可选 ${s.available.reduce((a,b)=>a+b,0)}\n${['一楼101','二楼201','三楼301'].map((name,i)=>{const r=s.rooms[i];return `${name}：已坐 ${r.sitting} · 预留 ${r.held} · 可选 ${r.available.reduce((a,b)=>a+b,0)}${r.open?'':'（闭馆）'}`}).join('　｜　')}`;
  return `读者 ${s.readers}（含你） · 已坐 ${s.sitting} · 未坐 ${s.standing}　｜　空椅 ${24-s.sitting} · 预留 ${s.held} · 可选 ${s.open?24-s.sitting-s.held:0}${s.open?'':'（闭馆）'}`;
}
export function readSeats(scope){
  const raw=localStorage.getItem('zhiyue.301.'+scope);
  if(!raw)return null;
  const state=JSON.parse(raw);
  if(state.version!==1)return null;
  if(Array.isArray(state.rooms))return aggregate(state.rooms.map(r=>r&&Array.isArray(r.seated)?r:r&&r.seats?.length===24?occupancy(r):emptyRoom()),state.activeRoom);
  if(state.seats?.length===24)return aggregate([emptyRoom(),emptyRoom(),occupancy(state)]);
  return null;
}
function emptyRoom(){return {seated:Array(4).fill(0),reserved:Array(4).fill(0),chairs:Array(24).fill('free'),free:Array(4).fill(6),available:Array(4).fill(0),sitting:0,held:0,readers:0,standing:0,open:false,paused:false}}
export function aggregate(rooms,activeRoom=2){
  while(rooms.length<3)rooms.push(emptyRoom());
  const per=rooms.slice(0,3),flatten=key=>per.flatMap(r=>r[key]||Array(4).fill(0));
  const seated=flatten('seated'),reserved=flatten('reserved'),free=flatten('free'),available=flatten('available');
  const hasPlayer=per.some(r=>r.readers>0),readers=per.reduce((n,r)=>n+r.readers,0)-(hasPlayer?per.filter(r=>r.readers>0).length-1:0);
  const sitting=per.reduce((n,r)=>n+r.sitting,0),held=per.reduce((n,r)=>n+r.held,0);
  return {seated,reserved,free,available,chairs:per.flatMap(r=>r.chairs),sitting,held,readers,standing:Math.max(0,readers-sitting),open:per.some(r=>r.open),opened:per.map(r=>r.open),paused:per.some(r=>r.paused),rooms:per,activeRoom:Number.isInteger(activeRoom)&&activeRoom>=0&&activeRoom<3?activeRoom:2};
}
export function seatVersion(s){
  return s.rooms.map(r=>r.revision).join('-');
}
export function payload(s){return s?{vacancies:s.free,reserved:s.reserved,opened:s.opened}:{};}
