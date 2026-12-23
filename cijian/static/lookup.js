"use strict";

const lookupDialog=document.getElementById("quick-lookup");
const sourceNames={book:"考纲词书",dictionary:"本地词典",ai:"AI 释义",missing:"暂无释义"};
let lookupRequest=0;

function lookupSenses(entry){
  const rows=displaySenses(entry).map(s=>`<li><span class="pos">${esc(s.pos)}</span> ${senseMeanings(s)}</li>`).join("");
  return `<p class="help lookup-source">${sourceNames[entry.source]}</p>${rows?`<ul class="lookup-senses">${rows}</ul>`:'<p class="help">仍可收藏这个词，或打开 AI 助教继续询问。</p>'}`;
}

function notebookButton(id){
  return `<button class="button" type="button" data-action="add-to-notebook" data-id="${esc(id)}">${ico("library")}加入单词本</button>`;
}

function notebooksHTML(items){
  const links=items.map(book=>`<a class="notebook-link between" href="#/notebook/${urlId(book.id)}"><span>${esc(book.name)}</span><span class="row muted">${book.total} 词 ${ico("next")}</span></a>`).join("");
  return `<section class="panel"><div class="panel-header"><h2>${ico("library")}我的单词本</h2><button class="button" data-action="new-notebook">新建单词本</button></div>${links||'<p class="help">收藏想再看的单词。</p>'}</section>`;
}

function renderNotebook(book){
  const rows=book.items.map(word=>`<div class="notebook-item between">
    <a href="#/word/${urlId(word.id)}?notebook=${urlId(book.id)}"><b lang="en">${esc(word.word)}</b><span>${esc(word.senses[0]?.gloss||"暂无释义")}</span></a>
    <button class="textbutton" data-action="remove-notebook-word" data-notebook="${esc(book.id)}" data-id="${esc(word.id)}" aria-label="移除 ${esc(word.word)}">移除</button>
  </div>`).join("");
  el.innerHTML=back("#/books","返回词书中心")+heading(book.name,`${book.items.length} 词`)+(rows?`<section class="listbox">${rows}</section>`:emptyMessage("这个单词本还没有词"));
}

async function openNotebookPicker(id){
  const generation=view.generation;
  const {items}=await api("notebooks?"+new URLSearchParams({word_id:id}));
  if(view.generation!==generation)return;
  const choices=items.map(book=>`<button class="button between" type="button" data-book-id="${esc(book.id)}" data-collected="${Boolean(book.contains_word)}"><span>${esc(book.name)}</span><span class="muted">${book.contains_word?"取消收藏":"收藏 · "+book.total+" 词"}</span></button>`).join("");
  showModal(`${dialogTitle("加入单词本","notebook-dialog-title")}<div class="notebook-picker">${choices}</div><p id="notebook-error" class="inline-error" role="alert"></p><div class="study-actions"><button class="button primary" type="button" id="create-notebook">新建并收藏</button></div>`);
  $("#create-notebook").onclick=()=>openNotebookCreator(id);
  $(".notebook-picker").onclick=async event=>{
    const button=event.target.closest("[data-book-id]");
    if(!button||button.disabled)return;
    const error=$("#notebook-error");
    const add=button.dataset.collected!=="true";
    button.disabled=true;
    try{
      const state=await api("notebooks/"+urlId(button.dataset.bookId)+"/words",{word_id:id,add});
      if(button.isConnected){
        button.dataset.collected=String(state.contains_word);
        button.lastElementChild.textContent=state.contains_word?"取消收藏":"收藏 · "+state.total+" 词";
        error.textContent="";
      }
      toast(state.contains_word?"已加入单词本":"已取消收藏");
    }catch(problem){
      error.textContent=problem.message;
    }finally{
      button.disabled=false;
    }
  };
}

function openNotebookCreator(id=null){
  showModal(`${dialogTitle("新建单词本")}<form id="new-notebook" class="field"><label for="notebook-name">单词本名称</label><input id="notebook-name" minlength="1" maxlength="40" autocomplete="off" required><p class="inline-error" role="alert"></p><div class="study-actions"><button class="button primary" type="submit">${id?"创建并收藏":"创建"}</button></div></form>`);
  const form=$("#new-notebook");
  form.onsubmit=async event=>{
    event.preventDefault();
    const button=$("button[type=submit]",form);
    button.disabled=true;
    try{
      await api("notebooks",{name:$("#notebook-name").value,word_id:id});
      if(!form.isConnected)return;
      closeModal();
      if(view.page==="books")await route(false);
      toast(id?"已收藏到新单词本":"单词本已创建");
    }catch(problem){$(".inline-error",form).textContent=problem.message;button.disabled=false;}
  };
  $("#notebook-name").focus();
}

const lookupAreas=".word-main,.study-box,.test-result,.chat-answer,.saved-note";
const lookupToken=/[A-Za-z]+(?:[-'’][A-Za-z]+)*/g;
const sentenceSegmenter=typeof Intl.Segmenter==="function"?new Intl.Segmenter("en",{granularity:"sentence"}):null;

function selectedLookup(event){
  const area=event.target.closest(lookupAreas);
  if(!area||event.target.closest("button,select,input,textarea,a,[contenteditable=true]"))return null;
  const selection=window.getSelection();
  if(!selection?.rangeCount||selection.isCollapsed)return null;
  const range=selection.getRangeAt(0);
  const node=range.startContainer;
  if(node.nodeType!==Node.TEXT_NODE||range.endContainer!==node||!area.contains(node))return null;
  const raw=range.toString();
  const selected=raw.trim();
  if(!/^[A-Za-z]+(?:[-'’][A-Za-z]+)*$/.test(selected))return null;
  const start=range.startOffset+raw.length-raw.trimStart().length;
  const end=range.endOffset-raw.length+raw.trimEnd().length;
  const hit=Array.from(node.data.matchAll(lookupToken)).find(m=>m.index<=start&&m.index+m[0].length>=end);
  if(!hit)return null;
  const block=node.parentElement.closest("p,li,h1,h2,h3,summary,.example-en,.sense,.exam-passage,.example-zh")||node.parentElement;
  const prefix=document.createRange();
  prefix.selectNodeContents(block);
  prefix.setEnd(node,hit.index);
  const offset=prefix.toString().length;
  const text=block.textContent;
  const segment=sentenceSegmenter?.segment(text).containing(offset);
  const localStart=segment?.index??0;
  const sentence=(segment?.segment??text).slice(Math.max(0,offset-localStart-170),offset-localStart+245).trim();
  return {word:hit[0],sentence};
}

function positionLookup(point){
  const bounds=lookupDialog.getBoundingClientRect();
  lookupDialog.style.setProperty("--lookup-x",Math.max(12,Math.min(point.x,innerWidth-bounds.width-12))+"px");
  const below=point.y+14;
  const above=point.y-bounds.height-14;
  const top=below+bounds.height<=innerHeight-12?below:above>12?above:innerHeight-bounds.height-12;
  lookupDialog.style.setProperty("--lookup-y",Math.max(12,top)+"px");
}

const lookupCard=document.getElementById("lookup-card");
async function openLookupCard(entry){
  if(!["learn","review","tests"].includes(view.page)&&!assistant.open&&!lookupCard.open){
    go("#/word/"+urlId(entry.id));
    return;
  }
  const generation=view.generation;
  const word=await api("words/"+urlId(entry.id));
  if(generation!==view.generation)return;
  lookupCard.innerHTML=`<div class="between lookup-card-bar"><h2>单词卡片</h2><button class="iconbtn" type="button" aria-label="关闭词卡">${ico("close")}</button></div>${wordCard(word,true)}`;
  $(".lookup-card-bar button",lookupCard).onclick=()=>lookupCard.close();
  if(!lookupCard.open)lookupCard.showModal();
  lookupCard.scrollTop=0;
}

async function openQuickLookup(selected,point){
  const request=++lookupRequest;
  const top=`<div class="between"><h2 id="quick-lookup-title" lang="en">${esc(selected.word)}</h2><button class="iconbtn" data-lookup="close" type="button" aria-label="关闭查词">${ico("close")}</button></div>`;
  lookupDialog.innerHTML=top+'<p class="help" role="status">正在查词…</p>';
  if(!lookupDialog.open)lookupDialog.showModal();
  positionLookup(point);
  let entry;
  try{
    entry=await api("lookup",{word:selected.word,sentence:selected.sentence});
  }catch(error){
    if(lookupDialog.open&&request===lookupRequest){
      lookupDialog.innerHTML=top+`<p class="inline-error" role="alert">${esc(error.message)}</p>`;
      positionLookup(point);
    }
    return;
  }
  if(!lookupDialog.open||request!==lookupRequest)return;
  const lemma=entry.lemma||entry.word;
  lookupDialog.innerHTML=top+`${lemma!==selected.word?`<p class="lookup-lemma">原形 · <b lang="en">${esc(lemma)}</b></p>`:""}${entry.ipa?`<p class="ipa">${esc(entry.ipa)}</p>`:""}${lookupSenses(entry)}
    <div class="row lookup-actions">
      ${["book","dictionary"].includes(entry.source)?'<button class="button" type="button" data-lookup="card">查看词卡</button>':""}
      <button class="button" type="button" data-lookup="collect">加入单词本</button>
      <button class="button" type="button" data-lookup="note" ${entry.senses.length?"":"disabled"}>保存释义笔记</button>
      <button class="button primary" type="button" data-lookup="ask">问 AI</button>
    </div>`;
  positionLookup(point);
  lookupDialog.onclick=async event=>{
    if(event.target===lookupDialog){
      const {left,right,top,bottom}=lookupDialog.getBoundingClientRect();
      if(event.clientX<left||event.clientX>right||event.clientY<top||event.clientY>bottom)lookupDialog.close();
      return;
    }
    const action=event.target.closest("[data-lookup]")?.dataset.lookup;
    if(!action)return;
    lookupDialog.close();
    try{
      if(action==="card")await openLookupCard(entry);
      if(action==="collect")await openNotebookPicker(entry.id);
      if(action==="ask")openChat({reference:entry,sentence:selected.sentence});
      if(action==="note"){
        const points=entry.senses.map(s=>"- "+[s.pos,s.gloss].filter(Boolean).join(" ")).join("\n");
        const body=`# ${entry.word}\n\n${points}\n\n来源 · ${sourceNames[entry.source]}`;
        openNoteEditor({words:[{id:entry.id,word:entry.word,can_flag:entry.source==="book"}],body,preview:true});
      }
    }catch(error){toast(error.message,null,"flag");}
  };
}

lookupDialog.addEventListener("click",event=>{
  if(event.target.closest('[data-lookup="close"]')&&lookupDialog.open)lookupDialog.close();
});
lookupDialog.addEventListener("close",()=>{if(!lookupDialog.open){++lookupRequest;lookupDialog.onclick=null;}});
window.addEventListener("hashchange",()=>{
  if(lookupDialog.open)lookupDialog.close();
  if(lookupCard.open)lookupCard.close();
});
document.addEventListener("dblclick",event=>{
  const selected=selectedLookup(event);
  if(selected)openQuickLookup(selected,{x:event.clientX,y:event.clientY});
});
