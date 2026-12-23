"use strict";
const chatThreads=new Map();
const chatDrafts=new Map();
const attemptDrafts=new Map();
const generalTopic={key:"general",label:"通用回答",terms:[],word_id:null};
let wordTopic=null,generalMode=false,wordContext=null;
let chatPending=false,chatContextVersion=0,chatSearchTimer,draftSerial=0,targetSearchTimer;
const assistant=$("#assistant");
const chatQuestion=$("#chat-question");
const visibleTopic=()=>generalMode?generalTopic:wordTopic||generalTopic;
const visibleTurns=()=>chatThreads.get(visibleTopic().key)||[];
const wordChat=ref=>({key:"words:"+ref.id,label:ref.word||"当前词",terms:ref.word?[ref.word]:[],word_id:ref.id});
const pageWord=()=>view.focus?{id:view.focus,word:view.focusLabel}:null;

function assistantInline(text){
  const pattern=/`([^`\n]+)`|\*\*\*([^*\n]+)\*\*\*|\*\*([^*\n]+)\*\*|\*([^*\n]+)\*|__([^_\n]+)__|_([^_\n]+)_/g;
  let html="",end=0;
  for(const token of text.matchAll(pattern)){
    const [match,code,both,bold,italic,altBold,altItalic]=token;
    html+=esc(text.slice(end,token.index));
    if(code)html+=`<code>${esc(code)}</code>`;
    else if(both)html+=`<strong><em>${esc(both)}</em></strong>`;
    else if(bold||altBold)html+=`<strong>${esc(bold||altBold)}</strong>`;
    else html+=`<em>${esc(italic||altItalic)}</em>`;
    end=token.index+match.length;
  }
  return html+esc(text.slice(end));
}
function assistantMarkdown(text){
  const blocks=[];
  let kind=null,lines=[];
  function flush(){
    if(kind==="p")blocks.push("<p>"+lines.join("\n")+"</p>");
    else if(kind)blocks.push("<"+kind+">"+lines.map(line=>"<li>"+line+"</li>").join("")+"</"+kind+">");
    kind=null;lines=[];
  }
  for(const line of text.split(/\r?\n/)){
    if(!line.trim()){flush();continue;}
    const heading=line.match(/^#{1,6}\s+(.+)/);
    if(heading){
      flush();
      const tag=line.startsWith("###")?"h4":"h3";
      blocks.push("<"+tag+">"+assistantInline(heading[1])+"</"+tag+">");
      continue;
    }
    const list=line.match(/^\s*(?:([-+*•])|\d+[.)])\s+(.+)/);
    const next=list?(list[1]?"ul":"ol"):"p";
    if(kind!==next){flush();kind=next;}
    lines.push(assistantInline(list?list[2]:line));
  }
  flush();
  return blocks.join("");
}
function refreshChatContext(){
  $("#chat-context").innerHTML=`<span>${esc(visibleTopic().label)}</span>${ico("down",14)}`;
  $("#chat-current-word").disabled=!view.focus;
}
window.refreshChatContext=refreshChatContext;
function renderChat(){
  const root=$("#chat-body");
  const chatTurns=visibleTurns();
  refreshChatContext();
  if(!chatTurns.length)root.innerHTML='<div class="chat-welcome"><h3>有什么想问的？</h3><p>可以问词义、例句或易混词的区别。觉得有用的回答可以提炼成学习笔记。</p></div>';
  else root.innerHTML=chatTurns.map((t,i)=>`<article class="chat-turn"><div class="chat-user"><p class="chat-text">${esc(t.question)}</p></div><div class="chat-answer"><div class="chat-label">${t.pending?"正在思考…":t.failed?"连接提示":t.mode==="offline"?"本地解析":"AI 助教"}</div><div class="chat-rich">${t.failed?esc(t.answer):assistantMarkdown(t.answer||"")}</div></div>${t.answer&&!t.failed?`<button type="button" class="textbutton" data-chat="summarize" data-index="${i}">${ico("note")}提炼为记忆</button>`:""}</article>`).join("");
  $("#chat-send").disabled=chatPending;root.scrollTop=root.scrollHeight;
}
function setChatPicker(open){
  clearTimeout(chatSearchTimer);
  $("#chat-picker").hidden=!open;
  $("#chat-context").setAttribute("aria-expanded",String(open));
  $("#chat-word-hits").innerHTML="";
  $("#chat-word-query").value="";
  if(open)$("#chat-word-query").focus();
}
function loadChatDraft(){
  chatQuestion.value=chatDrafts.get(visibleTopic().key)||"";
}
function switchChatWord(ref){
  const version=++chatContextVersion;
  wordContext=ref;
  wordTopic=ref?wordChat(ref):null;
  generalMode=false;
  $("#chat-mode").value="words";
  loadChatDraft();
  setChatPicker(false);
  renderChat();
  if(ref&&!ref.word)api("words/"+urlId(ref.id)).then(word=>{
    if(version!==chatContextVersion)return;
    wordContext.word=word.word;
    if(wordTopic?.word_id===ref.id)wordTopic=wordChat(wordContext);
    refreshChatContext();
  }).catch(()=>{});
}
function openChat(options={}){
  const ref=options.reference?{...options.reference,sentence:options.sentence||""}:pageWord();
  switchChatWord(ref);
  if(!assistant.open)assistant.showModal();
  if(options.reference&&!chatQuestion.value.trim()){
    chatQuestion.value=`请解释「${ref.word}」${ref.sentence?"在这句话中的意思":"的用法"}。`;
    chatDrafts.set(visibleTopic().key,chatQuestion.value);
  }
  if(options.why&&view.feedback){
    const fb=view.feedback;
    const question=`为什么我在这道题中选「${fb.selected_label}」会错？请结合「${fb.correct_label}」解释怎么区分。`;
    if(!chatPending)sendChat(question,fb.token);
    else {
      attemptDrafts.set(visibleTopic().key,{question,token:fb.token});
      chatDrafts.set(visibleTopic().key,question);
      loadChatDraft();
    }
  }
  chatQuestion.focus();
}
window.openChat=openChat;
async function sendChat(question,token){
  const text=question.trim();
  if(!text||chatPending)return;
  const version=chatContextVersion,origin=visibleTopic(),focus=wordContext;
  const scope={question:text,word_id:generalMode?null:focus?.id||null,attempt_token:token||null,
               active_terms:generalMode?[]:wordTopic?.terms||[],general:generalMode};
  let turn;
  chatPending=true;renderChat();
  try{
    const topic=await api("ai/topic",scope);
    if(!scope.general&&version===chatContextVersion&&wordTopic?.key!==topic.key){
      wordTopic=topic;
      if(topic.word_id&&topic.word_id!==wordContext?.id)wordContext=topic.references[0];
      loadChatDraft();
    }
    if(!chatThreads.has(topic.key))chatThreads.set(topic.key,[]);
    const turns=chatThreads.get(topic.key);
    const history=turns.filter(t=>t.answer&&!t.failed).slice(-5).flatMap(t=>[
      {role:"user",content:t.question},{role:"assistant",content:t.answer}]);
    turn={question:text,answer:"",wordId:topic.word_id,references:topic.references||[],pending:true};
    turns.push(turn);renderChat();
    const lookup_sentence=focus&&turn.references.some(ref=>ref.id===focus.id)?focus.sentence||"":"";
    const data=await api("ai/chat",{...scope,history,lookup_sentence});
    turn.answer=data.answer;turn.mode=data.mode;
  }catch(error){
    if(turn){turn.answer=error.message;turn.failed=true;}
    else{
      const {key}=origin;
      if(!chatThreads.has(key))chatThreads.set(key,[]);
      chatThreads.get(key).push({question:text,answer:error.message,failed:true});
    }
  }finally{if(turn)turn.pending=false;chatPending=false;renderChat();}
}
$("#ai-launch").onclick=()=>openChat();
$("#chat-mode").onchange=e=>{
  ++chatContextVersion;
  generalMode=e.target.value==="general";
  setChatPicker(false);
  loadChatDraft();
  renderChat();
};
$("#chat-context").onclick=()=>setChatPicker($("#chat-picker").hidden);
$("#chat-current-word").onclick=()=>{switchChatWord(pageWord());chatQuestion.focus();};
$("#chat-word-query").oninput=e=>{
  const query=e.currentTarget,search=query.value.trim(),hits=$("#chat-word-hits");
  clearTimeout(chatSearchTimer);
  hits.innerHTML="";
  if(!search)return;
  chatSearchTimer=setTimeout(async()=>{
    try{
      const {items}=await api("word-references?"+new URLSearchParams({q:search}));
      if($("#chat-picker").hidden||query.value.trim()!==search)return;
      hits.innerHTML=items.map((w,index)=>`<li><button type="button" data-chat-result="${index}"><b lang="en">${esc(w.word)}</b><span class="muted">${esc(w.senses[0]?.gloss||"")}</span></button></li>`).join("")||
        '<li class="help">没有找到词条。</li>';
      hits.onclick=event=>{
        const button=event.target.closest("[data-chat-result]");
        if(button){switchChatWord(items[Number(button.dataset.chatResult)]);chatQuestion.focus();}
      };
    }catch(error){if(!$("#chat-picker").hidden&&query.value.trim()===search)hits.textContent=error.message;}
  },150);
};
chatQuestion.oninput=()=>chatDrafts.set(visibleTopic().key,chatQuestion.value);
assistant.addEventListener("close",()=>{if(!assistant.open){++chatContextVersion;setChatPicker(false);}});
$("#chat-form").onsubmit=e=>{
  e.preventDefault();
  const question=chatQuestion.value,{key}=visibleTopic();
  if(chatPending||!question.trim())return;
  const draftAttempt=attemptDrafts.get(key);
  const token=!generalMode&&question===draftAttempt?.question?draftAttempt.token:null;
  attemptDrafts.delete(key);
  chatDrafts.delete(key);
  chatQuestion.value="";
  sendChat(question,token);
};
$("#chat-question").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("#chat-form").requestSubmit();}});
assistant.addEventListener("click",async e=>{
  if(e.target===assistant){const rect=assistant.getBoundingClientRect();if(e.clientX<rect.left||e.clientX>rect.right)assistant.close();}
  const b=e.target.closest("[data-chat]");if(!b)return;
  if(b.dataset.chat==="close"){assistant.close();return;}
  if(b.dataset.chat==="summarize"){
    const t=visibleTurns()[Number(b.dataset.index)];
    if(!t||!t.answer)return;
    b.disabled=true;
    try{
      const result=await api("ai/summarize",{question:t.question,answer:t.answer,word_id:t.wordId});
      if(assistant.open)openNoteEditor({words:t.references,body:result.summary,sourceMode:result.mode});
    }catch(error){
      if(assistant.open)openNoteEditor({words:t.references,body:"",summaryError:error.message});
    }finally{b.disabled=false;}
  }
});
function openNoteEditor(note={}){
  clearTimeout(targetSearchTimer);
  const serial=++draftSerial;
  const initial=note.words??(note.word_id?[{id:note.word_id,word:note.word||"本题单词",weak:note.weak,
                                           can_flag:!note.word_id.startsWith("x:")}]:[]);
  const selected=new Map(initial.map(w=>[w.id,{...w}]));
  const title=note.note_id?"编辑学习笔记":note.sourceMode||note.summaryError?"保存问答摘要":"添加学习笔记";
  showModal(`${dialogTitle(title)}<form id="note-form"><label class="field"><span>内容</span><textarea id="note-body" rows="4" required maxlength="2000" placeholder="写下想记住的内容…">${esc(note.body||"")}</textarea></label>${note.sourceMode==="offline"?'<p class="help">这段摘要由本地整理，可在保存前修改。</p>':""}${note.summaryError?`<p class="help error">${esc(note.summaryError)} 可手动填写笔记。</p>`:""}<label class="field" for="target-query"><span>关联词条</span><input type="search" id="target-query" placeholder="搜索并添加单词" autocomplete="off"></label><div id="target-selected" class="note-words" aria-live="polite"></div><ul class="note-hits" id="target-hits"></ul><p class="inline-error" id="note-error" role="alert"></p><div class="study-actions"><button type="button" class="button" data-action="close-modal">取消</button><button class="button primary" id="note-save" type="submit">${ico("check")}保存笔记</button></div></form>`);
  const form=$("#note-form"),query=$("#target-query"),hits=$("#target-hits"),error=$("#note-error"),tags=$("#target-selected");
  if(note.sourceMode||note.preview){
    const body=$("#note-body");
    body.rows=8;
    body.insertAdjacentHTML("afterend",'<details open><summary>预览</summary><div id="note-preview" class="formatted-note"></div></details>');
    const preview=()=>{$("#note-preview").innerHTML=noteHTML(body.value);};
    body.addEventListener("input",preview);
    preview();
  }
  const renderTags=()=>{
    tags.innerHTML=Array.from(selected.values(),w=>`<div class="note-word"><b lang="en">${esc(w.word)}</b>
      ${w.can_flag?`<label class="checkline"><input type="checkbox" data-weak-word="${esc(w.id)}" ${w.weak?"checked":""}>标为薄弱点</label>`:""}
      <button type="button" class="textbutton" data-remove-word="${esc(w.id)}" aria-label="移除关联 ${esc(w.word)}">移除</button></div>`).join("")||'<p class="help">这条笔记将保存为通用学习笔记。</p>';
  };
  tags.onchange=e=>{
    const word=selected.get(e.target.dataset.weakWord);
    if(word)word.weak=e.target.checked;
  };
  tags.onclick=e=>{
    const button=e.target.closest("[data-remove-word]");
    if(button){selected.delete(button.dataset.removeWord);renderTags();query.focus();}
  };
  let matches=[];
  renderTags();
  query.oninput=()=>{
    hits.innerHTML="";error.textContent="";matches=[];
    const q=query.value.trim();clearTimeout(targetSearchTimer);
    if(!q)return;
    targetSearchTimer=setTimeout(async()=>{
      try{
        const data=await api("word-references?"+new URLSearchParams({q}));
        if(serial!==draftSerial||!form.isConnected||q!==query.value.trim())return;
        matches=data.items.filter(w=>!selected.has(w.id));
        hits.innerHTML=matches.length?matches.map((w,index)=>`<li><button type="button" data-target-index="${index}"><b>${esc(w.word)}</b><span class="muted">${esc(w.senses[0]?.gloss||"")}</span></button></li>`).join(""):'<li class="help">没有找到可添加的词条</li>';
      }catch(e){if(form.isConnected)error.textContent=e.message;}
    },150);
  };
  hits.onclick=e=>{
    const button=e.target.closest("[data-target-index]");
    if(!button)return;
    const word=matches[Number(button.dataset.targetIndex)];
    if(selected.size>=24){error.textContent="每条笔记最多关联 24 个词。";return;}
    selected.set(word.id,{id:word.id,word:word.word,can_flag:word.source==="book"});
    query.value="";hits.innerHTML="";renderTags();query.focus();
  };
  form.onsubmit=async e=>{
    e.preventDefault();error.textContent="";
    const body=$("#note-body").value.trim();if(!body){error.textContent="请填写笔记内容。";return;}
    const save=$("#note-save");save.disabled=true;
    try{
      const weak_word_ids=Array.from(selected.values()).filter(w=>w.weak).map(w=>w.id);
      await api("notes",{note_id:note.note_id??null,word_ids:Array.from(selected.keys()),weak_word_ids,body});
    }catch(e){error.textContent=e.message;save.disabled=false;return;}
    if(form.isConnected){
      closeModal();
      if(assistant.open){const confirmation=document.createElement("p");confirmation.className="pill";confirmation.textContent="已保存到学习笔记";$("#chat-body").append(confirmation);$("#chat-body").scrollTop=$("#chat-body").scrollHeight;}
      else toast("学习笔记已保存");
    }
    try{
      if(note.onSaved)await note.onSaved();
      else await refreshVisibleNotes();
    }catch(e){toast(e.message,null,"flag");}
  };
  $("#note-body").focus();
}
window.openNoteEditor=openNoteEditor;
refreshChatContext();renderChat();
