'use strict';
const $=s=>document.querySelector(s), main=$('#main'), q=new URLSearchParams(location.search);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=n=>'S$'+(n/100).toLocaleString('en-SG',{minimumFractionDigits:2,maximumFractionDigits:2});
const day=t=>new Date(t*1000).toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
const short=s=>s?s.slice(0,7)+'…'+s.slice(-5):'—', fmt=id=>'FT-'+String(id).padStart(3,'0');
const label={FoodRegistered:'Batch registered',OrderCreated:'Order recorded',FoodInspected:'Quality inspection',ReceiptConfirmed:'Receipt confirmed',PayableApproved:'Payable approved'};
const roles=['none','producer','inspector','buyer'];
let C,items=[],demo,signer,account,role=q.get('role')||'buyer',busy=false,timer;
// Only an omitted ID can default to the first batch.
function operationId(){
 const ids=q.getAll('id');
 if(!ids.length)return null;
 const id=Number(ids[0]);
 return ids.length===1&&/^[0-9]+$/.test(ids[0])&&Number.isSafeInteger(id)&&id>0?id:NaN;
}
let pick=operationId(),receipt=null;
const art=n=>{
  const shape=/strawber/i.test(n)?'<path fill="#df5544" d="M6 15C3 3 34 2 30 15Q19 46 6 15"/><path fill="#478048" d="M17 8L11 2L19 5L26 1L24 7L32 9L21 11L17 15L15 11L6 8Z"/><path stroke="#ffe488" stroke-width="2" d="M11 14l1 3m11 -3 -1 3m-5 1v3m2 3v2m-5 -4v2"/>'
  :/lettuce|cabbage/i.test(n)?'<path fill="#91bd52" d="M5 21Q-2 7 10 9Q16 -3 23 6Q35 3 32 19L16 31Z"/><path fill="#609843" d="M2 14Q25 18 24 32Q2 30 2 14"/><path fill="#37855c" d="M33 12Q34 28 16 32Q14 21 33 12"/><path stroke="#e0f8b7" fill="none" d="M25 20L16 32L10 22M18 16L15 8"/>'
  :/blueber/i.test(n)?'<ellipse fill="#5e9348" cx="24" cy="7" rx="8" ry="4"/><circle cx="12" cy="13" r="9" fill="#6678b3"/><circle cx="25" cy="19" r="9" fill="#405583"/><circle cx="13" cy="25" r="9" fill="#384b85"/><path fill="#243866" d="M11 20l3 3 4 -1 -3 3 1 4 -5 -2 -4 1 2 -4 -1 -3Z"/>'
  :/tomato/i.test(n)?'<circle fill="#e44e31" cx="18" cy="20" r="14"/><path fill="#448143" d="M17 7L19 1L21 2L20 7L30 6L22 10L24 15L18 12L11 16L13 10L6 7Z"/><path fill="none" stroke="#ffab71" stroke-width="2" d="M8 21q0 -5 3 -6"/>'
  :'<circle fill="#f0ac48" cx="17" cy="21" r="13"/><path fill="#448143" d="M16 10Q16 0 30 3Q27 12 16 10"/><path d="M8 20q0 -4 4 -6" fill="none" stroke="#ffe892" stroke-width="2"/>';
  return '<span class="fruit"><svg viewBox="0 0 36 36" aria-hidden="true">'+shape+'</svg></span>';
};
const pill=(s,k='')=>`<span class="pill ${k}">${esc(s)}</span>`;
const status=f=>f.approved?['Approved','good']:f.status==='Failed'?['Blocked','bad']:f.status==='Received'?['To approve','blue']:f.status==='Passed'?['Awaiting receipt','blue']:f.amountCents?['Inspect next','wait']:['No order',''];
const check=f=>f.status==='Failed'?pill('Failed','bad'):f.status==='Pending'?pill('Pending','wait'):pill('Passed','good');
const kv=(k,v)=>`<div class="kv"><span>${k}</span><b>${v}</b></div>`;
const networkName=()=>demo?'Demo EVM':C.mode==='anvil'?'Anvil (local)':'Sepolia';
const code=(s,type='tx')=>C.mode==='sepolia'?`<a class="hash link" rel="noopener" target="_blank" href="https://sepolia.etherscan.io/${type}/${esc(s)}">${esc(s)} ↗</a>`:`<span class="hash">${esc(s)}</span>`;
const title=(a,b,c='')=>`<div class="row title"><div><h1>${a}</h1><p>${b}</p></div>${c}</div>`;
function toast(s,err=false){const n=$('#notice'); n.textContent=s;n.className=err?'error':'';n.hidden=false;clearTimeout(timer);timer=setTimeout(()=>n.hidden=true,4500)}
function warn(e){toast(e.code==='ACTION_REJECTED'?'Wallet request cancelled.':e.reason||e.shortMessage||e.message||'Connection failed.',true)}
async function req(path,data){
 const r=await fetch(path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{});
 const j=await r.json(); if(!r.ok)throw Object.assign(new Error(j.error||'Request failed.'),j);return j;
}
function showNetwork(){
 const d=$('#modal');d.className='';d.innerHTML=`<div class="row"><h2>${networkName()} · ${C.chainId}</h2><button id="close">Close</button></div>
 <p>${demo?'Each role uses a disposable test account on this instance. A restart resets this ledger.':C.mode==='anvil'?'Use only a disposable local test account on chain 31337.':'Writes require a Sepolia wallet signature. Anyone can read the ledger.'}</p>`+
 ['FoodTrace','Settlement'].map((x,i)=>kv(x,code(i?C.settlementAddress:C.foodAddress,'address')+(C.deployments?.[x]?'<small>Deployment · block '+C.deployments[x].blockNumber+'</small>'+code(C.deployments[x].txHash):''))).join('')+
 '<a class="btn spaced" href="/deploy">Sepolia setup ↗</a>';d.showModal();$('#close').onclick=()=>d.close();
}
function overview(){
 const approved=items.filter(f=>f.approved),blocked=items.filter(f=>f.status==='Failed');
 const intro=demo?'<span class="samples"><strong>Shared demo</strong><a class="link" href="/trace?id=1">FT-001 approved</a><a class="link" href="/trace?id=2">FT-002 failed</a></span>':'Track produce from registration to payable approval.';
 main.innerHTML=title('Procurement overview',intro,'<a class="btn primary" href="/manage?new=1&role=producer"><span class="plus">+</span> Register batch</a>')+
 `<section class="hero"><div class="kicker">Approved total · all batches</div><div class="amt">${money(approved.reduce((s,f)=>s+f.amountCents,0))}</div>
 <div class="flex"><b>${items.length} batches</b><span>${approved.length} approved</span><span>${items.length-approved.length-blocked.length} open</span><span>${blocked.length} blocked</span></div></section>
 <section class="panel ledger"><div class="row toolbar"><h2>Batch ledger</h2><div class="filters">
 <input type="search" id="search" placeholder="Search ID, crop or origin" aria-label="Search batches">
 <select id="filter" aria-label="Approval status"><option>All statuses</option><option>Open</option><option>Approved</option><option>Blocked</option></select></div></div>
 <div id="results" class="filter-summary" hidden><span id="match-count" role="status"></span><button type="button" id="clear-filters">Clear filters</button></div>
 <div class="table"><table><thead><tr><th>Produce</th><th>Origin</th><th>Order value</th><th>Inspection</th><th>Payable status</th><th></th></tr></thead><tbody></tbody></table><div id="none" class="empty" hidden>No matching batches.</div></div></section>`;
 viewOverview(items);
 function filter(){
 const text=$('#search').value.toLowerCase().trim(),sel=$('#filter').value;
 const list=items.filter(f=>(fmt(f.id)+' '+f.name+' '+f.origin).toLowerCase().includes(text)&&[f.approved?'Approved':f.status==='Failed'?'Blocked':'Open','All statuses'].includes(sel));
 $('#results').hidden=!text&&sel==='All statuses';
 $('#match-count').textContent='Showing '+list.length+' of '+items.length+' batches';
 $('tbody').innerHTML=list.map(f=>`<tr data-id="${f.id}"><td><a class="flex" href="/trace?id=${f.id}">${art(f.name)}<div><strong>${esc(f.name)}</strong><small>${fmt(f.id)}</small></div></a></td><td>${esc(f.origin)}</td><td class="num">${f.amountCents?money(f.amountCents):'—'}</td><td>${check(f)}</td><td>${pill(...status(f))}</td><td class="arrow">→</td></tr>`).join('');
 viewList(list);$('#none').hidden=!!list.length;
 }
 filter();$('#search').oninput=filter;$('#filter').onchange=filter;
 $('#clear-filters').onclick=()=>{$('#search').value='';$('#filter').selectedIndex=0;filter();$('#search').focus()};
 $('tbody').onclick=e=>{const t=e.target.closest('tr');if(t?.dataset.id&&!e.target.closest('a,button')){if(view==='a')location.href='/trace?id='+t.dataset.id;else inspectBatch(Number(t.dataset.id))}};
}
function historyPanel(f){
 return `<section class="panel"><div class="row"><h2>Chain of events</h2>${pill(f.history.length+' confirmed','good')}</div><div class="spaced">${f.history.map(h=>`<div class="event"><div class="row"><strong>${label[h.event]}</strong><small>Block ${h.blockNumber}</small></div>
 <small>${h.event==='FoodRegistered'?'Producer':h.event==='FoodInspected'?'Inspector':'Buyer'} · ${short(h.actor)} · ${h.gasUsed.toLocaleString('en-US')} gas</small>
 <details><summary>${short(h.txHash)}</summary>${code(h.txHash)}<div class="tiny">${new Date(h.timestamp*1000).toUTCString()}</div></details></div>`).join('')}</div></section>`;
}
function detail(f){
 return `<section class="panel"><div class="row"><div class="flex">${art(f.name)}<div><h2>${esc(f.name)}</h2><small>${fmt(f.id)} · ${esc(f.origin)}</small></div></div>${pill(...status(f))}</div>
 <div class="spaced">${kv('Production date',day(f.productionDate))}${kv('Order value',f.amountCents?money(f.amountCents):'No order')}${kv('Inspection',check(f))}${kv('Buyer receipt',f.status==='Received'?'Confirmed':'Not confirmed')}${kv('Approved amount',money(f.approved?f.amountCents:0))}</div>
 <div class="spaced note ${f.status==='Failed'?'bad':f.approved?'good':'meta'}"><strong>${f.status==='Failed'?'Inspection failed. Approval is blocked.':f.approved?'Payable approved. No money moved.':status(f)[0]}</strong><p>${esc(f.note||'No inspection report recorded.')}</p></div>
 <details class="spaced"><summary>Parties and order fingerprint</summary>Producer<br>${code(f.producer,'address')}<br>Buyer<br>${code(f.buyer,'address')}<br>Inspector<br>${code(f.inspector,'address')}<br>Order reference hash<br><span class="hash">${esc(f.orderHash)}</span></details></section>`;
}
async function trace(){
 const id=Number((q.get('id')||'').replace(/^ft-0*/i,''));main.innerHTML=title('Trace a batch','Read a batch history without a wallet.',`<form class="searchform" action="/trace"><input aria-label="Batch ID" name="id" placeholder="e.g. FT-001" required value="${id>0?fmt(id):''}"><button class="primary">Find batch</button></form>`);
 if(!id&&!q.get('id')){main.insertAdjacentHTML('beforeend','<div class="panel">Enter a batch number or <a class="link" href="/">browse the ledger</a>.</div>');return}
 try{if(!Number.isSafeInteger(id)||id<1)throw Error('Invalid batch number.');const f=await req('/api/foods/'+id);main.insertAdjacentHTML('beforeend',`<div class="details"><div class="stack">${detail(f)}<a class="btn primary" href="/manage?id=${id}">Open in operations →</a></div>${historyPanel(f)}</div>`);adaptDetail(f)}
 catch(e){main.insertAdjacentHTML('beforeend','<div class="panel">'+esc(e.message)+' <a class="link" href="/">Back to ledger</a></div>')}
}
let fresh=q.get('new')==='1'&&pick===null;
function selectedBatch(){
 return fresh?null:pick===null?items[0]:items.find(b=>b.id===pick);
}
function syncOperationUrl(){
 const url=new URL(location.href);
 url.searchParams.set('id',String(pick));
 url.searchParams.delete('new');
 url.searchParams.delete('role');
 history.replaceState(null,'',url);
 syncSwitcher();
}
async function wallet(forDeployment=false){
 if(!window.ethereum)throw Error('Install or enable MetaMask in this browser.');
 const provider=new ethers.BrowserProvider(window.ethereum);
 await provider.send('eth_requestAccounts',[]);
 const local=!forDeployment&&C.mode==='anvil';
 if((await provider.getNetwork()).chainId!==(local?31337n:11155111n)) throw Error(local?'Select local Anvil (31337) in MetaMask, then reconnect.':'Choose Sepolia in MetaMask, then reconnect.');
 return provider.getSigner();
}
async function connect(){
 signer=await wallet();account=await signer.getAddress();
 const food=new ethers.Contract(C.foodAddress,(await req('/static/abi/FoodTrace.json')).abi,signer);
 role=roles[Number(await food.roles(account))]||'none';manage();
}
async function submit(method,args){
 if(demo)return req('/api/demo/tx',{method,args,role});
 const settle=['createOrder','approvePayable'].includes(method);
 const abi=(await req('/static/abi/'+(settle?'Settlement':'FoodTrace')+'.json')).abi;
 const target=new ethers.Contract(settle?C.settlementAddress:C.foodAddress,abi,signer);
 const t=await target[method](...args);toast('Transaction sent. Waiting for a receipt…');
 const mined=await t.wait();if(mined.status!==1)throw Error('Transaction failed.');
 const id=method==='registerFood'?Number(mined.logs.find(x=>x.fragment?.name==='FoodRegistered').args.id):args[0];
 return {txHash:t.hash,id};
}
function chooseRole(f){return !f?'producer':f.status==='Pending'&&f.amountCents?'inspector':'buyer'}
function input(k,l,extra=''){return `<label>${l}<input name="${k}" required ${extra}></label>`}
function actions(f){
 if(!demo&&!account)return '<button id="connect" class="primary">Connect MetaMask</button>';
 if(fresh)return role==='producer'?`<form id="tx" class="stack action" data-method="registerFood">
 ${input('name','Produce','maxlength="64" placeholder="e.g. Mango"')}${input('origin','Origin','maxlength="80" placeholder="Region, country"')}
 ${input('date','Production date (UTC)','type="date" value="'+new Date().toISOString().slice(0,10)+'" max="'+new Date().toISOString().slice(0,10)+'"')}
 ${input('ref','Purchase order reference','placeholder="e.g. PO-184" maxlength="64"')}
 ${demo?'':input('buyer','Buyer address')+input('inspector','Inspector address')}
 <button class="primary">Register batch</button></form>`:demo?'Select Producer to register a new batch.':'Connect a producer account in MetaMask to register a batch.';
 if(!f)return 'Register a batch to begin.';
 const reject=f.status==='Failed'||f.approved;
 if(reject) return `<div class="note ${f.approved?'good':'bad'}">${f.approved?'Approval is final. A second approval will revert.':'Inspection failed. Receipt and approval are blocked.'}</div>`+
 (demo&&role==='buyer'?`<form id="tx" class="stack" data-method="approvePayable">${f.status==="Failed"?'<button class="danger" data-attempt="confirmReceipt">Test blocked receipt</button>':""}<button class="danger">Test blocked approval</button></form>`:'');
 if(role!==chooseRole(f))return `<p class="note meta">Next signer: assigned ${chooseRole(f)}. ${demo?'Select the role above.':'Switch accounts in MetaMask.'}</p>`;
 if(!demo&&account.toLowerCase()!==f[role].toLowerCase()){
  return '<p class="note meta" role="alert">This account is not assigned to this batch. Switch to the assigned '+role+' in MetaMask and reconnect.</p>';
 }
 if(!f.amountCents)return `<form id="tx" class="stack action" data-method="createOrder">${input('amount','Order amount (SGD)','type="number" min="0.01" step="0.01" max="9999999999.99" placeholder="0.00"')}<small>The amount is fixed once the order is recorded.</small><button class="primary">Record order</button></form>`;
 if(f.status==='Pending')return `<form id="tx" class="stack action" data-method="inspectFood"><label>Inspection result<select name="result" required><option value="" disabled selected>Choose Pass or Fail</option><option value="pass">Pass</option><option value="fail">Fail</option></select></label>${input('note','Inspection note','maxlength="120" placeholder="Summarise the check"')}<button class="primary">Submit inspection</button></form>`;
 if(f.status==='Passed')return '<form id="tx" class="stack action" data-method="confirmReceipt"><p>Confirm only after the goods have arrived.</p><button class="primary">Confirm receipt</button></form>';
 return `<form id="tx" class="stack action" data-method="approvePayable"><p>Record an obligation for ${money(f.amountCents)}. This does not move funds.</p><button class="primary">Approve payable</button></form>`;
}
function manage(){
 const f=selectedBatch();
 if(!f&&pick!==null){
  const invalid=!Number.isSafeInteger(pick);
  const message=invalid?'Use one positive integer as the batch ID.':fmt(pick)+' was not found in this ledger.';
  main.innerHTML=title(invalid?'Invalid batch ID':'Batch not found',message)+
   '<section class="panel stack" role="alert">'+
   (receipt&&!receipt.failed?'<p>Transaction confirmed. Reload to refresh the index.</p>'+code(receipt.txHash):'<p>No batch selected. Choose a batch from the ledger to continue.</p>')+
   '<a class="link" href="/">Back to ledger</a></section>';
  return;
 }
 if(!f)fresh=true;
 else if(pick===null){pick=f.id;syncOperationUrl()}
 if(demo&&!roles.slice(1).includes(role))role='buyer';
 const addr=demo?C.accounts[role]:account;
 main.innerHTML=title('Batch operations',demo?'Test a workflow using disposable accounts on this demo EVM.':C.mode==='anvil'?'Sign with a disposable Anvil account in MetaMask. Local chain 31337.':'Sign with your assigned Sepolia account in MetaMask.',fresh?'<a class="btn" href="/">← Ledger</a>':'<a class="btn" href="/manage?new=1&role=producer">+ Register batch</a>')+
 `<div class="details"><section class="panel stack">
 ${!fresh?`<label>Selected batch<select id="pick">${items.map(b=>`<option value="${b.id}" ${pick===b.id?'selected':''}>${fmt(b.id)} · ${esc(b.name)}</option>`).join('')}</select></label>`:'<h2>Register a batch</h2>'}
 ${demo?`<div class="tabs">${roles.slice(1).map(r=>`<button class="${role===r?'sel':''}" data-role="${r}">${r[0].toUpperCase()+r.slice(1)}</button>`).join('')}</div>`:''}
 ${addr?`<small class="meta">${demo?'Demo':'MetaMask'} · ${esc(role)} · ${short(addr)}</small>`:''}
 ${actions(f)}
 ${receipt?`<div class="note ${receipt.failed?'bad':'good'}"><b>${receipt.failed?'Reverted · no state change':'Confirmed · '+fmt(receipt.id)}</b><p>${esc(receipt.msg)}</p>${receipt.txHash?code(receipt.txHash):''}</div>`:''}
 </section><div class="stack">${f?detail(f)+`<a class="btn" href="/trace?id=${f.id}">View transaction history →</a>`:
 '<div class="panel stack"><h2>Before registration</h2><p>Use synthetic data only. The order reference is trimmed, converted to uppercase and hashed. A predictable reference can still be guessed.</p><p>Assign an inspector and a buyer. Only the selected parties may act on this batch. All order amounts are visible on the ledger.</p><div class="note meta">Register → Record order → Inspect → Receive → Approve</div></div>'}</div></div>`;
 adaptDetail(f);const rerender=()=>{receipt=null;manage()};
 if($('#pick'))$('#pick').onchange=e=>{pick=Number(e.target.value);syncOperationUrl();if(demo)role=chooseRole(selectedBatch());rerender()};
 document.querySelectorAll('[data-role]').forEach(b=>b.onclick=()=>{if(!busy){role=b.dataset.role;rerender()}});
 if($('#connect'))$('#connect').onclick=()=>connect().catch(warn);
 if($('#tx'))$('#tx').onsubmit=onTx;
}
async function onTx(e){
 e.preventDefault();if(busy)return;
 const form=e.currentTarget,m=e.submitter?.dataset.attempt||form.dataset.method,v=Object.fromEntries(new FormData(form));let args=[pick];
 if(m==='registerFood'){
 if(!v.ref.trim()||!v.name.trim()||!v.origin.trim())return toast('Please complete all fields.',true);
 args=[v.name.trim(),v.origin.trim(),Date.parse(v.date+'T00:00:00Z')/1000,demo?C.accounts.buyer:v.buyer.trim(),demo?C.accounts.inspector:v.inspector.trim(),ethers.id(v.ref.trim().toUpperCase())];
 }else if(m==='createOrder')args.push(Math.round(Number(v.amount)*100));
 else if(m==='inspectFood'){
  if(!['pass','fail'].includes(v.result))return toast('Choose Pass or Fail.',true);
  if(!v.note?.trim())return toast('Enter an inspection note.',true);
  args.push(v.result==='pass',v.note.trim());
 }
 if(form.nextElementSibling?.classList.contains('note'))form.nextElementSibling.remove();
 busy=true;document.querySelectorAll('#main button,#pick').forEach(b=>b.disabled=true);(e.submitter||form.querySelector('button')).textContent='Awaiting confirmation…';
 let r;
 try{
 r=await submit(m,args);pick=r.id;fresh=false;
 syncOperationUrl();
 items=(await req('/api/foods')).items;
 const f=items.find(b=>b.id===pick);if(demo)role=chooseRole(f);
 receipt={...r,msg:label[Object.keys(label)[['registerFood','createOrder','inspectFood','confirmReceipt','approvePayable'].indexOf(m)]]};
 manage();
 }catch(err){
 if(err.txHash||r){receipt={...(r||err),failed:!r,msg:r?'Transaction confirmed. Reload to refresh the index.':err.message};manage()}
 else{warn(err);(e.submitter||form.querySelector('button')).textContent='Retry';document.querySelectorAll('#main button,#pick').forEach(b=>b.disabled=false)}
 }finally{busy=false}
}
async function setup(){
 const state=JSON.parse(localStorage.getItem('foodtrace.deploy')||'{}');
 main.innerHTML=title('Sepolia setup','Deploy a separate testnet pair using MetaMask. This does not switch the server network.')+
 `<div class="details"><section class="panel stack"><h2>Deploy and link</h2><p>Use a test-only wallet with Sepolia ETH. Review every signature. Keep the same administrator for all steps.</p>
 <button id="dep" class="primary">${!state.food?'1 · Deploy FoodTrace':!state.settlement?'2 · Deploy Settlement':!state.bound?'3 · Bind Settlement':'Check binding'}</button>
 <div id="evidence" class="stack"></div><button id="reset">Clear local deployment notes</button></section>
 <section class="panel stack"><h2>Assign a role</h2><form id="grant" class="stack">${input('address','Sepolia test address')}<label>Role<select name="role"><option value="1">Producer</option><option value="2">Inspector</option><option value="3">Buyer</option><option value="0">Revoke</option></select></label><button>Confirm in MetaMask</button></form><p>Set CHAIN_MODE=sepolia, RPC_URL, DEPLOY_BLOCK and both contract addresses on your server after deployment. Use a private RPC URL on the server only.</p></section></div>`;
 $('#evidence').innerHTML=Object.entries(state).map(([k,v])=>`<div><small>${esc(k)}</small><br><code>${esc(v)}</code></div>`).join('');
 $('#reset').onclick=()=>{if(confirm('Remove these local notes? Deployed contracts remain on Sepolia.')){localStorage.removeItem('foodtrace.deploy');setup()}};
 async function operate(grant){
 if(busy)return;busy=true;const buttons=document.querySelectorAll('main button');buttons.forEach(b=>b.disabled=true);
 try{
 const w=await wallet(true),addr=await w.getAddress();
 if(state.admin&&state.admin!==addr)throw Error('Reconnect the deploying administrator.');
 const food=await req('/static/abi/FoodTrace.json');
 if(grant){
 if(!state.bound)throw Error('Complete all three deployment steps first.');
 const contract=new ethers.Contract(state.food,food.abi,w);
 await (await contract.setRole(ethers.getAddress(grant.address.trim()),Number(grant.role))).wait();
 toast('Role updated on Sepolia.');return;
 }
 if(!state.settlement){
 const first=!state.food, a=first?food:await req('/static/abi/Settlement.json');
 const c=await new ethers.ContractFactory(a.abi,a.bytecode,w).deploy(...(first?[]:[state.food]));
 const t=await c.deploymentTransaction().wait();state.admin=addr;
 if(first){state.food=await c.getAddress();state.startBlock=t.blockNumber;state.foodTx=t.hash}
 else{state.settlement=await c.getAddress();state.settlementTx=t.hash}
 }else{
 const registry=new ethers.Contract(state.food,food.abi,w);
 if((await registry.settlement())===ethers.ZeroAddress)state.bindTx=(await (await registry.bindSettlement(state.settlement)).wait()).hash;
 state.bound=(await registry.settlement())===state.settlement;
 if(!state.bound)throw Error('Unexpected settlement binding.');toast('Bound pair verified.');
 }
 localStorage.setItem('foodtrace.deploy',JSON.stringify(state));setup();
 }catch(e){warn(e)}finally{busy=false;buttons.forEach(b=>b.disabled=false)}
 }
 $('#dep').onclick=()=>operate();$('#grant').onsubmit=e=>{e.preventDefault();operate(Object.fromEntries(new FormData(e.target)))};
}
async function start(){
 const path=location.pathname;
 document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('active',a.pathname===path));
 C=await req('/api/config');demo=C.mode==='demo';
 $('#network').innerHTML='<span class="dot"></span>'+(networkName())+' ⌄';$('#network').onclick=showNetwork;
 $('#mode').textContent=demo?'Demo EVM · Synthetic records reset on restart · No funds move':C.mode==='anvil'?'Anvil · Local development chain · Test accounts only':'Sepolia · Public testnet · No funds move';
 if(path==='/trace')return trace();
 if(path==='/deploy')return setup();
 items=(await req('/api/foods')).items;
 if(path==='/manage'){
 if(demo&&!q.has('role'))role=chooseRole(selectedBatch());
 if(!demo&&window.ethereum?.on){for(const event of ['accountsChanged','chainChanged'])window.ethereum.on(event,()=>{signer=null;account=null;role='none';receipt=null;manage()})}
 return manage();
 }
 overview();
}
window.addEventListener("DOMContentLoaded",()=>start().catch(e=>{main.innerHTML='<div class="panel">Unable to read the ledger. '+esc(e.message)+' <a href="" class="link">Retry</a></div>'}));
