"use strict";

function trialOptions(q){
  return `<div class="options">${q.options.map((option,i)=>
    `<button type="button" class="choice" data-pick="${i}"><i>${"ABCD"[i]}</i>${esc(option)}</button>`).join("")}</div>`;
}

function trialQuizResult(q,expected){
  const wrong=q.status==="due";
  const answer=q.answer||expected;
  const explanation=q.explanation?.trim()||("在这句里，"+q.lemma+" 表示「"+answer+"」。");
  return `<div class="trial-quiz-result${wrong?" is-wrong":""}" role="status">
    <p><strong>${wrong?"辨析答错":"辨析正确"}</strong></p>
    <p lang="en">${esc(q.sentence)}</p>
    <p>你的选择 · ${esc(q.selected)}</p>
    <p>正确词义 · <strong>${esc(answer)}</strong></p>
    <p><b>辨析解析</b>　${esc(explanation)}</p>
    ${wrong?`<p class="trial-review-notice">已加入 ${esc(q.due)} 的「今日复习」</p>`:""}
  </div>`;
}

function trialFeedback(data,child){
  const generateButton=index=>`<button type="button" class="button" data-generate-quiz="${index}">生成换句辨析</button>
    <p class="help" data-quiz-status aria-live="polite"></p>`;
  const rows=data.errors.map((e,i)=>{
    const q=e.quiz;
    let action="";
    if(q){
      if(!q.status)action=`<button class="button" data-quiz="${i}">${q.context==="source"?"原句辨析":"换句辨析"}</button>
        <button class="textbutton" data-ignore="${i}">忽略</button>`;
      else if(q.options.length!==4&&q.status!=="due")action=generateButton(i);
      else if(q.status==="skipped")action="已跳过，保留原进度";
    }else if(e.kind==="词义"){
      action=generateButton(i);
    }else if(!child && e.kind!=="待确认"){
      action=`<button class="textbutton" data-retry="${i}">再练一句</button>`;
    }
    return `<div class="trial-issue">${e.previous?`<p class="trial-previous">此前的错因记录</p>`:""}<b>${esc(e.span)}</b> · ${esc(e.kind)}
      <p>${e.actual?esc(e.actual)+" → ":""}${esc(e.expected)}</p>
      <p class="muted">${esc(e.reason)}</p><div class="row">${action}</div>${q&&!q.status?`<div data-quiz-slot="${i}"></div>`:""}
      ${q&&(q.status==="due"||q.status==="correct")?trialQuizResult(q,e.expected):""}</div>`;
  });
  return `<div class="trial-feedback">
    ${data.maximum && data.score!=null?`<small>AI 参考分 ${esc(data.score)} / ${esc(data.maximum)} · 非官方评分</small>`:""}
    <p><strong>${data.errors.some(e=>e.previous)?"本次批改 · ":""}${esc(data.summary)}</strong></p>${rows.join("")}
    ${data.detail?`<details><summary>详细解析</summary><p>${esc(data.detail)}</p></details>`:""}
    ${data.partial?'<p class="help">部分反馈缺少可核对的原文依据，已省略。</p>':""}
    <div data-extra-area></div></div>`;
}

// Each exercise owns its input, saved result and optional follow-up.
async function mountTrial(box,source){
  const exam=source.submitted!==undefined;
  const call=draft=>api("translations/trial",{key:source.key,day:source.day,parent:source.parent,en:source.parent?source.en:undefined,draft});
  box.innerHTML='<p class="help">读取本地记录…</p>';
  let data=null,busy=false;
  try{data=await call();}catch(error){box.textContent=error.message;return;}
  if(exam&&data?.draft!==source.submitted.trim())data=null;
  if(source.method==="self")data=null;
  const initial=source.draftKey?(sessionStorage.getItem(source.draftKey)??source.draft):data?.draft;
  box.innerHTML=`${exam?"":`<label class="field"><span>你的译文</span>
    <textarea rows="3" maxlength="4000" placeholder="试着用自己的话翻译…">${esc(initial)}</textarea></label>`}
    <div class="row trial-controls"><button class="button primary" type="button" data-grade>AI 批改</button>
    <button class="textbutton" data-cancel ${exam?"hidden":""}>查看参考译文</button>
    <span class="help" role="status"></span></div>
    ${source.day?`<div class="daily-reference" hidden><p><b>参考译文</b>　${esc(source.zh)}</p>
      <button class="button" data-self-done type="button">已对照，完成本句</button></div>`:""}
    <div data-result></div>`;
  const input=$("textarea",box),output=$("[data-result]",box),status=$('[role="status"]',box);
  const grade=$("[data-grade]",box);
  const extra=()=>{
    if(!data?.extra)return;
    const area=$("[data-extra-area]",output);
    area.innerHTML=`<p class="help">同一考点 · 再练一句</p><p lang="en">${esc(data.extra.en)}</p><div class="trial"></div>`;
    mountTrial($(".trial",area),{parent:data.revision,...data.extra});
  };
  const openQuiz=(index,scroll=false)=>{
    const q=data.errors[index].quiz;
    for(const slot of output.querySelectorAll("[data-quiz-slot]"))slot.replaceChildren();
    const slot=$('[data-quiz-slot="'+index+'"]',output);
    slot.innerHTML=`<div class="trial-check" data-index="${index}">
      <p><b>${q.context==="source"?"用原句确认这个词义":"确认这个词义"}</b> · 再答错就加入次日复习</p>
      <p lang="en">${esc(q.sentence)}</p><p>${esc(q.lemma)} 在这里是什么意思？</p>
      ${trialOptions(q)}<button class="textbutton" data-ignore="${index}">跳过</button></div>`;
    if(scroll)slot.scrollIntoView({block:"nearest"});
  };
  const show=(renderExtra=true)=>{
    if(!data)return;
    grade.textContent="重新批改";
    output.innerHTML=(exam?"":`<p class="trial-reference"><b>参考译文</b>　${esc(data.zh)}</p>`)
      +trialFeedback(data,source.parent);
    const pending=data.errors.filter(e=>e.quiz&&!e.quiz.status).length;
    const scheduled=data.errors.filter(e=>e.quiz?.status==="due").length;
    source.onFeedback?.({pending,scheduled});
    const first=data.errors.findIndex(e=>e.quiz&&!e.quiz.status);
    if(first!==-1)openQuiz(first);
    if(renderExtra)extra();
  };
  show();
  const reference=$(".daily-reference",box);
  const finish=method=>{
    if(!source.day)return;
    sessionStorage.removeItem(source.draftKey);
    reference.hidden=true;
    source.onDone(method,input.value.trim());
  };
  if(reference){
    reference.hidden=source.method!=="self";
    output.hidden=Boolean(data&&input.value.trim()!==data.draft);
  }

  if(input)input.oninput=()=>{
    if(source.draftKey)sessionStorage.setItem(source.draftKey,input.value);
    output.hidden=input.value.trim()!==data?.draft;
    grade.textContent=output.hidden?"AI 批改":"重新批改";
  };
  box.onclick=async event=>{
    const button=event.target.closest("button");
    if(!button||button.closest(".trial")!==box||busy)return;
    if(!button.matches("[data-grade],[data-cancel],[data-self-done],[data-quiz],[data-generate-quiz],[data-ignore],[data-retry],[data-pick]"))return;
    const d=button.dataset;
    if("cancel" in d){
      if(reference){reference.hidden=!reference.hidden;return;}
      status.textContent=status.textContent===source.zh?"":source.zh;
      return;
    }
    if(d.quiz!==undefined){
      openQuiz(Number(d.quiz),true);
      return;
    }
    const feedbackStatus=d.generateQuiz!==undefined
      ? $("[data-quiz-status]",button.closest(".trial-issue")) : status;
    busy=true;
    button.disabled=true;
    if(input)input.readOnly=true;
    feedbackStatus.textContent="正在处理…";
    try{
      if("selfDone" in d){
        const draft=input.value.trim();
        if(!draft)throw Error("请先填写你的译文。");
        await api("translations/daily/self",{day:source.day,key:source.key,draft});
        finish("self");
        output.hidden=true;
        reference.hidden=false;
        button.textContent="已完成";
      }else if("grade" in d){
        if(input&&!input.value.trim())throw Error("请先填写译文。");
        translationMenu=await api("translations/menu");
        if(translationMenu.model.mode!=="online")throw Error("请在「我的 → 模型设置」启用模型，或查看参考译文自评。");
        if(!allowTranslationAI()){status.textContent="";return;}
        status.textContent="正在批改…";
        data=await call(exam?source.submitted:input.value.trim());
        output.hidden=false;
        show();
        finish("ai");
        output.scrollIntoView({block:"nearest"});
      }else if(d.generateQuiz!==undefined){
        translationMenu=await api("translations/menu");
        if(translationMenu.model.mode!=="online")throw Error("请在模型设置中启用 AI 后生成。");
        if(!allowTranslationAI()){feedbackStatus.textContent="";return;}
        const index=Number(d.generateQuiz);
        feedbackStatus.textContent="正在为这个词生成新句和四个选项…";
        data=await api("translations/quiz",{revision:data.revision,index});
        const savedExtra=$("[data-extra-area]",output);
        show(false);
        $("[data-extra-area]",output).replaceWith(savedExtra);
        openQuiz(index,true);
      }else if(d.retry!==undefined){
        translationMenu=await api("translations/menu");
        if(translationMenu.model.mode!=="online")throw Error("请先在「我的 → 模型设置」启用模型。");
        if(!allowTranslationAI()){status.textContent="";return;}
        data.extra=await api("translations/retry",{revision:data.revision,index:Number(d.retry)});
        extra();
        $("[data-extra-area]",output).scrollIntoView({block:"nearest"});
      }else{
        const index=Number(d.ignore??button.closest("[data-index]").dataset.index);
        const choice=d.ignore!==undefined?"":data.errors[index].quiz.options[d.pick];
        data=await api("translations/verify",{revision:data.revision,index,choice});
        const savedExtra=$("[data-extra-area]",output);
        show(false);
        $("[data-extra-area]",output).replaceWith(savedExtra);
        const issue=output.querySelectorAll(".trial-issue")[index];
        $(".trial-quiz-result",issue)?.scrollIntoView({block:"nearest"});
      }
      feedbackStatus.textContent="";
    }catch(error){feedbackStatus.textContent=error.message;}
    finally{button.disabled=false;busy=false;if(input)input.readOnly=false;}
  };
}
