"use strict";
const $ = (s, base=document) => base.querySelector(s);
const el = $("#content");
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const statusNames = {new:"未学",learning:"学习中",learned:"已学",familiar:"已标熟"};
const modeNames = {learn:"学习新词",review:"今日复习"};
const typeNames = {meaning:"看英文选释义",reverse:"看中文选英文",cloze:"例句选词填空",recall:"自主回忆",distinguish:"易混词辨析",spelling:"单词拼写"};
const view = {page:"home", home:null, focus:null, focusLabel:"", feedback:null, question:null, choice:null, profile:null, word:null, paused:null, generation:0};
const editableNotes = new Map();
const wordList = {q:"",sort:"frequency",status:"all",page:1,scroll:0,anchor:null};
let listTimer, listGeneration=0, toastTimer, pending=false;
function urlId(id){return encodeURIComponent(String(id));}
async function api(path, body, method){
  const response=await fetch("/api/"+path,{method:method || (body===undefined?"GET":"POST"),headers:body===undefined?{}:{"Content-Type":"application/json"},body:body===undefined?undefined:JSON.stringify(body)});
  let result;
  try { result=await response.json(); } catch { throw Error("本地服务未返回有效数据，请重新启动后重试。"); }
  if(!response.ok){throw Error(typeof result.detail==="string"?result.detail:"请求未完成，请重试。");}
  return result;
}
function toast(message, undo, icon="check", duration=4200){
  clearTimeout(toastTimer);
  const root=$("#toast-region");
  root.innerHTML=`<div class="toast">${ico(icon)}<span>${esc(message)}</span>${undo?'<button type="button" id="toast-undo">撤销</button>':""}</div>`;
  if(undo)$("#toast-undo").onclick=async()=>{root.innerHTML="";try{await undo();}catch(error){toast(error.message,null,"flag");}};
  toastTimer=setTimeout(()=>{root.innerHTML="";},undo?8500:duration);
}
function showModal(html){
  const modal=$("#modal");
  modal.innerHTML=html;
  if(!modal.open)modal.showModal();
}
function closeModal(){if($("#modal").open)$("#modal").close();}
function dialogTitle(title, style=""){
  return `<div class="between ${style}"><h2>${esc(title)}</h2><button type="button" class="iconbtn" data-action="close-modal" aria-label="关闭">${ico("close")}</button></div>`;
}
function celebrate(home,undo){
  const colors=["#a0b282","#d9ad64","#669681","#cb9c84"];
  const sprinkles=Array.from({length:17},(_,i)=>`<i style="--x:${(i*29)%99}%;--c:${colors[i%4]};--d:${(i%5)*.07}s"></i>`).join("");
  showModal(`<section class="celebration"><div class="sprinkle" aria-hidden="true">${sprinkles}</div><div class="celebrate-icon">${ico("badge")}</div><h2>今日打卡完成</h2><p>新学 ${esc(home.learned)} 词 · 标熟 ${esc(home.marked)} 词 · 复习 ${esc(home.reviewed)} 词</p><button class="button primary" type="button" data-action="close-modal">收下鼓励 ${ico("check")}</button>${undo?'<button class="textbutton" type="button" id="celebrate-undo">撤销本次标熟</button>':""}</section>`);
  if(undo)$("#celebrate-undo").onclick=async()=>{closeModal();try{await undo();}catch(error){toast(error.message,null,"flag");}};
}
function formattedDate(value){
  const d=new Date((value||new Date().toLocaleDateString("sv-SE"))+"T12:00:00");
  return Number.isNaN(d.getTime())?"今日":new Intl.DateTimeFormat("zh-CN",{month:"long",day:"numeric",weekday:"long"}).format(d);
}
function heading(title, detail=""){
  return `<div class="page-title"><div><h1>${esc(title)}</h1>${detail?`<p>${esc(detail)}</p>`:""}</div></div>`;
}
function back(link,label){return `<a class="back" href="${link}">${ico("back")}${esc(label)}</a>`;}
function emptyMessage(title,link,label,icon="book"){
  return `<div class="empty">${ico(icon,30)}<p>${esc(title)}</p>${link?`<a class="button" href="${link}">${esc(label)}</a>`:""}</div>`;
}
function statusPill(status){return `<span class="pill ${status==="new"?"neutral":status==="learning"?"warm":""}">${esc(statusNames[status]||status||"未学")}</span>`;}
function setFocus(id,label){view.focus=id||null;view.focusLabel=label||"";window.refreshChatContext?.();}
function routeInfo(){
  const [path, query]=location.hash.replace(/^#\/?/,"").split("?");
  const parts=path.split("/");
  return {page:parts[0]||"home",id:parts[1]?decodeURIComponent(parts[1]):null,params:new URLSearchParams(query)};
}
function go(path){if(location.hash===path)route(false);else location.hash=path;}
function retryBox(error){return `<div class="panel empty"><p>${esc(error.message||"无法读取数据")}</p><button class="button" data-action="retry">重新加载</button></div>`;}
function wordListQuery(extra={}){return new URLSearchParams({q:wordList.q,status:wordList.status,sort:wordList.sort,...extra});}
async function route(scroll=true){
  const generation=++view.generation;
  const {page,id,params}=routeInfo();
  const previousPage=view.page;
  view.page=page;view.feedback=null;view.question=null;view.choice=null;view.paused=null;
  view.word=null;setFocus(null,"");el.setAttribute("aria-busy","true");
  clearTimeout(listTimer);
  const nav=({books:"books",notebook:"books",words:"books",word:"books",me:"me",notes:"me",model:"me"})[page]||"home";
  document.querySelectorAll("[data-nav]").forEach(a=>{a.classList.toggle("active",a.dataset.nav===nav);if(a.dataset.nav===nav)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");});
  const recent=()=>generation===view.generation;
  if(scroll)window.scrollTo({top:0,behavior:"instant"});
  try{
    if(page==="home"){const h=await api("home");if(recent())renderHome(h);}
    else if(page==="books"){
      const [data,notebooks]=await Promise.all([api("books"),api("notebooks")]);
      if(recent())renderBooks(data,notebooks.items);
    }
    else if(page==="notebook"&&id){const data=await api("notebooks/"+urlId(id));if(recent())renderNotebook(data);}
    else if(page==="words"){
      renderWordsShell();
      await updateList(generation);
      if(recent()&&scroll){
        const anchor=wordList.anchor&&document.getElementById("word-row-"+wordList.anchor);
        if(anchor)anchor.scrollIntoView({block:"center",behavior:"instant"});
        else window.scrollTo({top:wordList.scroll,behavior:"instant"});
      }
    }
    else if(page==="word"&&id){
      const word=await api("words/"+urlId(id)+"?"+wordListQuery({browse:true}));
      if(recent()){
        if(!params.has("notebook")&&word.neighbors.current){
          wordList.page=word.neighbors.current.page;
          if(previousPage!=="words")wordList.anchor=word.id;
        }
        renderWord(word,params.get("notebook"));
      }
    }
    else if(page==="learn"||page==="review"){const data=await api("session",{mode:page});if(recent())renderSession(data);}
    else if(page==="translate"){await renderTranslations(id,params);}
    else if(page==="me"){const profile=await api("profile?include_notes=false");if(recent())renderProfile(profile);}
    else if(page==="notes"){const data=await api("notes");if(recent())renderNotes(data.items);}
    else if(page==="model"){const config=await api("model");if(recent())renderModelSettings(config);}
    else if(page==="tests"&&id){const data=await api("tests/runs/"+urlId(id));if(recent())renderAssessment(data);}
    else if(page==="tests"||page==="daily-test"||page==="weekly-test"){
      const data=await api("tests");
      if(recent())renderTestMenu(data,page==="tests"?null:page.split("-")[0]);
    }
    else {go("#/");}
  }catch(error){if(recent())el.innerHTML=retryBox(error);}
  finally{if(recent())el.setAttribute("aria-busy","false");}
}
function renderHome(h){
  view.home=h;
  const remain=Math.max(0,h.review_total-h.review_done);
  const checked=h.checked?"今日已打卡":"今日未打卡";
  el.innerHTML=`<section class="hero"><div class="hero-copy"><div class="date">${ico("calendar")}${esc(formattedDate(h.date))}</div><h1>${checked}</h1><div class="hero-book">${ico("book",17)}<div><span>正在学习词书：</span><strong>${esc(h.book_title)}</strong></div></div></div></section>
  <div class="section-head"><h2>开始练习</h2><button class="textbutton" data-action="goal">${ico("tune")}每日计划</button></div>
  <section class="action-grid" aria-label="今日练习入口">${taskCard("learn","学习新词","LEARN","book",`${h.learn_done}<small> / ${h.learn_total} 词</small>`,"今日新词进度",h.learn_done,h.learn_total)}${taskCard("review","今日复习","REVIEW","review",`${remain}<small> 词</small>`,"待复习",h.review_done,h.review_total)}</section>
  <section class="home-translation" aria-label="翻译精练">
    <div class="section-head"><h2>翻译精练</h2><a href="#/translate/records" class="textbutton">翻译记录${h.translation_pending?" · "+h.translation_pending+" 项待复习":""} ${ico("next")}</a></div>
    <div class="action-grid"><a class="button" href="#/translate"><span>每日翻译练习</span><small>${h.translation_done??0} / ${h.translation_total??5} 句</small></a><a class="button" href="#/translate/exam">${ico("book")} 考研真题翻译</a></div>
  </section>
  <section class="home-tests"><div class="section-head"><h2>自测</h2><a href="#/tests" class="textbutton">测试记录 ${ico("next")}</a></div><div class="action-grid"><a class="button" href="#/daily-test">每日测试 · 10 题</a><a class="button" href="#/weekly-test">每周真题 · 1／3／5 篇</a></div></section>`;
}
function taskCard(mode,title,english,icon,count,desc,done,total){
  const ratio=total?Math.min(100,done/total*100):0;
  return `<a class="task-card ${mode}" href="#/${mode}"><div class="task-top"><span class="task-tag" lang="en">${ico(icon)}${english}</span><span class="task-arrow">${ico("arrow")}</span></div><div class="task-lower"><h3>${title}</h3><strong>${count}</strong></div><div class="task-bottom"><span>${desc}</span><span class="mini-track"><i style="width:${ratio}%"></i></span></div></a>`;
}
async function openGoal(){
  const h=view.home=await api("home");
  showModal(`${dialogTitle("每日计划")}<form id="goal-form" class="field"><label for="goal-input">每天新词数</label><input id="goal-input" name="goal" type="number" min="0" max="50" step="1" required value="${h.goal}"><span class="help">今天立即生效，并作为之后的默认值。已完成的词仍计入今日进度。</span><div class="study-actions"><button class="button primary" type="submit">保存计划</button></div><div class="inline-error" role="alert" id="goal-error"></div></form>`);
  $("#goal-form").onsubmit=async e=>{
    e.preventDefault();
    $("button[type=submit]",e.currentTarget).disabled=true;
    try{
      const current=view.question, selection=view.choice;
      const result=await api("goal",{goal:Number($("#goal-input").value)});
      closeModal();
      if(current){
        const session=await api("session",{mode:view.page});
        renderSession(session,session.question?.token===current.token?selection:null);
      }else if(view.word||view.feedback){
        view.home=result;
        $(".study-head p",el).textContent=studyProgress(view.page,result);
      }else await route(false);
      if(result.celebrate)celebrate(result);else toast("每日计划已更新");
    }catch(error){
      if($("#goal-error")){$("#goal-error").textContent=error.message;$("#goal-form button[type=submit]").disabled=false;}
      else toast(error.message,null,"flag");
    }
  };
}
function renderBooks({books}, notebooks){
  el.innerHTML=heading("词书中心")+books.map(b=>`<article class="book-feature panel"><div class="cover" aria-hidden="true"><strong>考研英语<br>大纲词汇</strong><div class="cover-bottom"><span>2024</span>${ico("brand")}</div></div><div>${b.active?`<span class="pill">${ico("check")}正在学习</span>`:""}<h2>${esc(b.title)}</h2><p>${Number(b.total).toLocaleString()} 个词条 · 本地词书</p><div class="row"><a class="button primary" href="#/words">浏览词书 ${ico("arrow")}</a><button class="button" data-action="select-book" data-id="${esc(b.id)}">设为学习词书</button></div></div></article>`).join("")+notebooksHTML(notebooks);
}
function renderWordsShell(){
  el.innerHTML=back("#/books","返回词书中心")+heading("大纲词汇","考研英语（一） · 2024 版")+`<div class="toolbar"><label class="searchbox">${ico("search")}<input id="word-search" type="search" autocomplete="off" aria-label="搜索英文或中文释义" placeholder="搜索英文或中文释义" value="${esc(wordList.q)}"></label><select id="word-filter" aria-label="学习状态">${Object.entries({all:"全部状态",...statusNames}).map(([k,v])=>`<option value="${k}" ${k===wordList.status?"selected":""}>${v}</option>`).join("")}</select><select id="word-sort" aria-label="词表排序"><option value="frequency" ${wordList.sort==="frequency"?"selected":""}>考频优先</option><option value="alpha" ${wordList.sort==="alpha"?"selected":""}>按字母 A–Z</option></select></div><div id="word-list-area" aria-live="polite">正在读取词表…</div>`;
  const change=()=>{Object.assign(wordList,{page:1,scroll:0,anchor:null});updateList().catch(e=>toast(e.message));};
  $("#word-search").oninput=e=>{wordList.q=e.target.value;clearTimeout(listTimer);listTimer=setTimeout(change,170);};
  $("#word-filter").onchange=e=>{wordList.status=e.target.value;change();};
  $("#word-sort").onchange=e=>{wordList.sort=e.target.value;change();};
}
async function updateList(generation=view.generation){
  const id=++listGeneration;
  const params=wordListQuery({page:wordList.page});
  const data=await api("words?"+params);
  if(generation!==view.generation||id!==listGeneration||!$("#word-list-area"))return;
  wordList.page=data.page;
  $("#word-list-area").innerHTML=`<div class="section-head"><span class="eyeline">共 ${Number(data.total).toLocaleString()} 个词条</span></div><div class="listbox">${data.items.length?data.items.map(w=>`<a class="word-row" id="word-row-${esc(w.id)}" href="#/word/${urlId(w.id)}"><div><b lang="en">${esc(w.word)}</b><small>${esc(w.ipa)}</small></div><span class="list-gloss">${esc(w.gloss)}</span>${statusPill(w.status)}${ico("next")}</a>`).join(""):emptyMessage("没有找到匹配的词条")}</div>${data.pages>1?`<div class="pager"><button class="iconbtn" data-action="list-prev" aria-label="上一页" ${data.page<=1?"disabled":""}>${ico("back")}</button><span>第 ${data.page} / ${data.pages} 页</span><button class="iconbtn" data-action="list-next" aria-label="下一页" ${data.page>=data.pages?"disabled":""}>${ico("next")}</button></div>`:""}`;
}
function wordName(w){return typeof w==="string"?w:w?.word||"";}
function familiarButton(w){
  const value=w.status!=="familiar";
  return `<button type="button" class="button ${value?"":"warm"}" data-action="familiar" data-id="${esc(w.id)}" data-value="${value}">${ico(value?"badge":"review")}${value?"标熟":"撤销"}</button>`;
}
function exampleHTML(ex){
  const source=ex.source||"";
  const citation=/^https?:\/\//i.test(ex.url||"")?`<a href="${esc(ex.url)}" target="_blank" rel="noopener noreferrer">${esc(source||"查看出处")} ↗</a>`:esc(source);
  return `<div class="example"><div class="example-en" lang="en">${esc(ex.en)}</div><div class="example-zh">${esc(ex.zh)}</div>${ex.sense?`<div class="example-sense">义项 · ${esc(ex.sense)}</div>`:""}${citation?`<div class="source">${citation}</div>`:""}</div>`;
}
function examExamplesHTML(w){
  if(w.exam_examples?.length)return "<h2>考研真题例句</h2>"+w.exam_examples.map(exampleHTML).join("");
  const ref=w.exam_location;
  if(ref)return `<h2>真题出处</h2><div class="example"><div>${esc(ref.source)}</div><a class="exam-link" href="${esc(ref.url)}" target="_blank" rel="noopener noreferrer">在${esc(ref.host)}查看原文 ↗</a></div>`;
  const url=w.exam_reference?.url||"https://english.deyideyi.com/words/";
  return `<p class="help">本词暂无已定位的真题例句。<a class="exam-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">查看得意英语词汇索引 ↗</a></p>`;
}
function practiceExamplesHTML(examples){
  return examples?.length?`<details class="practice-examples"><summary>补充练习例句</summary>${examples.map(exampleHTML).join("")}</details>`:"";
}
function readableItem(item){
  if(typeof item==="string")return item;
  return Object.values(item||{}).filter(v=>typeof v==="string"&&v).join(" · ");
}
function noteHTML(body){
  return String(body).split(/\n\s*\n/).map(block=>{
    const lines=block.trim().split("\n");
    return lines.every(line=>/^[-•] /.test(line))
      ? `<ul>${lines.map(line=>`<li>${esc(line.slice(2))}</li>`).join("")}</ul>`
      : lines.length===1&&/^(# |记忆要点$|易混对比$|例句$)/.test(lines[0])
        ? `<p><strong>${esc(lines[0].replace(/^# /,""))}</strong></p>`
        : `<p>${esc(block.trim())}</p>`;
  }).join("");
}
function personalConfusables(w,editable=true){
  return `<div class="personal-confusables">${(w.personal_confusables||[]).map(other=>`<div class="lineitem"><div><b lang="en">${esc(other.word)}</b><p>${esc(other.definition)}</p></div>${editable?`<button class="textbutton" data-action="remove-confusable" data-id="${esc(w.id)}" data-other="${esc(other.id)}">移除</button>`:""}</div>`).join("")||'<p class="help">四选一答错后可以把误选词加到这里。</p>'}</div>`;
}
function displaySenses(w){
  return w.display_senses||w.senses.map(s=>({pos:s.pos,meanings:[{text:s.gloss}]}));
}
function senseMeanings({meanings}){
  return meanings.map(({text,emphasis})=>{
    const gloss=esc(text);
    if(emphasis==="rare")return `<strong><em>${gloss}</em></strong>`;
    return emphasis==="key"?`<strong>${gloss}</strong>`:gloss;
  }).join("；");
}
function noteButtons(note){
  editableNotes.set(String(note.id),note);
  return `<div class="row"><button class="textbutton" type="button" data-action="edit-note" data-id="${esc(note.id)}">编辑</button><button class="textbutton" type="button" data-action="delete-note" data-id="${esc(note.id)}">删除</button></div>`;
}
function wordNoteRows(notes){
  return notes.map(n=>`<div class="lineitem"><div class="formatted-note">${noteHTML(n.body)}</div>${noteButtons(n)}</div>`).join("")||
    '<p class="help">还没有笔记。</p>';
}
function wordNoteContent(word){
  return `<h2>我的笔记 · ${word.notes.length}</h2>${wordNoteRows(word.notes)}<div class="study-actions"><button class="button" data-action="new-note" data-id="${esc(word.id)}" data-word="${esc(word.word)}">${ico("note")}添加学习笔记</button></div>`;
}
function wordItems(values){
  const items=(Array.isArray(values)?values:[values]).filter(Boolean);
  return items.length?`<ul class="word-item-list">${items.map(t=>`<li>${esc(readableItem(t))}</li>`).join("")}</ul>`:"";
}
let wordCardSerial=0;
function wordPages(pages){
  const prefix="word-pages-"+(++wordCardSerial);
  const tabs=pages.map(([label],i)=>`<button type="button" class="word-tab" role="tab" id="${prefix}-tab-${i}" aria-controls="${prefix}-pane-${i}" aria-selected="${i===0}" tabindex="${i===0?0:-1}" data-word-page="${i}">${label}</button>`).join("");
  const panes=pages.map(([,body],i)=>`<section class="word-page" role="tabpanel" tabindex="0" id="${prefix}-pane-${i}" aria-labelledby="${prefix}-tab-${i}" ${i?"hidden":""}>${body}</section>`).join("");
  return `<div class="word-pages" data-page-index="0"><div class="word-page-switcher"><div class="word-tabs" role="tablist" aria-label="词卡详情">${tabs}</div>
    ${pages.length>1?`<nav class="word-pagination" aria-label="词卡翻页"><button class="button" type="button" data-word-step="-1" disabled>${ico("back",16)}上一页</button><span class="word-page-count muted" aria-live="polite">1 / ${pages.length}</span><button class="button" type="button" data-word-step="1">下一页${ico("next",16)}</button></nav>`:""}</div>${panes}</div>`;
}
function selectWordPage(root,index,focusTab=false){
  const tabs=Array.from(root.querySelectorAll(".word-tab"));
  const selected=Math.max(0,Math.min(index,tabs.length-1));
  root.dataset.pageIndex=String(selected);
  for(const [i,tab] of tabs.entries()){
    tab.setAttribute("aria-selected",String(i===selected));
    tab.tabIndex=i===selected?0:-1;
    document.getElementById(tab.getAttribute("aria-controls")).hidden=i!==selected;
  }
  const pager=$(".word-pagination",root);
  if(pager){
    $('[data-word-step="-1"]',pager).disabled=selected===0;
    $('[data-word-step="1"]',pager).disabled=selected===tabs.length-1;
    $(".word-page-count",pager).textContent=`${selected+1} / ${tabs.length}`;
  }
  if(focusTab)tabs[selected].focus({preventScroll:true});
  const strip=$(".word-tabs",root),tab=tabs[selected];
  if(tab.offsetLeft<strip.scrollLeft||tab.offsetLeft+tab.offsetWidth>strip.scrollLeft+strip.clientWidth)
    strip.scrollLeft=tab.offsetLeft-Math.max(0,(strip.clientWidth-tab.offsetWidth)/2);
  if(strip.getBoundingClientRect().top<80)strip.scrollIntoView({block:"start"});
}
function wordCard(w,preview=false){
  const extrasOnly=Boolean(w.source);
  const exam=w.exam_reference;
  const source=exam?.url?.startsWith("https://english.deyideyi.com/words/")?`<p class="help word-exam-reference">${esc(exam.note)} <a class="exam-link" href="${esc(exam.url)}" target="_blank" rel="noopener noreferrer">得意英语 ↗</a></p>`:"";
  const pages=extrasOnly?[]:[
    ["真题",examExamplesHTML(w)+source],
    ["例句",w.examples.map(exampleHTML).join("")],
    ["派生",wordItems(w.derivatives)],
    ["词根",wordItems(w.roots)],
    ["易混词",personalConfusables(w,!preview)+wordItems(w.confusables)],
    ["搭配",wordItems(w.collocations)]
  ].filter(([,body])=>body);
  if(!w.exam_examples?.length&&pages.length>1)[pages[0],pages[1]]=[pages[1],pages[0]];
  pages.push(["笔记",`<div data-card-notes="${esc(w.id)}">${wordNoteContent(w)}</div>`]);
  const vocabulary=extrasOnly?lookupSenses(w):`<div class="senses">${displaySenses(w).map(s=>`<div class="sense"><span class="pos">${esc(s.pos)}</span><span>${senseMeanings(s)}</span></div>`).join("")}</div>`;
  return `<article class="word-main paged-word"><div class="word-overview"><div class="word-head"><div><div class="word-identity"><h1 class="headword" lang="en">${esc(w.word)}</h1>${extrasOnly?"":`<span class="word-status">${statusPill(w.status)}</span>`}</div><div class="ipa">${esc(w.ipa)}</div></div><div class="row word-card-actions">${notebookButton(w.id)}${extrasOnly||preview?"":familiarButton(w)}</div></div>${vocabulary}</div>${wordPages(pages)}</article>`;
}
function wordNavigation({previous,next}){
  const button=(word,label,icon)=>{
    const body=`${ico(icon)}<span>${label}${word?`<b lang="en">${esc(word.word)}</b>`:""}</span>`;
    return word?`<a class="button word-step" href="#/word/${urlId(word.id)}">${body}</a>`:
      `<button class="button word-step" type="button" disabled>${body}</button>`;
  };
  return `<nav class="word-nav" aria-label="浏览词条">${button(previous,"上一词","back")}${button(next,"下一词","next")}</nav>`;
}
function renderWord(w,notebookId){
  view.word=w;setFocus(w.id,w.word);
  const mistakes=(w.mistakes||[]).map(m=>`<li>${esc(m.date)} · ${esc(typeNames[m.type]||m.type)} · 误选 ${esc(m.selected_label)}</li>`).join("");
  const memory=w.correct_count||w.wrong_count||w.next_due?`<details class="word-memory"><summary>此词的学习记录</summary><p>答对 ${esc(w.correct_count)} 次 · 答错 ${esc(w.wrong_count)} 次<span data-next-review>${w.next_due?` · 下次复习 ${esc(w.next_due)}`:""}</span></p>${mistakes?`<ul>${mistakes}</ul>`:""}</details>`:"";
  const navigation=notebookId?back("#/notebook/"+urlId(notebookId),"返回单词本"):w.source?back("#/books","返回词书中心"):back("#/words","返回词表")+wordNavigation(w.neighbors);
  el.innerHTML=`<div class="detail">${navigation}${wordCard(w)}${memory?`<div class="details">${memory}</div>`:""}${w.source?"":`<div class="study-actions"><span data-relearn-state ${w.status==="learned"?"":"hidden"}><button class="textbutton" data-action="relearn" data-id="${esc(w.id)}">${ico("review")}重新学习此词</button></span></div>`}</div>`;
}
function studyProgress(mode,home){
  return mode==="review"?`今日复习 ${home.review_done} / ${home.review_total}`:`今日新词 ${home.learn_done} / ${home.learn_total}`;
}
function studyFrame(mode,home,body){
  return `<div class="study-page">${back("#/","返回首页")}<header class="study-head"><div><h1>${modeNames[mode]}</h1><p>${studyProgress(mode,home)}</p></div><button class="textbutton" data-action="goal">${ico("tune")}每日计划</button></header>${body}</div>`;
}
function studyNotesButton(id){
  return `<button class="button" type="button" data-action="study-notes" data-id="${esc(id)}">${ico("note")}笔记</button>`;
}
async function openStudyNotes(id){
  const generation=view.generation;
  const word=await api("words/"+urlId(id));
  if(generation!==view.generation)return;
  showModal(`${dialogTitle("本题笔记")}<div class="study-notes" data-study-notes="${esc(word.id)}">${wordNoteRows(word.notes)}</div><div class="study-actions"><button class="button primary" type="button" data-action="new-note" data-id="${esc(word.id)}" data-word="${esc(word.word)}">添加笔记</button></div>`);
}
function noteRefreshFor(button){
  const studyWord=button.closest("#modal")?$("[data-study-notes]")?.dataset.studyNotes:null;
  const generation=view.generation;
  return async()=>{
    await refreshVisibleNotes();
    if(studyWord&&generation===view.generation)await openStudyNotes(studyWord);
  };
}
async function refreshVisibleNotes(){
  const generation=view.generation;
  if(view.page==="notes"){
    const opened=new Set(Array.from(el.querySelectorAll(".saved-note[open]"),n=>n.dataset.noteId));
    const data=await api("notes");
    if(generation===view.generation)renderNotes(data.items,opened);
  }
  const groups=new Map();
  for(const field of document.querySelectorAll("#content [data-card-notes],#lookup-card[open] [data-card-notes]")){
    const id=field.dataset.cardNotes;
    if(!groups.has(id))groups.set(id,[]);
    groups.get(id).push(field);
  }
  await Promise.all(Array.from(groups,async ([id,fields])=>{
    const word=await api("words/"+urlId(id));
    if(generation!==view.generation)return;
    if(view.word?.id===id)view.word.notes=word.notes;
    for(const field of fields)if(field.isConnected)field.innerHTML=wordNoteContent(word);
  }));
}
function deleteNote(note,onDeleted){
  const terms=note.words.map(w=>w.word);
  confirmAction("删除这条笔记？",terms.length>1?`这条笔记关联了 ${terms.join("、")}，删除后这些词卡都将移除该笔记。`:
    "删除后，AI 助教也将无法引用这条笔记。","删除笔记",()=>api(`notes/${urlId(note.id)}/delete`,{}),async()=>{
      await onDeleted();
      toast("笔记已删除");
    });
}
function questionPrompt(q){
  const senses=(q.senses||[]).map(s=>`<li><span class="pos">${esc(s.pos)}</span> <span>${esc(s.gloss)}</span></li>`).join("");
  return `<h2 class="prompt">${esc(q.prompt)}</h2>${senses?`<ul class="prompt-senses">${senses}</ul>`:""}`;
}
function renderSession(data,selection=null){
  view.home=data.home;view.feedback=null;view.question=null;view.choice=null;view.word=null;view.paused=null;
  const mode=data.mode;
  if(data.kind==="sense"){renderSenseReview(data);return;}
  if(data.kind==="question"){
    const q=data.question;view.question=q;view.word=null;setFocus(q.word_id,q.type==="recall"?q.prompt:"");
    const title=q.similar?(q.options.length===4?"易混词四选一":"易混词辨析"):typeNames[q.type]||"选出正确答案";
    const indicator=mode==="learn"?`第 ${q.round} / 3 轮`:`第 ${q.round||1} 遍`;
    const recall=q.type==="recall";
    const spell=q.type==="spelling";
    const hint=q.hint?`<p class="question-hint" ${recall||spell?'lang="en"':""}>${esc(q.hint)}</p>`:"";
    const controls=spell?`<label class="field"><span>英文词头</span><input id="spelling-answer" lang="en" maxlength="160" autocomplete="off" autocapitalize="off" spellcheck="false" value="${esc(selection||"")}"></label>`:
      recall?`<div class="row recall-actions">${q.options.map(o=>`<button class="button ${o.id==="known"?"primary":""}" data-action="submit-answer" data-id="${esc(o.id)}">${esc(o.label)}</button>`).join("")}</div>`:
      `<div class="options" role="group" aria-label="答案选项">${q.options.map((o,i)=>`<button type="button" class="choice" aria-pressed="false" data-action="choose" data-id="${esc(o.id)}"><i>${String.fromCharCode(65+i)}</i><span>${esc(o.label)}</span></button>`).join("")}</div>`;
    const confirm=recall?"":'<button class="button primary" data-action="submit-answer" disabled>确认答案 '+ico("arrow")+'</button>';
    const familiar=familiarButton({id:q.word_id,status:"learning"});
    const notes=studyNotesButton(q.word_id);
    const footer=recall?"":`<div class="study-actions split"><div class="row">${familiar}${notes}</div>${confirm}</div>`;
    const ipa=recall&&q.ipa?`<p class="ipa recall-ipa">${esc(q.ipa)}</p>`:"";
    const recallTools=recall?`<div class="row">${q.hint?"":'<button class="button" data-action="hint">提示</button>'}${notes}</div>`:"";
    el.innerHTML=studyFrame(mode,data.home,`<section class="study-box ${recall?"recall-box":""}"><div class="between"><span class="pill">${title}</span><div class="row recall-meta">${recall?familiar:""}<span class="eyeline">${indicator}</span></div></div>${questionPrompt(q)}${ipa}<div id="practice-hint" aria-live="polite">${hint}</div>${recallTools}${controls}${footer}</section>`);
    if(spell){
      const input=$("#spelling-answer");
      const update=()=>{view.choice=input.value.trim()?input.value:null;$('[data-action="submit-answer"]',el).disabled=!view.choice;};
      input.oninput=update;update();
      input.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing&&view.choice)$('[data-action="submit-answer"]',el).click();};
    }else if(!recall&&q.options.some(option=>option.id===selection))selectChoice(selection);
  }else{
    setFocus(null,"");
    el.innerHTML=studyFrame(mode,data.home,`<section class="study-box completion">${ico("badge",38)}<h2>${data.home[mode==="learn"?"learn_total":"review_total"]?"本组任务已完成":mode==="learn"?"今天没有新词任务":"今天没有待复习词"}</h2><p>${data.home.checked?"今日已打卡。":mode==="learn"?"可从首页查看今日复习。":"可从词书中浏览已学单词。"}</p><a href="#/" class="button primary">返回首页 ${ico("arrow")}</a></section>`);
  }
}
function selectChoice(id){
  view.choice=id;
  el.querySelectorAll(".choice").forEach(button=>{
    const active=button.dataset.id===id;
    button.classList.toggle("selected",active);
    button.setAttribute("aria-pressed",String(active));
  });
  $('[data-action="submit-answer"]',el).disabled=false;
}
function practiceActions(actions){
  return `<div class="study-actions split practice-actions"><div class="row">${actions}</div><button class="button primary" data-action="next-question">继续 ${ico("arrow")}</button></div>`;
}
function whyButton(){
  return `<button class="button" data-action="why">${ico("spark")}为什么错</button>`;
}
function renderPracticeCard(word){
  view.question=null;view.choice=null;view.word=word;setFocus(word.id,word.word);
  const actions=(view.feedback&&!view.feedback.correct?whyButton():"")+studyNotesButton(word.id);
  el.innerHTML=studyFrame(view.page,view.home,`<section class="practice-card">${wordCard(word)}${practiceActions(actions)}</section>`);
  window.scrollTo({top:0,behavior:"instant"});
}
function renderFeedback(response,question){
  view.feedback={...response,token:question.token,prompt:question.prompt};view.home=response.home;view.question=null;view.choice=null;view.word=null;setFocus(response.word_id,wordName(response.word));
  if(response.card){
    renderPracticeCard(response.card);
    if(response.correct&&!response.celebrate)toast(view.page==="learn"&&response.streak===3?"这个词已完成":"记住了一次",null,"check",1800);
    return;
  }
  const mistake=response.mistake?`<p class="muted">${esc(response.mistake.word)} · ${esc(response.mistake.definition)}</p>`:"";
  const hint=view.page==="learn"?"此词回到第一轮，稍后再练。":"本轮全部词答完后，再集中复习此词。";
  const collect=response.can_collect?`<button class="button" data-action="collect-confusable" data-collected="${response.confusable_collected}">${confusableLabel(response.confusable_collected)}</button>`:"";
  const actions=whyButton()+collect+notebookButton(response.word_id)+familiarButton({id:response.word_id,status:"learning"})+studyNotesButton(response.word_id);
  el.innerHTML=studyFrame(view.page,response.home,`<section class="study-box feedback wrong"><h2>再记一次</h2><p class="muted">你的选择 · ${esc(response.selected_label)}</p>${mistake}<p><strong>正确答案</strong> · ${esc(response.correct_label)}</p><p class="feedback-definition"><b lang="en">${esc(response.word)}</b> · ${esc(response.definition)}</p>${examExamplesHTML(response)}${practiceExamplesHTML(response.example?[response.example]:[])}<p class="help">${hint}</p>${practiceActions(actions)}</section>`);
  window.scrollTo({top:0,behavior:"instant"});
}
function confusableLabel(collected){return collected?"取消加入易混词":"加入本词的易混词";}
function setConfusableButton(button,collected){
  button.dataset.collected=String(collected);
  button.textContent=confusableLabel(collected);
}
function renderProfile(p){
  view.profile=p;view.home=p.home;
  const stats=[[p.home.streak,"连续打卡（天）"],[p.correct_count,"累计答对"],[p.wrong_count,"累计答错"]];
  const section=(icon,title,content)=>`<section class="panel"><div class="panel-header"><h2>${ico(icon)}${title}</h2></div>${content}</section>`;
  const flags=p.weak_words.map(w=>`<div class="lineitem"><div><a href="#/word/${urlId(w.id)}"><b>${esc(w.word)}</b></a><span class="muted"> · ${esc(w.due||"待安排")}</span></div><button class="textbutton" data-action="unflag" data-id="${esc(w.id)}">撤销薄弱标记</button></div>`).join("");
  const dates=p.history.map(d=>`<div class="lineitem"><div><b>${esc(d.date)}</b><p class="muted">三轮通过 ${d.learned} · 复习答对 ${d.reviewed} · 标熟 ${d.marked}</p></div><span class="pill ${d.checked?"":"neutral"}">${d.checked?"已打卡":"未打卡"}</span></div>`).join("");
  el.innerHTML=heading("我的学习")+`<div class="profile-stats">${stats.map(([val,label])=>`<div class="stat"><b>${esc(val??0)}</b><small>${label}</small></div>`).join("")}</div><div class="section-head"><h2>记忆管理</h2><div class="row"><a class="textbutton" href="#/model">${ico("spark")}模型设置</a><button class="textbutton" data-action="goal">${ico("tune")}每日计划</button></div></div>`+
    `<a class="panel notes-entry between" href="#/notes"><span class="row">${ico("note")}<strong>学习笔记</strong></span><span class="row muted">${p.note_count} 条 ${ico("next")}</span></a>`+
    section("flag","薄弱词",flags||'<p class="help">保存笔记时勾选「标为薄弱点」，即可安排到明天的计划。</p>')+
    section("badge","掌握状态",'<div class="row"><button class="button" data-action="memory-list" data-id="learned">查看已学词</button><button class="button" data-action="memory-list" data-id="familiar">查看标熟词</button></div>')+
    section("calendar","打卡记录",dates||'<p class="help">完成当天的新词和复习任务后，这里会显示打卡记录。</p>');
}
function renderNotes(notes,opened=new Set()){
  const rows=notes.map(n=>{
    const title=n.body.split("\n").find(line=>line.trim())?.replace(/^#\s*/,"")||"学习笔记";
    return `<details class="panel saved-note" data-note-id="${esc(n.id)}" ${opened.has(String(n.id))?"open":""}><summary><strong>${esc(title.length>64?title.slice(0,64)+"…":title)}</strong><small class="muted">${esc(n.words.map(w=>w.word).join(" / ")||"通用学习笔记")}</small></summary><div class="formatted-note">${noteHTML(n.body)}</div><div class="study-actions">${noteButtons(n)}</div></details>`;
  }).join("");
  el.innerHTML=back("#/me","返回我的")+heading("学习笔记",`${notes.length} 条`)+(rows||emptyMessage("还没有学习笔记"));
}
async function toggleFamiliar(id,value){
  const generation=view.generation;
  const question=view.question,selection=view.choice,paused=view.paused;
  const r=await api("familiar",{word_id:id,value,question_token:paused?.question.token||null});
  if(view.generation!==generation)return;
  view.home=r.home;
  if(!value&&paused){
    if(r.question_restored){
      renderSession({mode:view.page,kind:"question",question:paused.question,home:r.home},paused.selection);
    }else{
      await route(true);
      toast("练习进度已更新，已接续当前题目。");
    }
    return;
  }
  const card=$(".word-main",el);
  if(card&&view.word?.id===id){
    view.word=r.card;
    $(".word-status",card).innerHTML=statusPill(r.card.status);
    const button=$('[data-action="familiar"]',card);
    button.classList.toggle("warm",r.familiar);
    button.dataset.value=String(!r.familiar);
    button.innerHTML=r.familiar?ico("review")+"撤销":ico("badge")+"标熟";
    const progress=$(".study-head p",el);
    if(progress)progress.textContent=studyProgress(view.page,r.home);
    const relearn=$("[data-relearn-state]",el);
    if(relearn)relearn.hidden=r.card.status!=="learned";
    const nextReview=$("[data-next-review]",el);
    if(nextReview)nextReview.textContent=r.card.next_due?` · 下次复习 ${r.card.next_due}`:"";
    card.classList.toggle("familiar-flash",value);
  }else{
    if(question)view.paused={question,selection};
    renderPracticeCard(r.card);
  }
  if(r.celebrate)celebrate(r.home,()=>{if(view.generation===generation)return toggleFamiliar(id,false);});
}
function confirmAction(title,description,buttonLabel,onConfirm,afterConfirm){
  showModal(`${dialogTitle(title)}<p>${esc(description)}</p><div class="study-actions"><button class="button" data-action="close-modal">取消</button><button class="button primary" type="button" id="confirm-operation">${esc(buttonLabel)}</button></div><div class="inline-error" id="confirm-error"></div>`);
  $("#confirm-operation").onclick=async e=>{
    const button=e.currentTarget,error=$("#confirm-error");
    button.disabled=true;
    try{await onConfirm();}catch(problem){error.textContent=problem.message;button.disabled=false;return;}
    closeModal();
    if(afterConfirm)try{await afterConfirm();}catch(problem){toast(problem.message,null,"flag");}
  };
}
async function handleAction(button){
  const {action,id}=button.dataset;
  switch(action){
    case "close-modal":closeModal();return;
    case "retry":await route(false);return;
    case "goal":await openGoal();return;
    case "select-book":await api("books/select",{book_id:id});await route(false);toast("已设为学习词书");return;
    case "list-prev":case "list-next":
      wordList.page+=action==="list-next"?1:-1;wordList.scroll=0;wordList.anchor=null;await updateList();window.scrollTo({top:0,behavior:"instant"});return;
    case "choose":
      if(!view.question)return;
      selectChoice(id);return;
    case "hint":{
      const q=view.question;
      const result=await api("session/hint",{token:q.token});
      if(q!==view.question)return;
      q.hint=result.hint;
      $("#practice-hint").innerHTML=`<p class="question-hint" lang="en">${esc(q.hint)}</p>`;
      button.remove();return;
    }
    case "collect-confusable":{
      const state=await api("confusables",{token:view.feedback.token,add:button.dataset.collected!=="true"});
      setConfusableButton(button,state.collected);
      return;
    }
    case "remove-confusable":{
      await api("confusables/remove",{word_id:id,other:button.dataset.other});
      if(view.word?.id!==id)return;
      view.word.personal_confusables=view.word.personal_confusables.filter(x=>x.id!==button.dataset.other);
      const list=$(".personal-confusables",el);
      list.outerHTML=personalConfusables(view.word);
      return;
    }
    case "submit-answer":{
      const q=view.question,atPage=view.page;
      const choice=q?.type==="recall"?id:view.choice;
      if(!q||!choice)return;
      const result=await api("answer",{token:q.token,choice});
      if(view.page!==atPage||view.question?.token!==q.token)return;
      renderFeedback(result,q);
      if(result.celebrate)celebrate(result.home);
      return;
    }
    case "next-question":await route(true);return;
    case "why":window.openChat({why:true});return;
    case "study-notes":await openStudyNotes(id);return;
    case "familiar":await toggleFamiliar(id,button.dataset.value==="true");return;
    case "new-note":window.openNoteEditor({word_id:id,word:button.dataset.word,body:"",onSaved:noteRefreshFor(button)});return;
    case "add-to-notebook":await openNotebookPicker(id);return;
    case "new-notebook":openNotebookCreator();return;
    case "remove-notebook-word":
      await api("notebooks/"+urlId(button.dataset.notebook)+"/words",{word_id:id,add:false});
      if(view.page==="notebook")await route(false);
      toast("已移出单词本");return;
    case "edit-note":{
      const n=editableNotes.get(id);
      if(n)window.openNoteEditor({...n,note_id:n.id,onSaved:noteRefreshFor(button)});return;
    }
    case "delete-note":{
      const n=editableNotes.get(id);
      if(n)deleteNote(n,noteRefreshFor(button));return;
    }
    case "unflag":await api(`weak/${urlId(id)}/remove`,{});await route(false);toast("已撤销薄弱标记");return;
    case "memory-list":Object.assign(wordList,{status:id,q:"",page:1,scroll:0,anchor:null});go("#/words");return;
    case "relearn":
      confirmAction("将这个词重新列为新词？","它会回到学习队列，重新从第一轮开始。原有错因和笔记仍可查看。","重新学习",async()=>{const result=await api("relearn",{word_id:id});await route(false);toast("已重新列为新词");if(result.celebrate)setTimeout(()=>celebrate(result.home),0);});return;
  }
}
document.addEventListener("click",async e=>{
  const pageButton=e.target.closest("[data-word-page],[data-word-step]");
  if(pageButton){
    const root=pageButton.closest(".word-pages");
    const target=pageButton.hasAttribute("data-word-page")?Number(pageButton.dataset.wordPage):
      Number(root.dataset.pageIndex)+Number(pageButton.dataset.wordStep);
    selectWordPage(root,target,pageButton.hasAttribute("data-word-step"));
    return;
  }
  const a=e.target.closest(".word-row");
  if(a){wordList.scroll=window.scrollY;wordList.anchor=null;}
  const link=e.target.closest('a[href="#/words"]');
  if(link&&view.page==="books"){Object.assign(wordList,{q:"",status:"all",sort:"frequency",page:1,scroll:0,anchor:null});}
  const b=e.target.closest("button[data-action]");
  if(!b||b.disabled||pending)return;
  pending=true;
  try{await handleAction(b);}catch(error){if($("#modal").open)closeModal();toast(error.message,null,"flag");}finally{pending=false;}
});
document.addEventListener("keydown",event=>{
  const tab=event.target.closest("[data-word-page]");
  if(!tab||!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
  event.preventDefault();
  const root=tab.closest(".word-pages"),index=Number(tab.dataset.wordPage);
  const last=root.querySelectorAll(".word-tab").length-1;
  const target={ArrowLeft:index===0?last:index-1,ArrowRight:index===last?0:index+1,Home:0,End:last}[event.key];
  selectWordPage(root,target,true);
});
$("#modal").addEventListener("click",e=>{if(e.target===$("#modal")){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeModal();}});
$(".skip").onclick=e=>{e.preventDefault();el.focus();};
window.addEventListener("hashchange",()=>route());
route();
