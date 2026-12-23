"use strict";

function venueArt(plan) {
  const layer = document.createElement("canvas");
  const [w,h] = plan.view_size;
  layer.width = w*2;
  layer.height = h*2;
  const c = layer.getContext("2d");
  c.scale(2,2);
  c.textAlign="center";
  c.textBaseline="middle";
  const rad = a => a * Math.PI / 180;
  function box(x,y,width,height,r,color,edge) {
    c.beginPath(); c.roundRect(x,y,width,height,r);
    c.fillStyle=color; c.fill();
    if (edge) { c.strokeStyle=edge; c.lineWidth=2; c.stroke(); }
  }
  function text(str,x,y,size,color="#34465e") {
    c.font="bold "+size+"px system-ui"; c.fillStyle=color; c.fillText(str,x,y);
  }
  function arc(radius,a,b,width,color) {
    c.beginPath(); c.arc(776,632,radius,rad(a),rad(b),b<a);
    c.lineWidth=width; c.strokeStyle=color; c.stroke();
  }
  if (plan.venue==="study") {
    const palette={A:"#ed9b8e",B:"#6194a6",C:"#f1b870"};
    const wall=new Path2D("M378 630 A398 398 0 0 1 1076 370 L1383 196 L1539 478 L1435 536 V792 H1210 L1148 913 L1082 877 A398 398 0 0 1 444 851 H313 V719 H159 V630 Z");
    c.fillStyle="#fffcf6"; c.fill(wall);
    c.lineWidth=8; c.strokeStyle="#687889"; c.stroke(wall);
    box(164,635,104,80,3,"#dae9f4"); box(273,635,101,80,3,"#dae9f4");
    text("男卫",216,674,25); text("女卫",323,674,25);
    const door = plan.markers.find(m=>m.kind==="gate2");
    for (const {kind,x,y} of plan.markers.filter(m=>m.kind.startsWith("gate"))) {
      c.save(); c.translate(x,y); c.rotate(rad(kind==="gate2"?61:90));
      box(-44,-6,88,12,2,"#fdfaf2"); box(-43,-3,86,6,2,"#51ae92"); c.restore();
    }
    // Outside door 2 the passage turns to the right, along the outer wall.
    c.save();
    c.strokeStyle="#457967"; c.lineWidth=5; c.lineCap="round";
    c.beginPath(); c.moveTo(door.x+9,door.y-5); c.lineTo(1530,315); c.lineTo(1610,462);
    c.setLineDash([11,10]); c.stroke(); c.setLineDash([]);
    c.beginPath(); c.moveTo(1588,451); c.lineTo(1610,466); c.lineTo(1611,441); c.stroke();
    c.restore();
    for (const {x,y,kind,label} of plan.markers.filter(m=>m.x>door.x)) {
      const water=kind==="water";
      box(x-79,y-34,158,68,12,water?"#d8f2e9":"#deedfd",water?"#58a690":"#779bc5");
      text(label,x,y,32,water?"#156451":"#244d77");
    }
    text("2 号门",1330,425,36,"#9f4c38"); text("3 号门",388,789,30,"#9f4c38");
    c.save(); c.translate(1076,370); c.rotate(rad(-29));
    box(0,0,350,28,5,palette.A); c.restore();
    for(const d of plan.desks) arc(d.r,d.start,d.end,d.r===380?26:21,palette[d.zone]);
    box(748,604,56,56,28,palette.C);
    for(const a of [-90,-45,45,90,135,225,0,180]) {
      const plant = a%180===0;
      arc(227,a-(plant?9:17),a+(plant?9:17),27,plant?"#c0dfbb":"#e4ded2");
      c.save(); c.translate(776+227*Math.cos(rad(a)),632+227*Math.sin(rad(a)));
      c.rotate(rad(a+90+(a>0 && a<=180?180:0))); text(plant?"花坛":"休息卡座",0,0,17); c.restore();
    }
    for (const [i,z] of ["A","B","C"].entries()) {
      box(1305,905+i*50,49,26,6,palette[z]); text(z+" 区",1400,918+i*50,25);
    }
    for (const [x,y,t] of [[1248,248,"A001"],[852,1065,"A 区"],[764,195,"B 区"],[1154,570,"B 区"],[776,632,"C 区"]]) {
      text(t,x,y,21);
    }
  } else {
    const water=plan.venue==="shuixiu";
    const garden=plan.venue==="yixin", island=plan.venue==="shanming";
    box(15,15,970,700,25,garden?"#fffaf0":island?"#f4f9fc":water?"#fffaf0":"#faf8f3","#98aaba");
    if (garden || island) {
      for (const x of [24,966]) {
        for(let i=0;i<5;i++) box(x,105+i*114,10,89,5,"#85c4d2");
      }
      if(garden) {
        box(388,222,224,320,36,"#ece4d0","#ddcfb3");
        box(402,236,196,292,26,"#dbead6","#b7cfaf");
        for (const [x,y,r] of [[444,295,32],[500,274,23],[552,304,33],[448,463,30],[501,485,26],[548,451,29]]) {
          box(x-r,y-r,2*r,2*r,r,"#96bea0");
          box(x-r+4,y-r+2,r*1.6,r*1.6,r,"#b2d49f");
          box(x-r/2,y-r/2,r,r,r/2,"#cee3aa");
        }
        text("中庭花园",500,382,24,"#386851");
        for (let i=0;i<4;i++) {
          const x=54+i*227;
          box(x,37,210,53,12,i===3?"#f2dcc2":"#cce5d2");
          text(i===3?"餐具回收":"取餐区  0"+(i+1),x+105,64,19,"#355e50");
        }
      } else {
        for(const x of [49,618]) {
          box(x,37,333,48,12,"#dcebf6");
          text(x===49?"西区 · 靠窗双人座":"东区 · 靠窗双人座",x+166,62,19,"#345f7a");
        }
        box(418,48,164,580,34,"#dcebf0","#b1cbd9");
        text("中央取餐岛",500,90,22,"#285576");
        for(let i=0;i<3;i++) {
          const y=131+i*126;
          box(433,y,134,101,15,"#aedbdc");
          for (const x of [444,480,516]) box(x,y+15,31,25,6,"#eff9f7","#85bdbf");
          text("取餐区  0"+(i+1),500,y+69,18,"#265b67");
        }
        box(433,527,134,74,15,"#f5debd");
        text("餐具回收",500,565,20,"#815733");
      }
    } else {
      if (water) {
        for (let x of [25,963]) box(x,100,12,560,5,"#89cddd");
        for (let x of [247,752]) box(x,100,16,560,6,"#d1e5e0");
        text("靠窗双人区",130,113,18); text("靠窗双人区",865,113,18);
        box(745,32,200,53,9,"#f2dcc2"); text("餐具回收",845,59,19);
      } else {
        box(446,102,108,545,12,"#e1ebf3"); text("中央通道",500,375,20);
      }
      for (let i=0;i<3;i++) {
        const x=(water?65:157)+i*227;
        box(x,32,207,54,10,water?"#c7e4dc":"#cddff1");
        text("取餐区  0"+(i+1),x+103,59,19);
      }
    }
    for (const d of plan.desks) {
      const tw=d.capacity===4?68:40;
      box(d.x-tw/2,d.y-14,tw,28,water||island?12:5,island?"#d1e4f8":"#f3d9b3",island?"#89abc5":"#cca676");
      text(d.table,d.x,d.y,14);
    }
    text("入  口",500,686,20,"#287961");
  }
  return layer;
}

const routeColors=["#344fc6","#bf4216","#137060","#8841ae","#c5345f"];
let trip=null;
function showCampus(data=trip) {
  trip=data;
  // Saved previews keep their original path but use the current walking speed.
  if(trip?.id) {
    for(const leg of trip.legs) leg.minutes=Math.ceil(leg.meters/boot.walking_speed);
    trip.minutes=trip.legs.reduce((total,leg)=>total+leg.minutes,0);
  }
  ++refreshId;
  venue="campus";
  layout=details=selected=null;
  setCandidates();
  placeHeader();
  const lines=byId("route-lines"), markers=byId("campus-places"), summary=byId("route-summary");
  lines.replaceChildren(); markers.replaceChildren(); summary.replaceChildren();
  const stops=trip?.stops || [];
  const usedEdges=new Set();
  (trip?.legs||[]).forEach((leg,i)=>{
    const color=routeColors[i];
    // Alternate colours on shared paths so the return leg doesn't hide the outbound leg.
    const segments=[];
    for (let j=1;j<leg.points.length;j++) {
      const a=leg.points[j-1], b=leg.points[j], key=[a.join(","),b.join(",")].sort().join("/");
      const shared=usedEdges.has(key);
      if (segments.at(-1)?.shared!==shared) segments.push({shared,points:[a]});
      segments.at(-1).points.push(b);
      usedEdges.add(key);
    }
    for (const {shared,points} of segments) {
      for (const [stroke,width] of shared?[[color,6]]:[["white",10],[color,6]]) {
        const path=document.createElementNS("http://www.w3.org/2000/svg","polyline");
        path.setAttribute("points",points.map(p=>p.join(",")).join(" "));
        if (shared) path.setAttribute("stroke-dasharray","12 20");
        path.setAttribute("fill","none"); path.setAttribute("stroke",stroke);
        path.setAttribute("stroke-width",width); path.setAttribute("stroke-linejoin","round"); path.setAttribute("stroke-linecap","round");
        lines.append(path);
      }
    }
    const label=element("span","",shortName(leg.source)+" → "+shortName(leg.target)+"  约 "+leg.meters+" 米 · "+leg.minutes+" 分钟");
    label.style.borderColor=color;
    summary.append(label);
  });
  for (const [id,v] of Object.entries(boot.venues)) {
    const visits=stops.filter(s=>s.venue===id && s.status!=="past");
    const pin=button("","campus-pin "+id+(v.bookable?"":" dining"),()=>{
      const stop=visits[0];
      if(stop?.seats.length) locate(stop.seats,mapWindow(stop),stop.seats[0]);
      else enterPlace(id);
    });
    const label=element("span","",shortName(id));
    if(visits.length) label.prepend(element("b","",visits.map(s=>s.index+1).join("/")));
    pin.append(label);
    pin.style.left=v.point[0]/1388*100+"%"; pin.style.top=v.point[1]/1080*100+"%";
    pin.setAttribute("aria-label",v.name); markers.append(pin);
  }
  summary.append(element("strong","",trip?.legs.length?"全程约 "+trip.meters+" 米 · "+trip.minutes+" 分钟":"点击地点查看座位图 · 路程按图中道路估算"));
}
function shortName(id) {
  return {qwc:"钱伟长馆",study:"图书楼",campus:"校园路线"}[id] || boot.venues[id]?.name;
}

function placeHeader() {
  const campus=venue==="campus";
  byId("inside").hidden=campus; byId("campus-view").hidden=!campus;
  document.querySelectorAll("[data-venue]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.venue===venue));
  byId("walk-speed").hidden=!campus;
  byId("venue-hours").hidden=campus;
  byId("speed-value").textContent=boot.walking_speed+" 米/分钟";
  if(!campus) byId("hours").textContent=boot.venues[venue].hours.map(([a,b])=>timeText(a)+"–"+timeText(b)).join(" · ");
  if(campus) return;
  const dining=!boot.venues[venue].bookable;
  document.querySelector(".floor-tabs").hidden=venue!=="qwc";
  byId("map-title").textContent=venue==="study"?"上海大学图书馆 · 24 小时自习室":boot.venues[venue].name;
  byId("start-label").textContent=dining?"到店":"开始";
  byId("start-select").setAttribute("aria-label",dining?"到店时间":"开始时间");
  byId("end-label").hidden=dining;
  document.querySelector(".time-dash").hidden=dining;
  byId("overnight").hidden=venue!=="study";
  byId("mine-count").parentNode.hidden=dining;
  byId("place-info").textContent=dining?"模拟到店空位 · 到店时可能变化":"";
  byId("place-info").hidden=!dining;
  document.querySelectorAll(".facility-legend span:not(#place-info)").forEach(s=>s.hidden=venue!=="qwc");
}
function setupTime(w) {
  const start=byId("start-select"), end=byId("end-select");
  start.replaceChildren(); end.replaceChildren();
  const hours=boot.venues[venue].hours;
  for (const [a,b] of hours) {
    const dining=!boot.venues[venue].bookable;
    for(let i=a;i<b;i+=dining?1:30) {
      makeOption(start,timeText(i));
      if(!dining) makeOption(end,timeText(i+30));
    }
  }
  if(venue==="study") end.insertBefore(new Option("00:00","00:00"),end.firstChild);
  if(!w) {
    const now=boot.now.slice(11,16);
    const first=[...start.options].find(o=>o.value>now);
    const day=first?boot.now.slice(0,10):datePlus(boot.now.slice(0,10),1);
    const t=first?.value||start.options[0].value;
    const m=Number(t.slice(0,2))*60+Number(t.slice(3));
    w={date:day,start:t,end:timeText(Math.min(m+60,hours.find(([a,b])=>a<=m && m<b)[1]))};
  }
  if(w.now) {
    setupTime(null);
  }
  applyWindow(w);
}
async function enterPlace(id,w=null,level=null,clear=true) {
  if(id==="campus") return showCampus();
  if(clear) setCandidates();
  venue=id;
  placeHeader();
  setupTime(w);
  await changeFloor(level || (id==="qwc"?4:1));
}
function artFor(plan) {
  if(plan.venue!=="qwc") return venueArt(plan);
  const walls=plan.outlines.map(p=>new Path2D(p)), walks=plan.passages.map(p=>new Path2D(p.outline));
  const path=new Path2D();
  walls.forEach(p=>path.addPath(p));
  return createFloorArt(plan,walls,walks,path);
}
async function loadPlan(id,f) {
  const key=id+"/"+f;
  if(!layoutCache.has(key)) layoutCache.set(key,api("/api/layout/"+key).catch(e=>{layoutCache.delete(key);throw e;}));
  return layoutCache.get(key);
}
const miniCache=new Map();
async function thumbnail(parent,seat,others=[seat]) {
  const id=seat.venue||"qwc";
  const plan=await loadPlan(id,seat.floor);
  const key=id+seat.floor;
  const [w,h]=plan.view_size;
  if(!miniCache.has(key)) {
    const base=element("canvas"); base.width=320; base.height=Math.round(320*h/w);
    const c=base.getContext("2d"); c.scale(320/w,320/w); c.drawImage(artFor(plan),0,0,w,h);
    c.fillStyle="#657993";
    for(const s of plan.seats) c.fillRect(s.x-4,s.y-4,8,8);
    miniCache.set(key,base);
  }
  const base=miniCache.get(key);
  const mini=element("canvas","thumbnail"); mini.width=base.width; mini.height=base.height;
  const c=mini.getContext("2d"); c.drawImage(base,0,0);
  for(const candidate of others) {
    const s=plan.seats.find(s=>s.id===candidate.id);
    if(!s) continue;
    c.beginPath(); c.arc(s.x*320/w,s.y*320/w,others.length>1?10:15,0,Math.PI*2);
    c.fillStyle="#ff452b"; c.fill(); c.strokeStyle="white"; c.lineWidth=5; c.stroke();
  }
  mini.setAttribute("aria-label",seat.label+"的位置"); parent.append(mini);
}
async function locate(seats,w,seat,list=null,scroll=true) {
  setCandidates(seats,list);
  await focusSeat(seat,w,true);
  if(scroll && window.innerWidth<=820) byId("map-stage").scrollIntoView({block:"center",behavior:"smooth"});
}


function mapWindow(stop) {
  return stop.meal?.window || stop.window;
}

let activeTripView=null;
function walkLabel(leg) {
  return "↓  步行约 "+leg.meters+" 米 · "+leg.minutes+" 分钟"+
    (leg.shortfall?" · 还差 "+leg.shortfall+" 分钟":"");
}

function renderAdvice(list,itinerary) {
  list.querySelector(".advice")?.remove();
  if(itinerary.warnings?.length) {
    const advice=element("aside","advice");
    advice.append(element("strong","", "行程提醒"));
    for(const warning of itinerary.warnings) advice.append(element("p","",warning));
    const more=element("details","extra-options");
    more.append(element("summary","","更多备选方案"));
    for(const [index,suggestion] of itinerary.suggestions.entries()) {
      const titles={meal:"换食堂，保留学习时间",time:"调整时间",space:"增加行程空档",partial:"局部调整 · 仅核验相邻站点"};
      const title=suggestion.kind==="walk"?"少走约 "+suggestion.saved+" 米":titles[suggestion.kind];
      const plan=element("div","proposal");
      plan.append(element("strong","",title));
      if (suggestion.legs?.length) {
        const diff=suggestion.saved<0?" · 多走 "+(-suggestion.saved)+" 米":"";
        plan.append(element("p","", "全程约 "+suggestion.meters+" 米 · "+suggestion.minutes+" 分钟"+diff));
      }
      for(const change of suggestion.changes) {
        const label="第 "+(change.index+1)+" 站 · "+change.name;
        if (change.relaxed?.length) plan.append(element("p","","如可放宽原"+change.relaxed.join("、")+"要求"));
        const btn=button("","proposal-seat",()=>locate(change.seats,mapWindow(change),change.seats[0]));
        const seat=change.seats[0];
        const position=change.meal?seat.table+" 桌 · "+change.seats.map(s=>s.id.split("-")[1]).join(" / "):seat.label.replace(change.name,"").trim();
        btn.append(element("span","",label),element("span","",windowLabel(change.window)));
        btn.append(element("span","",position+" · 查看位置"));
        const legs=suggestion.legs || [];
        const related=legs.filter(l=>[l.from_index,l.to_index].includes(change.index));
        if(related.length) btn.append(element("span","",related.map(l=>(l.to_index===change.index?"前段":"后段")+"步行 "+l.minutes+" 分钟"+(l.slack?"，余 "+l.slack+" 分钟":"")).join(" / ")));
        plan.append(btn);
      }
      (index<2?advice:more).append(plan);
    }
    if(itinerary.suggestions.length>2) advice.append(more);
    list.insertBefore(advice,list.querySelector(".stop"));
  }
}

function tripCards(block,result) {
  const itinerary=result.itinerary;
  const list=element("div","trip-list");
  if(result.plan_id) list.append(savePlanButton(result.plan_id, itinerary));
  activeTripView={itinerary,block,list};
  renderAdvice(list,itinerary);
  for(const stop of itinerary.stops) {
    const row=element("section","stop");
    const leg=itinerary.legs.find(l=>l.to_index===stop.index);
    if(leg) list.append(element("p","walk",walkLabel(leg)));
    const head=element("div","stop-title");
    head.append(element("b","rank",stop.index+1),element("strong","",stop.name));
    row.append(head);
    if(stop.window) row.append(element("p","when",windowLabel(stop.window)));
    if(stop.note) row.append(element("p","",stop.note));
    if(stop.arrival_only && stop.people>1) {
      row.append(element("p","group-info",stop.people+" 人同桌 · "+stop.table_count+" 桌可选，到店时可能变化"));
    }
    const seat=stop.seats[0];
    if(seat) {
      const shown=stop.arrival_only?stop.seats:[seat];
      const target=button("","stop-seat",()=>locate(shown,mapWindow(stop),seat));
      const info=element("span");
      info.append(element("strong","",stop.arrival_only?seat.table+" 桌 · "+shown.map(s=>s.id.split("-")[1]).join(" / "):
          seat.label.replace(stop.name,"").trim()),element("small","",stop.arrival_only?"查看同桌位置":seat.type+" · 邻座最多 "+seat.density+" 人"));
      target.append(info); thumbnail(target,seat,shown).catch(()=>{}); row.append(target);
      if(seat.reasons.length>1) row.append(element("p","",seat.reasons.slice(1).join(" · ")));
      if(!stop.arrival_only && !stop.pending && !stop.booking_error && !stop.window.now) {
        row.append(button("预约该座位","button",()=>manualAction("book",seat.id,stop.window)));
      }
    }
    for(const msg of [stop.message,stop.booking_error]) if(msg) row.append(element("p","stop-error",msg));
    if(["error","full"].includes(stop.status)) {
      const retry=button("重试本站","button station-retry",async()=>{
        retry.disabled=true;
        const active=thread;
        try {
          const latest=await api("/api/itinerary/retry",{thread,index:stop.index});
          if(active!==thread) return;
          block.replaceChildren(); tripCards(block,latest); showCampus(latest.itinerary);
        } catch(e) {notify(e.message);retry.disabled=false;}
      });
      row.append(retry);
    }
    if(stop.alternative) {
      const alt=stop.alternative;
      const alternative=button("备选 · "+alt.name+(itinerary.legs.length?" · 全程约 "+alt.meters+" 米":""),
        "alt",()=>locate(alt.seats,mapWindow(alt),alt.seats[0]));
      alternative.hidden=!!itinerary.warnings?.length;
      row.append(alternative);
    }
    const card=result.confirmations?.find(c=>c.index===stop.index);
    if(card) row.append(confirmationCard(card));
    list.append(row);
  }
  block.append(list);
}

function refreshTripTimes(metrics) {
  if(!metrics || !activeTripView?.block.isConnected) return;
  const {itinerary,block,list}=activeTripView;
  Object.assign(itinerary,metrics);
  renderAdvice(list,itinerary);
  list.querySelectorAll(".walk").forEach((item,i)=>item.textContent=walkLabel(metrics.legs[i]));
  list.querySelectorAll(".alt").forEach(item=>item.hidden=!!metrics.warnings.length);
  const answer=block.querySelector(".answer");
  if(answer) {
    const nodes=document.createTreeWalker(answer,NodeFilter.SHOW_TEXT);
    while(nodes.nextNode()) {
      nodes.currentNode.data=nodes.currentNode.data.replace(/预计步行约 [0-9]+ 米，约 [0-9]+ 分钟/,
        "预计步行约 "+itinerary.meters+" 米，约 "+metrics.minutes+" 分钟");
    }
  }
}

function editWalkingSpeed() {
  if(sending) return notify("请等当前查询完成后再调整步速。");
  const form=element("form","model-form speed-form");
  const label=element("label","","每分钟步行距离（米）");
  const input=element("input");
  Object.assign(input,{id:"speed-input",type:"number",min:"1",max:"300",step:"1",required:true,value:boot.walking_speed});
  label.htmlFor=input.id;
  const options=element("div","speed-options");
  function markSpeed() {
    for(const preset of options.children) preset.setAttribute("aria-pressed",Number(preset.value)===input.valueAsNumber);
  }
  for(const [name,value] of [["慢走",60],["默认",75],["快走",90]]) {
    const preset=button(name+" "+value,"button",()=>{input.value=value;markSpeed();});
    preset.value=value;
    options.append(preset);
  }
  input.oninput=markSpeed;
  markSpeed();
  const help=element("p","","输入 1–300 的整数。保存后将重新估算步行时间，已选地点、时段和预约保持不变。");
  const error=element("div","pref-error");
  error.setAttribute("role","alert");
  error.hidden=true;
  const footer=element("footer");
  const save=element("button","button primary","保存步速");
  save.type="submit";
  footer.append(button("取消","button",()=>modal.close()),save);
  form.append(label,input,options,help,error,footer);
  form.onsubmit=async event=>{
    event.preventDefault();
    save.disabled=true;
    const active=thread;
    try {
      const result=await api("/api/walking-speed",{speed:input.valueAsNumber,thread});
      boot.walking_speed=result.walking_speed;
      if(active===thread) refreshTripTimes(result.metrics);
      if(venue==="campus") showCampus();
      if(form.isConnected && modal.open) modal.close();
      notify("步行速度已保存为 "+boot.walking_speed+" 米/分钟");
    } catch(e) {
      error.hidden=false;
      error.textContent=e.message;
      save.disabled=false;
    }
  };
  showModal("步行速度",form);
  input.select();
}
