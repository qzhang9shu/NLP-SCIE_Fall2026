"use strict";

function savePlanButton(planId, itinerary) {
  const sourceThread = thread;
  const control = button("保存行程", "button quiet-button save-plan", () => {
    if (control.dataset.savedId) return showSavedPlans();
    const form = element("form", "model-form");
    const label = element("label", "", "行程名称");
    label.htmlFor = "plan-name";
    const input = element("input");
    input.id = label.htmlFor;
    input.maxLength = 60;
    input.required = true;
    input.value = itinerary.stops.map(s=>shortName(s.venue) || s.name).join(" → ").slice(0,60);
    const message = element("p", "", "保留在本机的「我的行程」中。保存不会预约座位。");
    const actions = element("div", "settings-actions");
    const submit = element("button", "button primary", "保存");
    actions.append(button("取消","button",()=>modal.close()), submit);
    form.append(label, input, message, actions);
    form.onsubmit = async event => {
      event.preventDefault();
      if (submit.disabled) return;
      submit.disabled = true;
      try {
        await api("/api/itineraries", {thread:sourceThread, plan_id:planId, title:input.value});
        control.textContent = "已保存 · 查看行程";
        control.dataset.savedId = planId;
        if (form.isConnected) modal.close();
        notify("行程已保存，可在「我的行程」中查看。");
      } catch (error) {
        message.textContent = error.message;
        submit.disabled = false;
      }
    };
    showModal("保存行程", form);
    input.select();
  });
  return control;
}

function savedStop(stop, showDate) {
  const row = element("li","saved-stop");
  const info = element("div");
  info.append(element("strong","",shortName(stop.venue) || stop.name));
  if (stop.window) {
    const w=stop.window;
    const time=w.now?w.at:showDate?windowLabel(w):w.start+"–"+w.end;
    info.append(element("p","",time));
  }
  if (stop.positions.length) {
    const labels = stop.positions.map(s=>s.label.replace(stop.name,"").trim());
    info.append(element("p","",labels.join(" / ")));
    thumbnail(row,stop.positions[0],stop.positions).catch(()=>{});
  } else {
    info.append(element("p","",stop.status==="past"?"时段已过":"未推荐座位"));
  }
  row.append(element("b","rank",stop.index+1),info);
  return row;
}

function savedPlanItem(plan, expanded) {
  const item = element("details","saved-plan");
  const heading = element("summary");
  heading.append(element("strong","",plan.title),element("span","",
    plan.start+" · "+plan.stops.length+" 站 · 步行约 "+plan.meters+" 米"));
  const list = element("ol","saved-stops");
  item.addEventListener("toggle",()=>{
    if (item.open && !list.childElementCount) list.append(...plan.stops.map(s=>savedStop(s,plan.days>1)));
  });
  item.open = expanded;
  const actions = element("div","plan-actions");
  const day = element("select");
  day.setAttribute("aria-label","复用行程的开始日期");
  makeOption(day,plan.today,"今天 "+plan.today.slice(5));
  const tomorrow = datePlus(plan.today,1);
  if(plan.days===1) {
    makeOption(day,tomorrow,"明天 "+tomorrow.slice(5));
    if(plan.start!==plan.today) day.value=tomorrow;
  }
  const status = element("p","plan-status");
  status.setAttribute("role","status");
  const open = button("打开并查座","button primary",async()=>{
    if(sending) { status.textContent="请等当前查询结束后再打开行程。"; return; }
    const next = newThread();
    open.disabled = true;
    status.textContent="正在重新查询各站座位…";
    try {
      const data = await api("/api/itineraries/"+plan.id+"/open", {thread:next,date:day.value});
      if(!modal.open || !item.isConnected) return;
      modal.close();
      thread = next;
      welcome.hidden = true;
      const title = "打开行程 · "+plan.title;
      chatHistory.append(element("div","message user",title));
      const reply = renderAnswer(data,title,element("div"));
      showCampus(data.itinerary);
      log.scrollTop+=reply.getBoundingClientRect().top-log.getBoundingClientRect().top-10;
      if(window.innerWidth<=820) log.scrollIntoView({block:"start"});
    } catch (error) {
      status.textContent=error.message;
    } finally { open.disabled=false; }
  });
  const preview = button("原路线","button",()=>{
    modal.close();
    showCampus(plan);
    if(window.innerWidth<=820) byId("campus-view").scrollIntoView({block:"center"});
    notify("正在查看保存的路线。选择「打开并查座」可继续修改。");
  });
  const remove = button("删除","button remove-plan",()=>{
    const confirm = button("确认删除","button remove-plan",async()=>{
      confirm.disabled=true;
      try {
        await api("/api/itineraries/"+plan.id+"/remove",{});
        const saved=document.querySelector('[data-saved-id="'+plan.id+'"]');
        if(saved) {
          delete saved.dataset.savedId;
          saved.textContent="保存行程";
        }
        if(modal.open && item.isConnected) await showSavedPlans();
      } catch(error) {
        status.textContent=error.message;
        confirm.disabled=false;
      }
    });
    status.textContent="仅删除这份行程，已有预约不受影响。";
    actions.replaceChildren(button("取消","button",()=>{
      actions.replaceChildren(day,open,preview,remove);
      status.textContent="";
    }),confirm);
  });
  actions.append(day,open,preview,remove);
  item.append(heading,list,actions,status);
  return item;
}

async function showSavedPlans() {
  const body = element("div","saved-plans","正在读取行程…");
  showModal("我的行程",body);
  try {
    const {plans} = await api("/api/itineraries");
    if(!modal.open || !body.isConnected) return;
    body.replaceChildren(element("p","",plans.length
      ?"下方是保存时的推荐。重新查座后可继续修改，原行程会保留。"
      :"暂无已保存的行程。规划路线后，点击「保存行程」即可在这里查看。"));
    plans.forEach((plan,i)=>body.append(savedPlanItem(plan,i===0)));
  } catch(error) {
    body.textContent=error.message;
  }
}

byId("open-plans").addEventListener("click",showSavedPlans);
