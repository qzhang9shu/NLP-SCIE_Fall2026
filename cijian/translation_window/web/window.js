"use strict";
let translationMenu;

function sample(){
  return `<details id="sample"><summary>查看错译示例 · 离线演示</summary>
    <p class="help">以下为预设讲解，不会调用模型或写入复习记录。</p>
    <p>示例译文　所有测量都无效。</p>
    <div class="trial-issue"><b>measures</b> · 词义<p>这里指「措施」。换个语境，看看你能否认出这个意思。</p>
      <p lang="en">The city took measures to save water.</p>
      ${trialOptions({options:["测量","措施","尺寸","程度"]})}<p role="status"></p></div>
    <div class="trial-issue"><b>Not all</b> · 否定范围<p>「并非所有」只否定一部分，「所有都不」则全部否定。</p>
      <details><summary>再练一句</summary><p lang="en">Not every change is an improvement.</p>
      <details><summary>查看参考译文</summary><p>并非每一次改变都是进步。</p></details></details></div></details>`;
}

async function translationPractice(panel,exam,key){
  if(exam&&!translationMenu.exams.length){panel.textContent="本机缺少真题库，仍可进行单句翻译。";return;}
  panel.innerHTML=`<form class="tools">${exam?
    `<select id="exam-list" aria-label="选择真题">${translationMenu.exams.map(x=>`<option value="${esc(x.key)}">${esc(x.label)}</option>`).join("")}</select>`:
    '<div class="row"><input id="word" aria-label="按单词选句" placeholder="输入单词，如 address"><button class="textbutton">选句</button></div>'}
    <button class="textbutton" type="button" id="next">${exam?"下一题":"换一句"} →</button></form>
    <p class="help" role="alert"></p><div id="question"></div>`;
  const form=$("form",panel),list=$("#exam-list",panel),word=$("#word",panel);
  if(list&&key)list.value=key;
  let offset=0,query="",version=0;
  const load=async(initialKey="")=>{
    const id=++version;
    try{
      const params=new URLSearchParams(initialKey?{key:initialKey}:exam?{key:list.value}:{word:query,offset});
      const q=await api("translations/sentence?"+params);
      if(id!==version)return;
      $('[role="alert"]',panel).textContent="";
      const area=$("#question",panel);
      area.innerHTML=`<div class="translation-source ${q.en.length>220?"long":""}" lang="en">${esc(q.en)}</div>
        ${q.context?`<details><summary>查看原文上下文</summary><p lang="en">${esc(q.context)}</p></details>`:""}
        ${q.source?`<p class="help">${esc(q.source)}</p>`:""}
        <div class="trial"></div>${q.key==="intro"?sample():""}`;
      const demo=$("#sample",area);
      if(demo)demo.onclick=event=>{
        const b=event.target.closest("[data-pick]");
        if(b)$('[role="status"]',demo).textContent=b.dataset.pick==="1"?
          "辨析正确，保留原进度。":"这里是「措施」。正式练习中，这个义项会加入次日复习。";
      };
      await mountTrial($(".trial",area),q);
    }catch(error){$('[role="alert"]',panel).textContent=error.message;}
  };
  form.onsubmit=e=>{e.preventDefault();query=word?.value.trim()||"";offset=0;load();};
  if(list)list.onchange=()=>load();
  $("#next",panel).onclick=()=>{
    if(exam)list.selectedIndex=(list.selectedIndex+1)%list.length;
    else if(query!==word.value.trim()){query=word.value.trim();offset=0;}
    else offset++;
    load();
  };
  await load(key);
}

let confirmedTranslationModel="";
function allowTranslationAI(){
  const model=translationMenu.model;
  const id=JSON.stringify([model.base_url,model.model]);
  if(confirmedTranslationModel===id)return true;
  if(!confirm(`将使用词间当前的 ${model.model} 模型。批改会发送原文、参考译文、你的译文和相关上下文，可能产生费用。请确认密钥属于你或已获得授权。继续吗？`))return false;
  confirmedTranslationModel=id;
  return true;
}

async function renderTranslationRecords(panel){
  const {today,words,items}=await api("translations/records");
  const open=words.filter(w=>!w.done);
  const hasDue=open.some(w=>w.due<=today);
  const wordRow=w=>`<div class="lineitem"><span>${w.word_id?`<a href="#/word/${urlId(w.word_id)}"><b>${esc(w.lemma)}</b> ↗</a>`:esc(w.lemma)} · ${esc(w.sense)}</span>
    <small>${w.done?esc(w.done)+" 已复习":w.due<=today?"今日待复习":esc(w.due)+" 复习"}</small></div>`;
  panel.innerHTML=`<div class="between"><h2>翻译中发现的薄弱词义</h2>
    ${hasDue?'<a class="button primary" href="#/review">去今日复习</a>':""}</div>
    ${open.map(wordRow).join("")||'<p class="help">暂时没有待复习的词义。换句辨析答错后，系统会把这个意思加入次日复习。</p>'}
    ${words.length>open.length?`<details><summary>已完成的义项复习</summary>${words.filter(w=>w.done).map(wordRow).join("")}</details>`:""}
    <div class="section-head"><h2>最近批改</h2></div>
    ${items.map(i=>`<a class="lineitem" href="#/translate/${i.exam?"exam":"sentence"}?key=${urlId(i.key)}">
      <div><b>${esc(i.label)}</b><p lang="en">${esc(i.en)}</p><p class="help">${esc(i.summary)}</p>
      ${i.pending.length?`<small>待辨析 · ${esc(i.pending.join("、"))}</small>`:""}</div>${ico("next")}</a>`).join("")||'<p class="help">完成一次 AI 批改后，可在这里回看译文和错因。</p>'}`;
}

async function renderTranslations(id,params){
  const selected=id||"sentence";
  el.innerHTML=`<div class="study-page translate-page">${back("#/","返回首页")}
    <div class="study-head"><h1>翻译精练</h1><a class="textbutton" href="#/model">模型设置 ${ico("next")}</a></div>
    <nav aria-label="翻译精练">${[["sentence","每日翻译练习"],["exam","考研真题"],["records","翻译记录"]].map(([key,title])=>
      `<a ${selected===key?'aria-current="page"':""} href="#/translate/${key}">${title}</a>`).join("")}</nav>
    <section class="panel"></section></div>`;
  const panel=$(".translate-page .panel",el);
  if(selected==="records")return renderTranslationRecords(panel);
  if(selected==="sentence"&&!params.has("key"))return renderDailyTranslation(panel);
  translationMenu=await api("translations/menu");
  if(panel.isConnected)await translationPractice(panel,selected==="exam",params.get("key"));
}

function renderSenseReview(data){
  setFocus(null,"");
  const q=data.quiz;
  el.innerHTML=studyFrame("review",data.home,`<section class="study-box">
    <span class="pill">翻译练习 · 义项复习</span>
    <h2 class="prompt" lang="en">${esc(q.sentence)}</h2>
    <p>${esc(q.lemma)} 在这里是什么意思？</p>
    <div class="trial-check">${trialOptions(q)}</div><div role="status"></div></section>`);
  const root=$(".trial-check",el);
  root.onclick=async event=>{
    const button=event.target.closest("[data-pick]");
    if(!button||root.inert)return;
    root.inert=true;
    try{
      const result=await api("translations/review",{token:q.token,choice:q.options[button.dataset.pick]});
      if(!root.isConnected)return;
      view.home=result.home;
      root.innerHTML=`<p>${result.correct?"回答正确":"再记一次"} · ${esc(q.lemma)} — ${esc(result.answer)}</p>
        <button class="button primary" data-action="next-question">${result.correct?"继续":"重新辨析"}</button>`;
      if(result.celebrate)celebrate(result.home);
    }catch(error){toast(error.message,null,"flag");}
    finally{root.inert=false;}
  };
}

async function renderDailyTranslation(panel){
  const {items,day}=await api("translations/daily");
  if(!panel.isConnected)return;
  const first=items.findIndex(q=>!q.method);
  const sessionKey=q=>"translation-draft:"+day+":"+q.key;
  const count=()=>items.filter(q=>q.method).length;
  panel.innerHTML=`<div class="daily-heading"><b>每日翻译练习</b><span class="help" data-count></span></div>
    <div class="daily-steps" aria-label="选择练习句子"></div>
    <div class="daily-body"></div>
    <div class="daily-end"></div>
    <details class="more-practice"><summary>额外练习 · 按单词选句</summary><div class="extra-practice"></div></details>`;
  const more=$(".more-practice",panel);
  more.ontoggle=()=>{
    if(more.open&&!$(".extra-practice",panel).childElementCount)
      translationPractice($(".extra-practice",panel),false,null);
  };
  const steps=$(".daily-steps",panel),body=$(".daily-body",panel),footer=$(".daily-end",panel);
  function progress(index){
    const done=count();
    $("[data-count]",panel).textContent=`今日已完成 ${done} / ${items.length} 句`;
    steps.innerHTML=items.map((item,i)=>`<button type="button" data-step="${i}"
      aria-label="第 ${i+1} 句${item.method?"，已完成":""}" ${i===index?'aria-current="step"':""}
      class="${item.method?"finished":""}">${item.method?"✓ ":""}${i+1}</button>`).join("");
    footer.innerHTML="";
    if(index<0)return;
    const current=items[index],complete=done===items.length;
    let label=current.method==="ai"?"已批改":current.method==="self"?"已自评":"输入译文后，可用 AI 批改或对照译文自评";
    if(current.method==="ai"&&current.pending)label=current.pending+" 个词义待辨析";
    else if(current.method==="ai"&&current.scheduled)label=current.scheduled+" 个词义已加入复习";
    else if(complete)label="今日 5 句已完成";
    footer.innerHTML=`<span class="help" role="status">${esc(label)}</span>
      <button class="button" data-advance>${complete?"查看完成情况":current.method?"下一句":"先跳过"} ${ico("next")}</button>`;
    $("[data-advance]",footer).onclick=()=>{
      if(complete){open(-1);return;}
      const next=items.findIndex((q,i)=>i>index&&!q.method);
      const target=next<0?items.findIndex(q=>!q.method):next;
      open(target===index?(index+1)%items.length:target);
    };
  }
  function open(index){
    if(!panel.isConnected)return;
    progress(index);
    if(index<0){
      body.innerHTML=`<div class="completion"><h2>今天的 5 句翻译已完成</h2>
        <p class="help">明天会换一组新句子。点击上方序号可以回看今天的译文。</p>
        <div class="row"><a class="button" href="#/translate/records">翻译记录</a>
        <a class="button primary" href="#/">返回首页</a></div></div>`;
      return;
    }
    const q=items[index];
    body.innerHTML=`<div class="translation-source" lang="en">${esc(q.en)}</div>
      ${q.source?`<p class="help">${esc(q.source)}</p>`:""}
      <div class="trial"></div>`;
    const box=$(".trial",body);
    mountTrial(box,{...q,draftKey:sessionKey(q),onDone:(method,draft)=>{
      q.method=method;q.draft=draft;
      if(box.isConnected)progress(index);
    },onFeedback:({pending,scheduled})=>{
      q.pending=pending;
      q.scheduled=scheduled;
      if(box.isConnected)progress(index);
    }});
  }
  steps.onclick=event=>{
    const b=event.target.closest("[data-step]");
    if(b)open(Number(b.dataset.step));
  };
  open(first);
}
