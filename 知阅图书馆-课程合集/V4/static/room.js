import * as T from './vendor/three.js';

import {aggregate as combine,seatVersion} from './occupancy.js';
import {simulation} from './visitors.js';
export function createRoom(stage, click, hooks) {
  const sceneNames=['一楼101阅览室 · 24席','二楼201阅览室 · 24席','三楼301综合阅览室 · 24席'];
  stage.setAttribute('aria-label',sceneNames[2]);
  const scene=new T.Scene(), camera=new T.OrthographicCamera(-10,10,8,-8,.1,90);
  const renderer=new T.WebGLRenderer({alpha:true,antialias:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,1.75));
  renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFSoftShadowMap;
  stage.replaceChildren(renderer.domElement);
  camera.position.set(0,23,27);camera.lookAt(0,.8,0);
  scene.add(new T.HemisphereLight(0xfff9ee,0xffe5c7,1.85));
  const sun=new T.DirectionalLight(0xfff4dc,2.05);sun.position.set(-7,15,6);sun.castShadow=true;
  Object.assign(sun.shadow.camera,{left:-13,right:13,top:13,bottom:-13,near:.1,far:42});sun.shadow.mapSize.set(2048,2048);sun.shadow.normalBias=.023;scene.add(sun);
  const wood=0xc59160,oak=0xe5bb86,white=0xfff8e8,green=0x2c725a,ink=0x302833;
  const colors=[0xc65e43,0x2f7867,0x617a9b,0xf5cb74,0xf3e6c6,0x885152,0x809c75];
  const cube=new T.BoxGeometry(),sphere=new T.SphereGeometry(.5,20,14),cyl=new T.CylinderGeometry(.5,.5,1,24),mats=new Map();
  function group(parent,x=0,y=0,z=0){const g=new T.Group();parent.add(g);g.position.set(x,y,z);return g}
  function part(parent,geo,c,x,y,z,w,h,d){if(!mats.has(c))mats.set(c,new T.MeshStandardMaterial({color:c,roughness:.8}));const m=new T.Mesh(geo,mats.get(c));m.scale.set(w,h,d);m.position.set(x,y,z);m.castShadow=m.receiveShadow=true;parent.add(m);return m}
  const box=(g,...a)=>part(g,cube,...a),ball=(g,...a)=>part(g,sphere,...a),tube=(g,...a)=>part(g,cyl,...a);
  const tags={},objects={},spots={},pick=[],readers=[],lamps=[];
  const floorNames=['一楼101阅览室','二楼201阅览室','三楼301综合阅览室'];let activeFloor=2;
  const roomTitle=document.createElement('span');roomTitle.className='tag';roomTitle.textContent=floorNames[activeFloor]+' · 24席';stage.append(roomTitle);
  tags.roomTitle={el:roomTitle,p:new T.Vector3(0,3.8,-6.24)};
  function target(id,obj,y,label,spot){
    obj.userData.id=id;objects[id]=obj;pick.push(obj);spots[id]=spot;
    const el=document.createElement('button');el.className='tag';el.textContent=label;el.onclick=()=>click(id);stage.append(el);
    tags[id]={el,p:new T.Vector3(obj.position.x,y,obj.position.z)};
    if(id==='desk'||id==='return')tags[id].p.set(obj.position.x,.46,5.75);
    if(/^[ABCD]$/.test(id))tags[id].p.set(Math.sign(obj.position.x)*7.28,1.25,obj.position.z);
  }
  box(scene,0xd3b78e,0,-.32,0,18.6,.45,12.8);
  for(let i=0;i<24;i++)box(scene,[0xf6e6c9,0xf9ebd2,0xf5e3c8][i%3],0,-.065,-6.095+i*.53,18.45,.125,.526).castShadow=false;
  box(scene,0xefe8d3,0,1.6,-6.24,18.4,3.2,.18);
  for(const x of [-9.1,9.1]){box(scene,white,x,.33,0,.19,.66,12.5);box(scene,oak,x,.7,0,.25,.09,12.5)}
  box(scene,0x94ac96,0,.012,1.7,2.25,.024,9.2);
  for(const x of [-1,1])box(scene,0xf6e7be,x,.03,1.7,.04,.01,9.2);
  for(let i=0;i<3;i++){box(scene,wood,0,-.12-i*.14,6.45+i*.29,3.3,.18,.32)}
  function plant(x,z,scale=1){const g=group(scene,x,0,z);g.scale.setScalar(scale);tube(g,0xc87b55,0,.32,0,.72,.64,.72);tube(g,0x9a6646,0,.63,0,.64,.04,.64);for(let j=0;j<8;j++){const l=group(g);l.rotation.y=j*2.4;ball(l,[0x33745a,0x739c57,0x518856][j%3],.25,1+j%3*.14,0,.37,1.25,.24).rotation.z=-.4-j%4*.16}}
  for(const x of [-8.32,8.32]){plant(x,-4.9);plant(x,0,.76);plant(x,5,.93)}
  let seed=103;const rand=()=> (seed=seed*16807%2147483647)/2147483647;
  for(let i=0;i<3;i++){
    const x=(i-1)*5.25,g=group(scene,x,0,-5.49);
    target('s'+i,g,3.38,['文学与艺术','历史与人文','科学与技术'][i],[x,-3.65]);
    box(g,0x92623f,0,1.41,-.42,4.72,2.82,.1);
    for(const a of [-2.34,0,2.34])box(g,wood,a,1.47,0,.13,2.94,.92);
    for(let row=0;row<=4;row++){
      const y=.15+row*.69;box(g,oak,0,y,0,4.84,.105,1);
      if(row===4)break;
      for(const side of [-2.23,.095]){let a=side;while(a<side+1.97){const h=.38+rand()*.19,w=.108+rand()*.14;box(g,colors[Math.floor(rand()*7)],a+w/2,y+.055+h/2,.04,w,h,.58);if(rand()>.52)box(g,white,a+w/2,y+.15,.335,w*.8,.023,.02).castShadow=false;a+=w+.017}}
    }
  }
  function animal(parent,x,z,fur,scarf,kind){
    const g=group(parent,x,0,z),body=group(g),feet=[];
    for(const s of [-1,1]){
      feet.push(ball(g,fur,s*.18,.15,.04,.29,.29,.43));
      ball(body,fur,s*.37,.62,.07,.23,.49,.28).rotation.z=s*.22;
      ball(body,fur,s*.29,kind==='bunny'?1.72:1.52,0,.29,kind==='bunny'?.8:.36,.23).rotation.z=-s*.19;
      ball(body,0xe6a888,s*.29,kind==='bunny'?1.78:1.555,.085,.15,kind==='bunny'?.54:.18,.1);
    }
    ball(body,scarf,0,.61,0,.78,.89,.72);ball(body,white,0,.56,.29,.44,.48,.13);
    ball(body,fur,0,1.24,0,1.03,.92,.91);ball(body,scarf,0,.899,0,.91,.19,.84);
    box(body,scarf,.24,.72,.37,.15,.38,.08).rotation.z=.28;
    ball(body,white,0,1.15,.41,.4,.25,.13);ball(body,ink,0,1.206,.49,.105,.076,.055);
    for(const s of [-1,1]){ball(body,ink,s*.192,1.32,.422,.091,.122,.054);ball(body,white,s*.19,1.342,.45,.029,.028,.017);ball(body,0xec997b,s*.296,1.209,.37,.13,.056,.04)}
    const book=group(body,0,.66,.52);box(book,0xb54731,0,0,0,.62,.45,.12);box(book,white,0,.224,0,.57,.012,.09);box(book,0xf1c873,0,.06,.064,.39,.038,.01);book.visible=false;
    return {g,body,feet,book};
  }
  function chair(g,x,z){const s=z<0?-1:1;box(g,green,x,.53,z,.83,.15,.71);box(g,green,x,.91,z+s*.34,.82,.71,.13);for(const dx of [-.29,.29])for(const dz of [-.24,.24])box(g,wood,x+dx,.26,z+dz,.075,.52,.075)}
  function lamp(g,x,z){tube(g,0x846240,x,1.1,z,.38,.05,.38);tube(g,0x99794d,x,1.38,z,.06,.59,.06);ball(g,green,x,1.66,z,.64,.34,.47);tube(g,0xffce78,x,1.58,z,.53,.045,.39)}
  for(let i=0;i<4;i++){
    const x=i%2?4.9:-4.9,z=i<2?-1.91:1.59,g=group(scene,x,0,z);
    target('ABCD'[i],g,2.22,'', [Math.sign(x)*1.8,z]);
    const rug=box(g,0xd4c5a5,0,.016,0,5.65,.025,3.02);rug.material=rug.material.clone();lamps.push(rug);
    box(g,oak,0,1,0,4.76,.15,1.33);box(g,wood,0,.85,0,4.46,.19,1.1);
    for(const a of [-2.11,2.11])for(const b of [-.48,.48])box(g,wood,a,.45,b,.13,.9,.13);
    const list=[];
    for(const a of [-1.45,0,1.45])for(const b of [-1.08,1.08]){
      chair(g,a,b);
      const held=tube(g,0xffb431,a,.68,b,.49,.13,.49);held.visible=false;list.push(held);
      const seat=group(g,a,.72,b);seat.userData.chair=[x+a,z+b];
      const proxy=box(seat,white,0,0,0,.97,1.22,.78);proxy.material=new T.MeshBasicMaterial({visible:false});proxy.castShadow=false;
      box(g,white,a,1.09,b*.333,.58,.034,.39).rotation.y=rand()*.24;box(g,wood,a,1.11,b*.333,.017,.012,.35)
    }readers.push(list);lamp(g,-.74,0);lamp(g,.74,0);
  }
  const desk=group(scene,-4.6,0,5.05);target('desk',desk,2.1,'借阅服务台',[-2,4.6]);
  box(desk,green,0,.59,0,4.35,1.18,1.2);box(desk,oak,0,1.24,0,4.55,.15,1.4);
  for(let i=-9;i<=9;i++)box(desk,0x529477,i*.215,.58,.603,.032,1.07,.027);
  box(desk,ink,-1.25,1.65,0,.12,.69,.1);box(desk,0x444a48,-1.25,1.99,0,1.18,.75,.12);box(desk,0xb9dacc,-1.25,2,.067,1.05,.6,.02);
  for(let i=0;i<4;i++)box(desk,colors[i],1.38,1.38+i*.12,.13,.69,.113,.51).rotation.y=.12*i;
  const clerk=animal(scene,-4.48,3.99,0xfff2da,0xd38c42,'bunny');clerk.g.position.y=.56;
  const ret=group(scene,4.91,0,5.06);target('return',ret,1.86,'还书处',[2.64,4.84]);
  box(ret,0xc8764d,0,.68,0,2.5,1.36,1.28);box(ret,oak,0,1.4,0,2.67,.12,1.42);box(ret,0x563d2d,0,1.05,.649,1.55,.19,.035);box(ret,white,0,.58,.65,.65,.4,.05);plant(6.82,4.96,.82);
  const actor=animal(scene,0,3.65,0xc88c56,0x2a7760,'bear');actor.g.scale.setScalar(1.12);
  const bubble=document.createElement('div');bubble.className='tag speech';stage.append(bubble);
  let text='你好，我是小栗',queue=[],selected='',zoom=1,last=0,until=0;
  function resize(){const w=stage.clientWidth,h=stage.clientHeight;if(!w||!h)return;renderer.setSize(w,h,false);const width=Math.max(19.9,12.8*w/h)/zoom;camera.left=-width/2;camera.right=width/2;camera.top=width*h/w/2;camera.bottom=-camera.top;camera.updateProjectionMatrix()}
  new ResizeObserver(resize).observe(stage);resize();
  const marker=document.createElement('div');marker.className='tag speech mine';marker.textContent='你';stage.append(marker);
  // Only the visible room needs meshes. All three state machines keep running.
  const sims=[],avatars=[];
  function aggregate(){
    const rooms=sims.map(s=>s.snapshot());
    return rooms.length===3&&rooms.every(Boolean)?combine(rooms,activeFloor):null;
  }
  let previous='';
  function publishAll(){
    const snapshot=aggregate();if(!snapshot)return;
    const signature=JSON.stringify([snapshot.chairs,snapshot.opened,activeFloor,...snapshot.rooms.map(r=>[r.readers,r.paused])]);
    if(previous===signature)return;
    stage.dataset.snapshot=seatVersion(snapshot);
    localStorage.setItem('zhiyue.301.'+hooks.scope,JSON.stringify({version:1,rooms:snapshot.rooms,activeRoom:activeFloor}));
    previous=signature;hooks.publish?.(snapshot);
  }
  function make(i){
    if(!avatars[i]){
      const a=animal(scene,0,0,i?[0x936749,0xdba274,0xf7e5c3,0x948b81][i%4]:0xfff0d2,i?colors[i%7]:0x377ac8,i%3?'bear':'bunny');
      pick.push(a.g);avatars.push(a);
    }
    return avatars[i];
  }
  for(let floor=0;floor<3;floor++){
    sims.push(simulation({...hooks,roomIndex:floor,isActive:()=>activeFloor===floor,publish:publishAll,make,
      clock(i,l,counts,log,player,snapshot){
        if(floor!==activeFloor)return;
        for(let j=0;j<4;j++){
          const tag=tags['ABCD'[j]].el;
          tag.textContent=`${'ABCD'[j]}区 · 空 ${counts[j]}/6`+(snapshot.reserved[j]?` · 留 ${snapshot.reserved[j]}`:'');
          readers[j].forEach((m,k)=>m.visible=snapshot.chairs[6*j+k]==='reserved');
        }
        hooks.clock?.(floor,l,counts,log,player,snapshot);
      }}));
  }
  const active=()=>sims[activeFloor];
  function floor(i){
    if(!Number.isInteger(i)||i<0||i>2)return;
    if(activeFloor!==i){
      if(active().player?.seat)active().stand();
      for(const avatar of avatars)avatar.g.visible=false;
      activeFloor=i;selected='';queue=[];actor.g.position.set(0,0,3.65);actor.book.visible=false;text='欢迎来到'+floorNames[i];
    }
    roomTitle.textContent=sceneNames[i];stage.setAttribute('aria-label',sceneNames[i]);
    active().change();publishAll();
  }
  const ready=Promise.all(sims.map(s=>s.ready)).then(()=>{
    for(const s of sims)if(s!==active()&&s.player?.seat)s.stand();
    publishAll();
  });
  const sim={ready,snapshot:aggregate,seat:area=>active().seat(area),stand:()=>active().stand(),
    controls:a=>active().controls(a),setRate:n=>active().setRate(n),get log(){return active().log},
    setBooks:list=>sims.forEach(s=>s.setBooks(list)),floor,change:()=>active().change(),
    person:p=>active().person(p),click:(x,z)=>active().click(x,z),update:dt=>active().update(dt),
    dispose:()=>sims.forEach(s=>s.dispose())};
  const ray=new T.Raycaster(),ground=new T.Plane(new T.Vector3(0,1,0),0);
  function hit(e){const rect=stage.getBoundingClientRect();ray.setFromCamera(new T.Vector2((e.clientX-rect.left)/rect.width*2-1,1-(e.clientY-rect.top)/rect.height*2),camera);
    let o=ray.intersectObjects(pick.filter(g=>g.visible),true).find(h=>h.object.visible&&h.object.parent.visible)?.object;
    while(o&&!o.userData.id&&!o.userData.person&&!o.userData.chair)o=o.parent;
    if(o?.userData.chair)return sim.click(...o.userData.chair);
    if(o?.userData.person)return sim.person(o.userData.person);
    if(o?.userData.id&&!/^[ABCD]$/.test(o.userData.id))return click(o.userData.id);
    const p=ray.ray.intersectPlane(ground,new T.Vector3());if(p)sim.click(p.x,p.z);
  }
  renderer.domElement.style.cursor='pointer';renderer.domElement.onclick=hit;
  for(const [x,label] of [[-.66,'出 ↑'],[.66,'入 ↑']]){const el=document.createElement('span');el.className='tag gate';el.textContent=x<0?'↓ 出':'↑ 入';stage.append(el);tags[label]={el,p:new T.Vector3(x,0,6.75)}}
  function place(el,v){const p=v.clone().project(camera);el.style.left=(p.x+1)*50+'%';el.style.top=(1-p.y)*50+'%'}
  function walk(id,label,carry=false,deliver=false){
    const [x,z]=spots[id]||[0,3.65];selected=id;
    for(const key in tags)tags[key].el.classList.toggle('current',key===id);
    const a=actor.g.position;queue=[[0,a.z],[0,z],[x,z,label,carry]];text='这边走…';until=0;actor.book.visible=false;
    if(deliver)queue.push([0,z],[0,4.6],[-2,4.6,'已送到借阅台',false]);
  }
  function frame(ms){requestAnimationFrame(frame);if(document.hidden||ms-last<32)return;
    const dt=Math.min(.09,(ms-last)/1000);last=ms;const t=ms/1000,g=actor.g;
    const moving=queue.length&&ms>=until;
    if(moving){const [x,z,label,carry]=queue[0],a=g.position,dx=x-a.x,dz=z-a.z,d=Math.hypot(dx,dz),step=dt*5.3;
      if(d<=step){a.set(x,0,z);queue.shift();if(label){text=label;actor.book.visible=!!carry;until=ms+900;g.rotation.y=0}}
      else{a.x+=dx/d*step;a.z+=dz/d*step;g.rotation.y=Math.atan2(dx,dz)}
    }
    actor.body.position.y=moving?.085*Math.abs(Math.sin(t*12)):.028*Math.sin(t*3);actor.feet.forEach((f,i)=>f.position.z=.04+(moving?.16*Math.sin(t*12+i*Math.PI):0));
    clerk.body.rotation.y=.16*Math.sin(t*1.6);const pos=sim.update(dt);place(marker,new T.Vector3(pos[0],2.14,pos[1]));
    lamps.forEach((r,i)=>r.material.color.set(selected==='ABCD'[i]?0x8bc395:[0xb8d2cc,0xd7b9a3,0xd4c5a5][activeFloor]));
    renderer.render(scene,camera);for(const {el,p} of Object.values(tags))place(el,p);
    bubble.textContent=text;place(bubble,g.position.clone().add(new T.Vector3(0,2.38,0)));
  }requestAnimationFrame(frame);
window.addEventListener('zy-seat',e=>{const d=e.detail||{};if(d.index!==activeFloor)return;if(d.action==='stand')sim.stand();else if(d.action==='seat'&&(d.area===null||'ABCD'.includes(d.area)))sim.seat(d.area||undefined)});
  return {walk,sim,zoom(delta){zoom=delta?Math.max(.75,Math.min(1.45,zoom+delta)):1;resize()},floor(i){sim.floor(i)}};
}
