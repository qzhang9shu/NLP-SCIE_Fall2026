import {createRoom} from './room.js';
const $=id=>document.getElementById(id);
const notice=text=>{$('note').textContent=text};
const books=(await (await fetch('/api/start')).json()).books.map(b=>({title:b.title,section:['文学','艺术'].includes(b.tags[0])?0:['科学','计算机','数学','医学','工程'].includes(b.tags[0])?2:1}));
let last;
function clock(i,l,counts,log,player){
  const n=counts.slice(i*4,i*4+4).reduce((a,b)=>a+b,0);
  $('summary').textContent=`可选 ${l.open?n:0} / 24 · ${player.state}`;
  $('closeHall').textContent=l.open?'闭馆':'开馆';
  if(last!==log[0]){last=log[0];$('log').replaceChildren(...log.slice(0,14).map(t=>{const p=document.createElement('p');p.textContent=t;return p}))}
}
try{
  const scene=createRoom($('stage'),id=>{const label={desk:'借阅台',return:'还书处',s0:'文学与艺术',s1:'历史与人文',s2:'科学与技术'}[id]||id+'区';scene.walk(id,label);notice('参观：'+label)}, {books,notice,clock});
  const floors=document.querySelectorAll('#floors button');floors.forEach((b,i)=>b.onclick=()=>{scene.floor(i);floors.forEach(n=>n.classList.toggle('on',n===b))});scene.floor(0);
  for(const id of ['pause','rush','closeHall'])$(id).onclick=()=>{$('pause').textContent=scene.sim.controls(id)?'继续':'暂停'};
  $('seat').onclick=()=>scene.sim.seat();$('stand').onclick=scene.sim.stand;
  $('in').onclick=()=>scene.zoom(.1);$('out').onclick=()=>scene.zoom(-.1);
}catch{notice('请使用支持 WebGL 2 的浏览器或返回工作台。')}
