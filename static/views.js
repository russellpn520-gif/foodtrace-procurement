// Presentation layers share the signed commands, contract receipts and SQL model.
'use strict';
const view=(['a','b','c'].includes(q.get('view'))?q.get('view'):sessionStorage.getItem('ft-view'))||'a';
sessionStorage.setItem('ft-view',view);
document.body.dataset.view=view;
const switcher=document.createElement('div');switcher.className='switcher';
function syncSwitcher(){
switcher.innerHTML=[['a','Field ledger'],['b','Console'],['c','Passports']].map(([key,name])=>{
 const url=new URL(location.href);url.searchParams.set('view',key);
 return `<a href="${esc(url.pathname+url.search)}" class="${key===view?'chosen':''}" title="${name}" aria-label="${name}">${key.toUpperCase()}</a>`
}).join('');
}
syncSwitcher();
$('#network').before(switcher);
function inspectBatch(id){
 const f=items.find(x=>x.id===id);if(!f)return;
 const modal=$('#modal');modal.className='inspector';
 modal.innerHTML=`<div class="row"><h2>${esc(f.name)} · ${fmt(id)}</h2><button id="close">Close</button></div>
 <div class="stack spaced">${detail(f)}${historyPanel(f)}<a class="btn primary" href="/manage?id=${f.id}">Open operations →</a><a class="btn" href="/trace?id=${f.id}">Full history →</a></div>`;
 modal.showModal();$('#close').onclick=()=>modal.close();
}
function auditStream(data){
 const rec=data.flatMap(f=>f.history.map(h=>({...h,food:f}))).sort((a,b)=>b.blockNumber-a.blockNumber).slice(0,6);
 return `<aside class="audit panel"><div class="row"><h2>Recent events</h2><span class="pulse">EVM</span></div>
 ${rec.map(h=>`<button type="button" class="logrow" data-audit="${h.food.id}"><small>#${h.blockNumber} · ${fmt(h.food.id)}</small><strong>${label[h.event]}</strong><code>${short(h.txHash)} ↗</code></button>`).join('')||'<p>No events yet.</p>'}</aside>`;
}
function viewOverview(data){
 if(view==='c'){
  $('.title h1').textContent='Produce passports';
  if(!demo)$('.title p').textContent='Open a passport to inspect its origin, signers and purchase status.';
  $('.toolbar h2').textContent='The collection';
 }
 if(view==='b'){
  $('.title h1').textContent='Operations console';
  if(!demo)$('.title p').textContent='Check approvals and inspect the latest contract events.';
  const workspace=document.createElement('div');workspace.className='workspace';
  $('.ledger').before(workspace);workspace.append($('.ledger'));
  workspace.insertAdjacentHTML('beforeend',auditStream(data));
  const block=Math.max(0,...data.flatMap(f=>f.history.map(h=>h.blockNumber)));
  const gas=data.reduce((s,f)=>s+f.history.reduce((v,h)=>v+h.gasUsed,0),0);
  $('.hero').insertAdjacentHTML('beforeend',`<div class="telemetry"><div>Last event block<b>#${block}</b></div><div>Batch event gas<b>${gas.toLocaleString('en-US')}</b></div></div>`);
 }
}
function viewList(list){
 const t=$('tbody');
 if(view==='c'){
  t.innerHTML=list.map(f=>`<tr data-id="${f.id}"><td>
  <div class="row"><span class="serial">${fmt(f.id)}</span>${check(f)}</div>
  <button class="artwork" data-audit="${f.id}" aria-label="Inspect ${esc(f.name)} passport">${art(f.name)}</button>
  <a class="crop" href="/trace?id=${f.id}">${esc(f.name)}</a><div class="place">${esc(f.origin)}</div>
  <div class="row tagline">${pill(...status(f))}<strong>${f.amountCents?money(f.amountCents):'—'}</strong></div>
  <div class="row strip"><span>${day(f.productionDate)}</span><b>Open ↗</b></div></td></tr>`).join('');
 }else if(view==='a'){
  t.querySelectorAll('tr').forEach(tr=>{
   const b=document.createElement('button'),f=list.find(x=>x.id===Number(tr.dataset.id));
   b.className='expand';b.textContent='+';b.setAttribute('aria-label','Expand '+fmt(f.id));b.setAttribute('aria-expanded','false');
   tr.lastElementChild.replaceChildren(b);
   b.onclick=e=>{e.stopPropagation();const open=b.textContent==='+';b.textContent=open?'−':'+';b.setAttribute('aria-expanded',String(open));
    if(!open){tr.nextElementSibling.remove();return}
    tr.insertAdjacentHTML('afterend',`<tr class="inline"><td colspan="6"><div class="flex">${f.history.map(h=>`<span>${label[h.event]}<small>Block ${h.blockNumber}</small></span>`).join('<i>→</i>')}<a class="link" href="/trace?id=${f.id}">Trace ↗</a><a class="link" href="/manage?id=${f.id}">Operations ↗</a></div></td></tr>`)};
  })
 }
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button[data-audit]');if(b)inspectBatch(Number(b.dataset.audit));
});
function adaptDetail(f){
 if(!f)return;
 if(view==='b'&&location.pathname==='/manage')$('.details>.stack').insertAdjacentHTML('beforeend',historyPanel(f));
 if(view==='c'){
  const tile=$('.details .fruit')?.closest('.panel');
  if(tile){tile.classList.add('stamp');tile.insertAdjacentHTML('afterbegin','<span class="serial">PRODUCE PASSPORT / '+fmt(f.id)+'</span>')}
 }
}
