(function(){
const runs=[];
let experiment,controller,comparison;
let $=id=>document.getElementById(id),all=selector=>document.querySelectorAll(selector);
let esc=value=>String(value??'').replace(/[&<>"']/g,c=>`&#${c.charCodeAt(0)};`),labels={local:'离线规则',deepseek:'DeepSeek',custom:'自定义'};
let stat=(label,value)=>`<div class="stat"><small>${esc(label)}</small><b>${esc(value)}</b></div>`;
let toast=message=>{const node=$('toast');if(node){node.textContent=message;node.hidden=false;setTimeout(()=>node.hidden=true,4000)}};
let post=async(path,body,receive,signal)=>{const response=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});if(!response.ok)throw Error((await response.json().catch(()=>({}))).error||`服务错误 ${response.status}`);if(!receive)return response.json();const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();let buffer='';while(true){const {value,done}=await reader.read();if(done)throw Error('连接已断开');buffer+=value;const frames=buffer.split('\n\n');buffer=frames.pop();for(const frame of frames){if(!frame.startsWith('data: '))continue;const event=JSON.parse(frame.slice(6));if(event.type==='error')throw Error(event.message);receive(event);if(event.type==='done')return}}};
let download=(name,data,csv=false)=>{const blob=new Blob([csv?'﻿'+data:JSON.stringify(data,null,2)],{type:csv?'text/csv;charset=utf-8':'application/json'}),link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download=`${name}-${Date.now()}.${csv?'csv':'json'}`;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),3000)};
function setupLab(){
  $('split').replaceChildren(new Option('全部用例',''));
  for(const [k,v] of Object.entries({regression:'回归集',challenge:'挑战集'}))$('split').add(new Option(v,k));
  for(const group of new Set(db.cases.map(c=>c.group)))$('split').add(new Option(group,group));
  $('cases').innerHTML=db.cases.map(c=>`<label><input type="checkbox" value="${c.id}"> ${c.id} · ${esc(c.group)}　${esc(c.first?c.first+' → ':'')}${esc(c.question)}</label>`).join('');
  $('subject').onchange=()=>{$('variant').disabled=$('subject').value==='local';if($('variant').disabled)$('variant').value='full'};
  $('subject').onchange();$('split').onchange=()=>choose(5);$('cases').onchange=countSelected;
  $('five').onclick=()=>choose(5);$('all').onclick=()=>choose(100);$('none').onclick=()=>choose(0);choose(5);
  $('run').onclick=runLab;$('stop').onclick=()=>controller?.abort();
  $('json').onclick=()=>download('知阅实验',experiment);
  $('csv').onclick=()=>{
    const csvCell=x=>'"'+String(x??'').replace(/^[\s]*[=+@-]/,"'$&").replaceAll('"','""')+'"';
    const rows=[['模型','方案','编号','分组','首轮','问题','预期调用','实际调用','工具参数正确','回答核对','异常处理','回答','缺失','毫秒','Tokens']];
    for(const r of experiment.rows){const c=r.case,s=r.scores;rows.push([experiment.label,experiment.variant,c.id,c.split,c.first,c.question,JSON.stringify(c.calls),JSON.stringify(r.calls),s.tool_ok,s.answer_ok,s.abnormal_ok,r.reply,s.missing.join(';'),r.ms,r.tokens])}
    download('知阅评测明细',rows.map(row=>row.map(csvCell).join(',')).join('\r\n'),true);
  };
}
function selectedIds(){return Array.from(all('#cases input:checked'),i=>Number(i.value))}
function countSelected(){$('selected').textContent=`已选 ${selectedIds().length} 条 · 展开勾选用例`}
function choose(n){const filter=$('split').value;all('#cases input').forEach((box,i)=>{const c=db.cases[i];box.parentElement.hidden=!!filter&&filter!==c.split&&filter!==c.group;box.checked=!box.parentElement.hidden&&n-->0});countSelected()}
function summary(rows){
  const groups=[['工具与参数',rows.filter(r=>r.case.calls.length),'tool_ok'],['正常回答核对',rows.filter(r=>!r.case.abnormal),'answer_ok'],['异常处理',rows.filter(r=>r.case.abnormal),'abnormal_ok']];
  return groups.map(([name,set,key])=>{const valid=set.filter(r=>r.scores[key]!=null);const n=valid.filter(r=>r.scores[key]).length;return {name,score:valid.length?Number((100*n/valid.length).toFixed(1)):null,detail:`${n}/${valid.length} · 待核 ${set.length-valid.length}`}})
}
function record(r){
  const rows=experiment.rows;rows.push(r);$('results').hidden=false;$('bar').value=rows.length;
  $('metrics').innerHTML=summary(rows).map(s=>stat(s.name+' '+s.detail,s.score==null?'—':s.score+'%')).join('')+stat('平均耗时 / 总 tokens',`${Math.round(rows.reduce((n,x)=>n+x.ms,0)/rows.length)} ms / ${experiment.mode==='local'?0:rows.some(x=>x.tokens==null)?'未知':rows.reduce((n,x)=>n+x.tokens,0)}`);
  const s=r.scores,c=r.case;const mark=b=>b==null?'待核':b?'通过':'未通过';
  const title=`${c.id} · ${c.question}　工具 ${mark(s.tool_ok)} / 回答 ${mark(s.answer_ok)}`;
  $('rows').insertAdjacentHTML('beforeend',`<details><summary>${esc(title)}</summary><pre>${esc(JSON.stringify(r,null,2))}</pre></details>`);
}
function compare(){
  const same=runs.filter(r=>r.ids.join()===experiment.ids.join());$('comparison').hidden=false;
  const names=same.map((r,i)=>`${i+1}. ${r.label} · ${r.mode==='local'?'规则':r.variant}`);
  const sets=same.map(r=>summary(r.rows));
  comparison?.destroy();comparison=new Chart($('compare'),{type:'bar',data:{labels:names,datasets:sets[0].map((s,i)=>({label:s.name+' %',data:sets.map(set=>set[i].score),backgroundColor:['#288d71','#5689bd','#d29953'][i],borderRadius:4}))},options:{maintainAspectRatio:false,scales:{y:{min:0,max:100}}}});
  $('runs').innerHTML=names.map((name,i)=>`<p class="sub">${esc(name)}　${sets[i].map(s=>s.detail).join(' ｜ ')}</p>`).join('');
}
async function runLab(){const mode=$('subject').value,p=db.profiles[mode],variant=$('variant').value,ids=selectedIds();
  if(!ids.length)return toast('请先选择用例');
  if(mode!=='local'){
    if(!p?.version)return toast('请先在 API 设置中保存对应模型');
    if(!confirm(`即将向 ${p.base} 的 ${p.model} 发送 ${ids.length} 个测试用例，含多轮和多次工具请求，可能计费。停止不能撤销已发请求。继续？`))return;
  }
  experiment={mode,variant,ids,label:p?.model||labels.local,time:new Date().toISOString(),rows:[]};controller=new AbortController();
  const controls=all('#lab .filters button:not(#stop),#lab select,#cases input');controls.forEach(b=>b.disabled=true);$('stop').disabled=false;
  $('rows').replaceChildren();$('bar').max=ids.length;$('bar').value=0;$('results').hidden=$('comparison').hidden=true;
  try{await post('evaluate',{mode,version:p?.version,variant,ids,confirm:mode!=='local'},e=>{
    if(e.type==='begin')$('progress').textContent=`正在处理 #${e.id} · ${experiment.rows.length}/${ids.length}`;
    if(e.type==='score')record(e);
    if(e.type==='done'){$('progress').textContent=`已完成 ${experiment.rows.length} 条`;runs.push(experiment);compare()}
  },controller.signal)}catch(e){$('progress').textContent=e.name==='AbortError'?'已停止，保留已完成的结果':e.message}
  finally{controls.forEach(b=>b.disabled=false);$('subject').onchange();$('json').disabled=$('csv').disabled=!experiment.rows.length;$('stop').disabled=true;controller=null}
}
window.setupLab=setupLab;
})();
