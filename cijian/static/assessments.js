"use strict";

const assessmentNames={daily:"每日测试",weekly:"每周真题"};

function renderTestMenu(status, selected){
  const history=status.history.map(run=>`<a class="lineitem" href="#/tests/${urlId(run.id)}"><span>${assessmentNames[run.kind]} · ${esc(run.period)}</span>${ico("next")}</a>`).join("");
  function panel(kind){
    const run=status[kind], weekly=kind==="weekly";
    const start=run?`<a class="button primary" href="#/tests/${urlId(run.id)}">${run.done?"查看结果":"继续作答"}</a>`:
      weekly&&!status.weekly_available?'<p class="help">本机尚未生成可作答的真题库。</p>':
      `<form class="test-start" data-test-kind="${kind}">
        ${weekly?'<div class="row"><label class="field"><span>卷别</span><select name="scope"><option value="eng1">英语一</option><option value="eng2">英语二</option><option value="mixed">混合</option></select></label><label class="field"><span>篇数</span><select name="count"><option>1</option><option>3</option><option>5</option></select></label></div>':""}
        <button class="button primary" type="submit">开始${assessmentNames[kind]}</button><p class="inline-error" role="alert"></p></form>`;
    return `<section class="panel"><div class="panel-header"><h2>${assessmentNames[kind]}</h2></div>
      <p class="help ${weekly?"":"daily-test-description"}">${weekly?"按薄弱词选择完整的考研真题，保留原题题号。":"10 道题，混合考查选词填空、拼写和易混词辨析。"}</p>${start}</section>`;
  }
  el.innerHTML=back("#/","返回首页")+heading(selected?assessmentNames[selected]:"自测","自测成绩独立保存，不计入每日打卡。")+
    (selected?panel(selected):panel("daily")+panel("weekly"))+
    `<section class="panel"><div class="panel-header"><h2>测试记录</h2></div>${history||'<p class="help">完成测试后可在这里回看。</p>'}</section>`;
  for(const form of el.querySelectorAll(".test-start")){
    form.onsubmit=async event=>{
      event.preventDefault();
      const button=$("button",form),label=button.textContent,error=$(".inline-error",form);
      const fields=new FormData(form),generation=view.generation;
      error.textContent="";button.textContent="正在准备试题…";button.disabled=true;
      try{
        const run=await api("tests/"+form.dataset.testKind,{scope:fields.get("scope")||"eng1",count:Number(fields.get("count")||1)});
        if(view.generation===generation)go("#/tests/"+urlId(run.id));
      }catch(problem){error.textContent=problem.message;}
      finally{button.textContent=label;button.disabled=false;}
    };
  }
}

function assessmentMaterial(group, showAnalysis=false){
  if(!group)return "";
  const link=`/api/tests/papers/${urlId(group.paper_id)}#page=${group.page}`;
  return `<section class="exam-material"><div class="between"><h2>${esc(group.title)}</h2><a class="textbutton" href="${link}" target="_blank" rel="noopener">试卷 PDF ↗</a></div>
    ${group.directions?`<p class="help" lang="en">${esc(group.directions)}</p>`:""}
    <div class="exam-passage" lang="en">${group.material.split(/\n\s*\n/).map(p=>`<p>${esc(p)}</p>`).join("")}</div>
    ${(group.shared||[]).length?`<details class="exam-shared" open><summary>原题共享选项</summary>${group.shared.map(o=>`<p lang="en"><b>${esc(o.id)}.</b> ${esc(o.label)}</p>`).join("")}</details>`:""}
    ${showAnalysis?analysisLink(group):""}</section>`;
}

function analysisLink(group){
  if(!group.analysis_url)return "";
  const key=group.answer_url&&group.answer_url!==group.analysis_url?`<a class="exam-link" href="${esc(group.answer_url)}" target="_blank" rel="noopener noreferrer">参考答案来源 ↗</a>`:"";
  return `<div class="row"><a class="exam-link" href="${esc(group.analysis_url)}" target="_blank" rel="noopener noreferrer">${esc(group.analysis_label)} ↗</a>${key}</div>`;
}

function renderAssessment(run, at=null){
  if(run.result){renderAssessmentResult(run);return;}
  const position=at??Math.max(0,run.items.findIndex(q=>!run.drafts[q.id]));
  const item=run.items[position],group=run.groups.find(g=>g.id===item.group);
  const path="tests/runs/"+urlId(run.id),generation=view.generation;
  const draftKey=`cijian-test:${run.id}:${item.id}`;
  const saved=sessionStorage.getItem(draftKey)??run.drafts[item.id]??"";
  const options=item.options;
  const field=options.length?`<fieldset class="exam-options"><legend class="sr-only">答案选项</legend>
    ${options.map(o=>`<label class="choice"><input type="radio" name="answer" value="${esc(o.id)}" ${o.id===saved?"checked":""}><b>${esc(o.id.toUpperCase())}</b><span lang="en">${esc(o.label)}</span></label>`).join("")}</fieldset>`:
    item.type==="translation"?`<label class="field"><span>你的译文</span><textarea name="answer" rows="5" maxlength="4000">${esc(saved)}</textarea></label>`:
    `<label class="field"><span>英文词头</span><input lang="en" maxlength="160" name="answer" autocomplete="off" spellcheck="false" autocapitalize="off" value="${esc(saved)}"></label>`;
  el.innerHTML=`<div class="study-page">${back("#/tests","返回自测")}${heading(assessmentNames[run.kind],`第 ${position+1} / ${run.items.length} 题 · ${run.period}`)}
    <section class="study-box exam-box">${assessmentMaterial(group)}<form id="assessment-answer" data-item="${esc(item.id)}">
      <div class="between"><span class="pill">${esc(item.type_name||group.label)}</span>${item.number?`<span class="eyeline">原题第 ${esc(item.number)} 题</span>`:""}</div>
      <h2 class="prompt">${esc(item.prompt)}</h2>${item.definition?`<p class="question-hint">${esc(item.definition)}</p>`:""}${item.hint?`<p class="question-hint">${esc(item.hint)}</p>`:""}
      ${field}<p id="assessment-error" class="inline-error" role="alert"></p>
      <div class="study-actions split"><button type="button" id="assessment-back" class="button" ${position===0?"disabled":""}>上一题</button>
      <button class="button primary" type="submit">${position===run.items.length-1?"保存并交卷":"保存并继续"}</button></div>
    </form></section></div>`;
  const form=$("#assessment-answer"),error=$("#assessment-error");
  function value(){return new FormData(form).get("answer")?.trim()||"";}
  form.oninput=()=>sessionStorage.setItem(draftKey,value());
  $("#assessment-back").onclick=()=>{renderAssessment(run,position-1);window.scrollTo(0,0);};
  form.onsubmit=async event=>{
    event.preventDefault();
    const answer=value(),submit=$("button[type=submit]",form);
    if(!answer){error.textContent="请作答后继续。";return;}
    submit.disabled=true;error.textContent="";
    try{
      const update=await api(path+"/draft",{item_id:item.id,value:answer});
      if(view.generation!==generation)return;
      if(update.result){renderAssessment(update);return;}
      sessionStorage.removeItem(draftKey);run.drafts[item.id]=answer;
      if(position<run.items.length-1){renderAssessment(run,position+1);window.scrollTo(0,0);return;}
      const unanswered=run.items.findIndex(q=>!run.drafts[q.id]);
      if(unanswered!==-1){renderAssessment(run,unanswered);toast("还有未提交的试题");return;}
      const done=await api(path+"/submit",{});
      if(view.generation===generation){renderAssessment(done);window.scrollTo(0,0);}
    }catch(problem){error.textContent=problem.message;}
    finally{submit.disabled=false;}
  };
}

function renderAssessmentResult(run){
  const path="tests/runs/"+urlId(run.id);
  const groups=new Map(run.groups.map(g=>[g.id,g]));
  const label=(item,id)=>item.options.find(o=>o.id===id)?.label
    ||groups.get(item.group)?.shared?.find(o=>o.id===id)?.label||id;
  const questions=run.items.map(item=>{
    const result=run.result.items[item.id],group=groups.get(item.group),draft=run.drafts[item.id];
    const id=esc(item.id);
    const heading=group?`${esc(group.title)} · 第 ${esc(item.number)} 题`:`第 ${id} 题 · ${esc(item.type_name)}`;
    if(result.correct===null)return `<details class="panel test-result" open><summary>${heading} · 翻译复盘</summary>
      <p lang="en">${esc(item.prompt==="将上方全文译成中文"?group.material:item.prompt)}</p><p><strong>你的译文</strong>　${esc(draft)}</p><p><strong>参考译文</strong>　${esc(result.reference)}</p>
      ${analysisLink(group)}<div class="row test-result-actions"><button class="button" data-translation="${id}" data-self="mastered" ${result.self_assessment==="mastered"?"disabled":""}>基本准确</button>
      <button class="button" data-translation="${id}" data-self="practice" ${result.self_assessment==="practice"?"disabled":""}>还需练习</button>
      </div><div class="trial" data-exam-trial="${id}"></div></details>`;
    const match=group?.vocabulary||[];
    return `<details class="panel test-result" ${result.correct?"":"open"}><summary>${heading} · ${result.correct?"正确":"错题"}</summary>
      <p>${esc(item.prompt)}</p>${item.definition?`<p>${esc(item.definition)}</p>`:""}
      <p><strong>你的答案</strong>　${esc(label(item,draft))}</p><p><strong>参考答案</strong>　${esc(label(item,result.answer))}</p>
      ${result.explanation?`<p class="help">${esc(result.explanation)}</p>`:""}${group?analysisLink(group):`<span class="help">${esc(item.source)}</span>`}
      ${result.word_id?`<div class="row test-result-actions">${notebookButton(result.word_id)}${result.can_collect?`<button class="button" data-test-mark="${id}" data-collected="${result.confusable_collected}">${confusableLabel(result.confusable_collected)}</button>`:""}</div>`:""}
      ${!result.correct&&group?.section?.startsWith("text")&&match.length?`<div class="row test-result-actions">
        <label class="field"><span>没记牢的词</span><input lang="en" list="words-${esc(group.id)}" placeholder="输入或选择本篇词汇" autocomplete="off"></label>
        <button class="button" data-test-mark="${id}">标记薄弱词</button></div>`:""}</details>`;
  }).join("");
  const score=run.result.graded?`客观题答对 ${run.result.correct} / ${run.result.graded}`:"翻译已提交 · 可对照译文自评";
  const matched=run.groups.map(group=>group.matches.length?`<p>${esc(group.title)} · ${group.matches.map(w=>`<a href="#/word/${urlId(w.id)}">${esc(w.word)}</a>`).join("、")}</p>`:"").join("");
  const wordLists=run.groups.filter(group=>group.vocabulary?.length).map(group=>`<datalist id="words-${esc(group.id)}">${group.vocabulary.map(w=>`<option value="${esc(w.word)}"></option>`).join("")}</datalist>`).join("");
  el.innerHTML=back("#/tests","返回自测")+heading(assessmentNames[run.kind]+"成绩",score)+
    (matched?`<section class="panel test-matches"><h2>${run.personalized?"本卷涉及的薄弱词":"本卷涉及的高频词"}</h2>${matched}</section>`:"")+questions+wordLists;
  for(const box of el.querySelectorAll("[data-exam-trial]")){
    const key=box.dataset.examTrial;
    mountTrial(box,{key, submitted:run.drafts[key]});
  }
  for(const button of el.querySelectorAll("[data-test-mark],[data-translation]")){
    button.onclick=async()=>{
      const wrapper=button.closest(".test-result-actions");
      button.disabled=true;
      try{
        if(button.dataset.testMark){
          const word=$("input[list]",wrapper);
          const item=run.items.find(item=>item.id===button.dataset.testMark);
          const vocabulary=groups.get(item.group)?.vocabulary;
          const entry=word&&(vocabulary.find(w=>w.word===word.value.trim())
            ||vocabulary.find(w=>w.word.toLowerCase()===word.value.trim().toLowerCase()));
          if(word&&!entry){toast("请选择本篇原文中的词");button.disabled=false;return;}
          const state=await api(path+"/mark",{item_id:button.dataset.testMark,word_id:entry?.id||null,
            add:button.dataset.collected!=="true"});
          if(word){toast("已记录为薄弱词");button.disabled=false;}
          else{setConfusableButton(button,state.collected);button.disabled=false;}
        }else{
          await api(path+"/translation",{item_id:button.dataset.translation,assessment:button.dataset.self});
          for(const peer of wrapper.querySelectorAll("[data-self]"))peer.disabled=peer===button;
        }
      }catch(error){toast(error.message,null,"flag");button.disabled=false;}
    };
  }
}
