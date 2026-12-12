/* Samanvaya local design prototype. All records and events below are simulated.
   No network, microphone, authentication, OCR, or supplier action is performed. */
'use strict';

const $ = (selector, root = document) => root.querySelector(selector);
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const number = value => Number(value).toLocaleString('en-IN');
const profiles = {
  textiles: {name:'Textiles', icon:'✳', product:'Cotton tote bags', spec:'180 GSM · natural cotton', unit:'units', quantity:5000, budget:45, stock:6000, lowerStock:3000, fields:['Composition','Fabric weight (GSM)','Dimensions'], evidence:'Supplier material declaration', prices:[42,39,45], quantities:[6000,7000,8000]},
  food: {name:'Food & ingredients', icon:'◒', product:'Roasted coffee beans', spec:'Whole bean · medium roast', unit:'kg', quantity:500, budget:800, stock:600, lowerStock:300, fields:['Ingredients','Allergens','Shelf life'], evidence:'Batch quality report', prices:[720,690,780], quantities:[600,700,800]},
  machinery: {name:'Equipment', icon:'⚙', product:'Industrial sewing machines', spec:'Single needle · 230 V', unit:'units', quantity:5, budget:45000, stock:6, lowerStock:3, fields:['Model','Power rating','Warranty'], evidence:'Product conformity declaration', prices:[42000,39500,44000], quantities:[6,7,8]}
};
const demoDate = '2026-12-12';
const sampleDate = '2026-12-11';
function sampleCertificate(id) {
  const issuer=id==='textiles'?'Kaveri Textiles':'Kaveri Supply Co.';
  return {issuer:issuer+' · supplier declaration',id:id==='textiles'?'KAV-MAT-2026-018':'KAV-'+id.toUpperCase()+'-018',
    scope:profiles[id].product+' · product',date:sampleDate,confirmed:true};
}
function newUpload(product) {
  return {step:1,rows:null,headers:[],mapping:{},fileName:'',certificate:null,extraction:'idle',confirmed:false,scope:'product',reference:product};
}
function freshness(observed) {
  const days=(Date.parse(demoDate)-Date.parse(observed))/86400000;
  return days===0?'Observed today in the demo':`Observed ${number(days)} demo day${days===1?'':'s'} ago`;
}
const state = {
  page:'buyer', profile:'textiles', quantity:5000, requirementVersion:1, comparisonVersion:1,
  resultVersion:1, status:'ready', selected:'kaveri', hasRequest:true,
  paused:false, events:[], history:[], drafts:[], runToken:0, voice:false,
  upload:newUpload(profiles.textiles.product),
  publications:Object.fromEntries(Object.entries(profiles).map(([id,profile])=>[id,{
    stock:profile.stock, price:profile.prices[0], observed:sampleDate, revision:1, certificate:sampleCertificate(id)
  }])),
  extraFields:{textiles:new Map(),food:new Map(),machinery:new Map()},
  templateVersions:{textiles:1,food:1,machinery:1}, approval:null, manualMessage:'', connection:'connected'
};
const fixtureTime = '12 Dec 2026, 09:30 IST';
const query = new URLSearchParams(location.search);
const motionPreference = matchMedia('(prefers-reduced-motion: reduce)');
const freezeTime = query.has('t') && Number.isFinite(Number(query.get('t'))) ? Math.max(0, Number(query.get('t'))) : null;
const roles = {
  manager:{name:'Manager', subtitle:'Keeps it all together', tool:'dispatch_task', brief:'Confirm the buyer’s request, assign specialist tasks, and return a source-linked comparison.'},
  supplier:{name:'Supplier', subtitle:'Finds the right fit', tool:'find_supplier_offers', brief:'Find workspace-permitted offers for the current quantity, specification, budget, and delivery window.'},
  evidence:{name:'Evidence', subtitle:'Checks the details', tool:'check_offer_evidence', brief:'Check reported stock, base price, delivery window, and document scope against the request.'},
  alternatives:{name:'Alternatives', subtitle:'Finds another way', tool:'find_alternatives', brief:'Find an eligible alternative when a supplier cannot meet the complete request. No substitution is accepted automatically.'},
  documents:{name:'Documents', subtitle:'Makes sense of files', tool:'extract_document', brief:'Extract draft fields only when explicitly requested. Ask the supplier to review before publication.'}
};
const p = () => profiles[state.profile];
const primary = () => state.publications[state.profile];
const extras = () => state.extraFields[state.profile];
const missingFields = () => [...extras().keys()].filter(field=>extras().get(field));
function publish(changes) {
  state.publications[state.profile]={...primary(),...changes,revision:primary().revision+1};
}
const badge = (text, kind='') => `<span class="badge ${kind}">${escapeHTML(text)}</span>`;
const button = (text, action, cls='secondary', extra='') => `<button class="${cls}" data-action="${action}" ${extra}>${text}</button>`;

function supplierRecords() {
  return [
    {id:'kaveri',name:'Kaveri Textiles',initial:'K',location:'Tiruppur, Tamil Nadu',price:primary().price,stock:primary().stock,observed:primary().observed,days:'10–12',evidence:primary().certificate.confirmed,revision:primary().revision},
    {id:'loom',name:'Loom & Field',initial:'L',location:'Coimbatore, Tamil Nadu',price:p().prices[1],stock:p().quantities[1],days:'11–13',evidence:false,revision:1},
    {id:'nila',name:'Nila Supply Co.',initial:'N',location:'Bengaluru, Karnataka',price:p().prices[2],stock:p().quantities[2],days:'12–14',evidence:true,revision:1}
  ].map(record => ({observed:sampleDate,...record,name:state.profile==='textiles'?record.name:({kaveri:'Kaveri Supply Co.',loom:'Field Supply Co.',nila:'Nila Supply Co.'})[record.id]}));
}
function eligible(record) { return !missingFields().length && record.stock >= state.quantity && record.evidence && record.price <= p().budget; }
function selectedRecord() { return supplierRecords().find(item => item.id===state.selected); }
function readyEvents() {
  return [
    {role:'manager',text:`Manager → Supplier · find ${number(state.quantity)} ${p().unit}`,tool:'dispatch_task(supplier, requirement v'+state.requirementVersion+')',status:'Assigned'},
    {role:'supplier',text:'Supplier → Manager · 3 permitted offers returned',tool:'find_supplier_offers(workspace: atelier-demo)',status:'Complete'},
    {role:'evidence',text:'Evidence → Manager · quantity and source checks complete',tool:'check_offer_evidence(comparison v'+state.comparisonVersion+')',status:'Complete'}
  ];
}
state.events = readyEvents();
function recordHistory(title, detail, type='Activity') { state.history.unshift({title,detail,type,time:new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit'})}); }
function toast(message) { const node=$('#toast'); node.textContent=message; node.classList.add('visible'); clearTimeout(toast.timer); toast.timer=setTimeout(()=>node.classList.remove('visible'),4500); }
function syncMotion() {
  const reduced = query.get('reduce')==='1' || motionPreference.matches;
  document.documentElement.classList.toggle('reduced-motion',reduced);
  document.documentElement.classList.toggle('motion-paused',state.paused);
  document.documentElement.classList.toggle('time-frozen',freezeTime!==null);
  document.documentElement.style.setProperty('--seek-delay',`${-(freezeTime || 0)}s`);
  const control=$('#motion-toggle');
  control.textContent=freezeTime!==null?'◷ Frame frozen':reduced?'◌ Reduced motion':state.paused?'▷ Resume motion':'Ⅱ Pause motion';
  control.setAttribute('aria-pressed',String(state.paused||reduced||freezeTime!==null));
  control.disabled=reduced||freezeTime!==null;
}
motionPreference.addEventListener('change',syncMotion);
$('#motion-toggle').addEventListener('click',()=>{state.paused=!state.paused;syncMotion();});

function heading(kicker,title,description,side='') {
  return `<header class="page-heading"><div><div class="eyebrow">${kicker}</div><h1>${title}</h1><p>${description}</p></div>${side}</header>`;
}
function render() {
  const main=$('#main');
  main.innerHTML=({buyer:buyerView,supplier:supplierView,templates:templatesView,history:historyView})[state.page]();
  document.querySelectorAll('[data-nav]').forEach(link=>{link.classList.toggle('active',link.dataset.nav===state.page); if(link.dataset.nav===state.page)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');});
  syncMotion();
}
function navigate() { state.page=['buyer','supplier','templates','history'].includes(location.hash.slice(1))?location.hash.slice(1):'buyer';render(); }
window.addEventListener('hashchange',navigate);
$('.skip').addEventListener('click',event=>{
  event.preventDefault();
  $('#main').focus();
  $('#main').scrollIntoView({block:'start'});
});

function requestSummary() { return `${number(state.quantity)} ${p().product.toLowerCase()}${state.profile==='food'?' ('+p().unit+')':''}, delivered to Bengaluru within 14 days. Up to ₹${number(p().budget)} per ${p().unit==='kg'?'kg':'unit'}, before freight and tax.`; }
function bannerView() {
  if(state.status==='stale')return `<div class="banner" role="status"><span><b>Comparison outdated.</b> Kaveri now reports ${number(primary().stock)} ${p().unit}. Previous results and approvals are outdated.</span>${button('Recheck offers','run','')}</div>`;
  if(state.status==='reconnect')return `<div class="banner" role="status"><span><b>Connection paused — simulated.</b> Your requirement is preserved. Results need a fresh check after reconnecting.</span>${button('Reconnect','reconnect','')}</div>`;
  if(state.status==='error')return `<div class="banner error" role="alert"><span><b>Supplier lookup failed — simulated.</b> This is a tool error, not a no-match result.</span>${button('Retry lookup','run','')}</div>`;
  return '';
}
function buyerView() {
  return `${heading('BUYER STUDIO / ATELIER COLLECTIVE','A little coordination.<br class="mobile-break"> A lot of possibility.','Tell us what you need. Your team will bring the pieces together.',`<span class="session-pill"><span class="status-dot"></span>Private workspace</span>`)}
  ${bannerView()}<div class="buyer-grid"><section class="conversation panel" aria-labelledby="conversation-title">
    <div class="panel-top"><h2 id="conversation-title">Your conversation</h2>${button('+ New','new-request','text-button')}</div>
    <div class="conversation-body"><div class="speaker"><span class="mini-avatar">s</span> SAMANVAYA <span class="badge mint">Manager</span></div><p class="chat-text">Big plans start with a small ask.<br>What can we help you source today?</p>
    ${state.hasRequest?`<div class="user-bubble"><div class="speaker">YOU</div>${escapeHTML(state.manualMessage || requestSummary())}</div>
    <div class="requirement"><div class="eyebrow">THE BRIEF <span style="float:right">v${state.requirementVersion}</span></div><h3>${escapeHTML(p().product)}</h3><p class="hint">${escapeHTML(p().spec)}</p>
    <div class="spec-grid"><div><span>Quantity</span><strong>${number(state.quantity)} ${p().unit}</strong></div><div><span>Base price ceiling</span><strong>₹${number(p().budget)} / ${p().unit==='kg'?'kg':'unit'}</strong></div><div><span>Deliver to</span><strong>Bengaluru</strong></div><div><span>Delivery window</span><strong>Within 14 days</strong></div></div>
    <form id="quantity-form"><label for="buyer-quantity">Correct the quantity</label><div class="inline-edit"><input id="buyer-quantity" name="quantity" type="number" min="1" max="1000000" step="1" value="${state.quantity}" required><button type="submit" class="secondary">Update</button></div></form><p class="hint">Freight & tax unconfirmed. Required evidence includes a ${p().evidence.toLowerCase()}. Changes trigger a fresh check.</p></div>
    <div class="conversation-response"><div class="speaker"><span class="mini-avatar">s</span> SAMANVAYA</div><p id="manager-message">${managerMessage()}</p></div>`:`<div class="empty-state" style="margin-top:22px"><h3>What’s on your list?</h3><p>Start with a sample brief, or enter a quantity below. This demo uses a configured domain profile.</p>${button('Try the tote bag brief','sample-request','primary')}</div>`}</div>
    <form id="conversation-form" class="composer"><label for="message" class="sr-only">Your sourcing request</label><textarea id="message" name="message" rows="2" placeholder="Try “I need 5,000 units…”" maxlength="1000"></textarea><div class="composer-row"><button type="button" class="voice-button ${state.voice?'voice-active':''}" data-action="voice"><span class="wave" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>${state.voice?'Stop voice demo':'Voice demo · try it'}</button><button class="send-button" type="submit" aria-label="Submit demo request">↑</button></div><p class="hint" style="margin-top:8px">Demo parses quantity only. Other fields use the selected profile.</p></form>
  </section><div class="studio-column">${stageView()}${activityView()}${resultsView()}</div></div>${demoControls()}`;
}
function managerMessage() {
  if(state.status==='running')return 'I’m checking your suppliers’ reported availability and supporting details. You can follow each assignment here.';
  if(state.status==='stale')return 'The request or supplier information changed. Recheck the current offers before reviewing a draft.';
  if(state.status==='no-match'&&missingFields().length)return escapeHTML(noMatchReason());
  if(state.status==='no-match')return 'No permitted offer meets all the current constraints. You can revise the quantity or ask suppliers for missing evidence.';
  if(state.status==='error')return 'The supplier lookup did not complete. Your brief is saved in this tab; retry when you’re ready.';
  if(state.status==='reconnect')return 'The demo connection is paused. Nothing has been sent, reserved, or purchased.';
  if(!state.hasRequest)return 'I’m ready when you are.';
  const selected=selectedRecord();
  return `${escapeHTML(selected.name)} can cover your quantity and base-price limit.${primary().stock<state.quantity?' Kaveri is now a partial match.':''} Freight and tax still need confirmation. You decide the next step.`;
}
function roleStatus(role) {
  if(role==='documents')return state.upload.extraction==='working'?'working':state.upload.extraction==='failed'?'failed':state.upload.extraction==='review'||state.upload.extraction==='published'?'done':'idle';
  if(!state.hasRequest)return 'idle';
  if(state.status==='error')return role==='supplier'?'failed':role==='manager'?'waiting':'idle';
  if(['stale','reconnect','no-match'].includes(state.status))return role==='manager'?'waiting':'idle';
  if(state.status==='running') {
    const last=state.events.filter(event=>event.role===role).at(-1);
    return role==='manager'?'working':!last?'idle':last.status==='Running'?'working':'done';
  }
  if(role==='alternatives')return primary().stock<state.quantity?'done':'idle';
  return 'done';
}
function stageView() {
  const stateLabels={working:'Working',idle:'On standby',done:'Report ready',waiting:'Needs attention',failed:'Failed · retry'};
  return `<section class="stage" aria-labelledby="stage-title"><div class="stage-heading"><div><h2 id="stage-title">Your team, in sync.</h2><p>One manager. A few very helpful specialists.</p></div>${badge(state.status==='running'?'Demo run active':'Simulated agent team','mint')}</div><div class="stage-note">A shared goal.<br>A little teamwork.<small>Select a teammate to see its task and report.</small></div><div class="connector" aria-hidden="true"></div>
  ${Object.entries(roles).map(([id,role])=>{const status=roleStatus(id);return `<button class="agent ${id} ${status}" data-action="agent" data-role="${id}" aria-label="${role.name} agent: ${stateLabels[status]}. Open task and report"><img src="../assets/${id}.png" alt="" width="170" height="164"><strong>${role.name}</strong><small>${role.subtitle}</small><span class="agent-state">${stateLabels[status]}</span></button>`;}).join('')}
  <p class="stage-footnote">ILLUSTRATED DEMO EVENTS · PUBLIC TASK SUMMARIES ONLY</p></section>`;
}
function activityView(all=false) {
  return `<section class="activity" aria-label="Public agent activity"><div class="activity-title"><h3><span class="status-dot"></span>The coordination trail</h3>${button('View all activity ↗','activity','')}</div><ol class="activity-list">${(all?state.events:state.events.slice(-3)).map((event,index)=>`<li><time>00:${String(index*2+1).padStart(2,'0')}</time><div><b>${escapeHTML(event.text)}</b><code>${escapeHTML(event.tool)}</code></div><span class="event-status">${escapeHTML(event.status)}</span></li>`).join('')}</ol></section>`;
}
function noMatchReason() {
  const fields=missingFields();
  if(fields.length)return `Suppliers must confirm the required ${fields.length===1?'field':'fields'} “${fields.join('”, “')}” for ${p().name}.`;
  if(state.forcedNoMatch)return `This demo scenario has no offer with the required evidence (${p().evidence}).`;
  const largest=Math.max(...supplierRecords().filter(r=>r.evidence&&r.price<=p().budget).map(r=>r.stock));
  return `The largest offer with evidence within budget is ${number(largest)} ${p().unit}. You requested ${number(state.quantity)}.`;
}
function resultsView() {
  if(!state.hasRequest)return '';
  if(state.status==='running')return `<section class="results empty-state" role="status"><h3>Bringing the pieces together…</h3><p>Checking only supplier information available to Atelier Collective.</p></section>`;
  if(state.status==='no-match')return `<section class="results empty-state"><h3>No match, with a clear reason.</h3><p>${escapeHTML(noMatchReason())} No requirement has been relaxed.</p>${button('Restore sample request','sample-request','primary')}</section>`;
  if(['error','reconnect'].includes(state.status))return `<section class="results empty-state"><h3>${state.status==='error'?'Lookup needs another try.':'Let’s get connected again.'}</h3><p>The previous shortlist is unavailable for approval until a fresh check completes.</p></section>`;
  return `<section class="results" aria-labelledby="results-title"><div class="section-heading"><div><h2 id="results-title">${primary().stock<state.quantity?'A change of plans. Still options.':'Good possibilities, with the details.'}</h2><p>Supplier-reported · received ${fixtureTime} · workspace scoped</p></div>${badge(state.status==='stale'?'Outdated':'3 offers checked',state.status==='stale'?'amber':'')}</div>
  <div class="supplier-cards" ${state.status==='stale'?'style="opacity:.68"':''}>${supplierRecords().map(record=>{
    const fits=eligible(record);const selected=record.id===state.selected;
    return `<article class="supplier-card ${selected&&fits?'preferred':''}"><div class="card-top"><span class="supplier-initial">${record.initial}</span>${badge(!record.evidence?'Evidence missing':record.stock<state.quantity?'Partial quantity':selected?'Suggested option':'Quantity fits',!fits?'amber':'mint')}</div><h3>${record.name}</h3><p class="location">${record.location}</p><div class="price">₹${number(record.price)}<small> / ${p().unit==='kg'?'kg':'unit'}</small></div><div class="card-facts"><span>${number(record.stock)} ${p().unit} available</span><span>${record.days} days · supplier estimate</span><span class="warning">Freight & tax unconfirmed</span></div><div class="card-action">${button('View evidence ↗','evidence','',`data-id="${record.id}"`)}${fits&&state.status!=='stale'?button(selected?'✓ Selected':'Select','select-supplier','',`data-id="${record.id}"`):'<span class="hint">Needs review</span>'}</div></article>`;
  }).join('')}</div><div class="approve-row"><p>Source revisions are linked to this request.<br>An RFQ draft does not contact a supplier.</p>${button('Review RFQ draft <span aria-hidden="true">↗</span>','review-approval','primary',state.status==='stale'?'disabled':'')}</div></section>`;
}
function demoControls() {
  return `<div class="demo-controls" aria-label="Demo scenario controls"><span>EXPLORE THE DEMO</span>${button('↻ Replay coordination','run','')}${button(`Stock ${number(primary().stock)} → ${number(p().lowerStock)}`,'stock-change','')}${button('No match','no-match','')}${button('Reconnect','disconnect','')}${button('Tool error','tool-error','')}${button('Reset demo','reset','')}</div>`;
}

function supplierView() {
  const upload=state.upload;
  return `${heading('SUPPLIER DESK / KAVERI','Good information starts here.','Publish the details your buyers can actually work with.',badge('Member of Atelier Collective','mint'))}<div class="page-content"><div class="banner"><span><b>Supplier workspace: Kaveri only.</b> Published information is visible to Atelier Collective. This is a local membership simulation.</span></div><div class="two-column">
  <section class="panel padded"><div class="section-kicker">01 / YOUR CATALOGUE</div><h2 class="editorial-title">From spreadsheet to shared understanding.</h2><p class="body-copy">Map your columns, check the preview, then publish a supplier-owned revision.</p><div class="steps">${['Upload','Map & review','Published'].map((label,index)=>`<span class="step ${upload.step===index+1?'current':''}">${index+1} ${label}</span>`).join('')}</div>
  <label>Domain profile<select id="supplier-profile">${Object.entries(profiles).map(([id,profile])=>`<option value="${id}" ${state.profile===id?'selected':''}>${profile.name} · v${state.templateVersions[id]}</option>`).join('')}</select></label>
  <div class="upload-zone"><h3>Drop the busywork.</h3><p class="hint">Choose a catalogue CSV (up to 1 MB). Parsed locally; nothing is uploaded. One product row is published in this demo.</p><label for="csv-upload" class="sr-only">Choose catalogue CSV</label><input id="csv-upload" type="file" accept=".csv,text/csv">${button('Use sample CSV','sample-csv','secondary')}</div>
  ${upload.rows?mappingView():`<p class="hint">Expected fields: product, quantity, unit, price, observed date. Choose a file or use the sample to preview the mapping.</p>`}
  <hr><div class="section-kicker">PUBLISHED AVAILABILITY</div><h3 style="font-size:15px">${p().product}</h3><p class="body-copy">${number(primary().stock)} ${p().unit} · source revision ${primary().revision}<br>Observed ${primary().observed} · reported by the supplier<br>Received ${fixtureTime} · no stock reserved</p><div style="margin-top:14px">${button(`Publish stock of ${number(p().lowerStock)} ${p().unit}`,'stock-change','secondary')}</div></section>
  <section class="panel padded"><div class="section-kicker">02 / ATTACH EVIDENCE</div><div class="document-hero"><img src="../assets/documents.png" alt="Friendly document agent"><div><h3>A second pair of eyes.</h3><p class="hint">Document agent · called only on request</p></div></div><p class="body-copy">Attach a certificate or declaration. Extraction produces a draft, never independent verification.</p>
  <div class="field-grid"><label>Applies to<select id="document-scope">${[['product','This product'],['company','Supplier company'],['batch','A specific batch']].map(([value,label])=>`<option value="${value}" ${upload.scope===value?'selected':''}>${label}</option>`).join('')}</select></label><label>Reference<input id="document-reference" value="${escapeHTML(upload.reference)}" maxlength="100"></label></div>
  <label for="certificate-upload">PDF, JPG or PNG · up to 5 MB</label><input type="file" id="certificate-upload" accept=".pdf,.jpg,.jpeg,.png" style="width:100%;font-size:11px;margin-top:8px">
  <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:13px">${button('Use sample certificate','sample-certificate','secondary')}${button('Extract demo fields','extract','primary',!upload.certificate||upload.extraction==='working'?'disabled':'')}</div>
  <p class="hint" style="margin-top:10px">${upload.certificate?`Selected: ${escapeHTML(upload.certificate.name)}. `:''}Files remain local. Uploaded files use manual review; sample files have illustrative extraction fields.</p>${extractionView()}
  </section></div></div>`;
}
function mappingView() {
  const fields=[['product','Product'],['quantity','Quantity'],['unit','Unit'],['price','Base price (INR)'],['observed','Observed date']];
  return `<div class="extract-card"><h3>${escapeHTML(state.upload.fileName)}</h3><p class="hint">${state.upload.rows.length} row(s) parsed · ${p().name} v${state.templateVersions[state.profile]} · review the first row.</p><div class="field-grid">${fields.map(([id,name])=>`<label>${name}<select data-map="${id}"><option value="">Choose column</option>${state.upload.headers.map(header=>`<option value="${escapeHTML(header)}" ${state.upload.mapping[id]===header?'selected':''}>${escapeHTML(header)}</option>`).join('')}</select></label>`).join('')}</div><div id="csv-preview">${csvPreview()}</div><label class="check-label"><input type="checkbox" id="catalogue-confirm" ${state.upload.confirmed?'checked':''}>I reviewed this row and confirm that it is my supplier’s information for this workspace.</label>${button('Publish reviewed row','publish-csv','primary')}</div>`;
}
function mappedRow() { const row=state.upload.rows?.[0]||{};return Object.fromEntries(Object.entries(state.upload.mapping).map(([key,header])=>[key,row[header]||''])); }
function rowError(row) {
  if(!row.product||!row.quantity||!row.unit||!row.price||!row.observed)return 'Map all five required fields before publishing.';
  if(row.product.trim().toLowerCase()!==p().product.toLowerCase())return `This demo publishes the profile’s product only: ${p().product}. Edit your CSV or switch profile.`;
  if(!Number.isInteger(Number(row.quantity))||Number(row.quantity)<0||Number(row.quantity)>1000000)return 'Quantity must be a whole number from 0 to 1,000,000.';
  if(row.unit.trim()!==p().unit)return `Use the profile unit “${p().unit}”; the demo does not convert units.`;
  if(!Number.isFinite(Number(row.price))||Number(row.price)<=0||Number(row.price)>10000000)return 'Base price must be a positive number in INR.';
  if(!/^\d{4}-\d{2}-\d{2}$/.test(row.observed)||!Number.isFinite(Date.parse(row.observed))||new Date(row.observed).toISOString().slice(0,10)!==row.observed||row.observed>demoDate)return 'Use a valid observation date (YYYY-MM-DD), no later than the demo date, 2026-12-12.';
  return '';
}
function csvPreview() { const row=mappedRow();return `<div class="table-wrap"><table><caption class="sr-only">First mapped catalogue row</caption><thead><tr><th>Product</th><th>Available</th><th>Base price</th><th>Observed</th></tr></thead><tbody><tr><td>${escapeHTML(row.product||'—')}</td><td>${escapeHTML(row.quantity||'—')} ${escapeHTML(row.unit)}</td><td>₹${escapeHTML(row.price||'—')}</td><td>${escapeHTML(row.observed||'—')}</td></tr></tbody></table></div><p class="hint" style="margin-top:10px">${escapeHTML(rowError(row)||'Required fields are present. Review accuracy before publication.')}</p>`; }
function extractionView() {
  if(state.upload.extraction==='idle')return '';
  if(state.upload.extraction==='working')return `<div class="extract-card" role="status"><h3>Document agent started</h3><p class="hint">extract_document · demo job DOC-018 · preparing a review draft.</p></div>`;
  if(state.upload.extraction==='failed')return `<div class="banner error" style="margin-top:20px"><span>Demo extraction failed. The published evidence is unchanged.</span>${button('Retry','extract','')}</div>`;
  if(state.upload.extraction==='published')return `<div class="extract-card"><h3>✓ Supplier-confirmed evidence published</h3><p class="hint">Linked to source revision ${primary().revision}. Authenticity has not been independently verified.</p>${button('Review again','review-document','text-button')}</div>`;
  const draft=state.upload.draft;
  return `<form id="evidence-form" class="extract-card"><h3>Review the extraction draft</h3><p class="hint">${state.upload.certificate.sample?'Illustrative sample extraction · source page 1 · supplier confirmation required.':'No OCR is performed on your file. Enter the details manually and review the original on your device.'}</p><div class="field-grid"><label class="full-width">Issuer<input name="issuer" required value="${escapeHTML(draft.issuer)}" maxlength="120"></label><label>Certificate / reference ID<input name="id" required value="${escapeHTML(draft.id)}" maxlength="80"></label><label>Observed / issue date<input name="date" type="date" required max="2026-12-12" value="${escapeHTML(draft.date)}"></label><label class="full-width">Coverage<input name="scope" required value="${escapeHTML(draft.scope)}" maxlength="180"></label></div><p class="hint">Uncertainty: expiry is not established; issuer authenticity is unverified. Publication records your confirmation only.</p><label class="check-label"><input name="reviewed" type="checkbox" required>I checked the source file and confirm the accuracy and coverage of these fields.</label><div style="display:flex;gap:8px;flex-wrap:wrap"><button class="primary" type="submit">Publish confirmed evidence</button>${button('Simulate extraction error','extraction-error','secondary')}</div></form>`;
}
function templatesView() {
  return `${heading('DOMAIN PROFILES / ADMINISTRATOR','Different businesses. Shared understanding.','Start with a profile, then agree on the details that matter.')}<div class="page-content"><div class="profile-grid">${Object.entries(profiles).map(([id,profile])=>`<button class="profile-card ${state.profile===id?'selected':''}" data-action="profile" data-profile="${id}" aria-pressed="${state.profile===id}"><span class="profile-icon" aria-hidden="true">${profile.icon}</span><h3>${profile.name}</h3><p>${escapeHTML([...profile.fields,...state.extraFields[id].keys()].join(' · '))}<br>${state.profile===id?'✓ Active profile':'Preview this profile'} · v${state.templateVersions[id]}</p></button>`).join('')}</div><div class="two-column"><section class="panel padded"><div class="section-kicker">${p().name.toUpperCase()} / VERSION ${state.templateVersions[state.profile]}</div><h2 class="editorial-title">A clear brief, in your language.</h2><p class="body-copy">Shared fields keep sourcing consistent. Domain fields make the details meaningful.</p><div class="table-wrap"><table><thead><tr><th>Field</th><th>Requirement</th><th>Unit / format</th></tr></thead><tbody><tr><td>Product, supplier & source</td><td>Required</td><td>Text + source revision</td></tr><tr><td>Available quantity</td><td>Required</td><td>${p().unit}</td></tr><tr><td>Base price</td><td>Required</td><td>INR / ${p().unit==='kg'?'kg':'unit'}</td></tr>${[...p().fields.map(field=>[field,true]),...extras()].map(([field,required])=>`<tr><td>${escapeHTML(field)}</td><td>${required?'Required':'Optional'}</td><td>Supplier-declared</td></tr>`).join('')}<tr><td>Evidence</td><td>Required</td><td>${p().evidence}</td></tr></tbody></table></div></section><section class="panel padded"><div class="section-kicker">WORKSPACE PREFERENCES</div><h2 class="editorial-title">Your rules. Explicitly agreed.</h2><form id="template-form"><label>Display language<select id="language"><option>English</option><option>English + हिन्दी (preview)</option></select></label><label style="margin-top:17px">Additional request field<input id="additional-field" placeholder="e.g. Packaging preference" maxlength="60"></label><label class="check-label"><input id="required-field" type="checkbox">Make the additional field required in the next profile version.</label><p class="hint">A new version invalidates the current comparison. Existing supplier facts are preserved; any additional required field needs reconfirmation.</p><button class="primary" style="margin-top:19px" type="submit">Save profile version</button></form><hr><h3 style="font-size:13px">Workspace access</h3><p class="body-copy" style="margin-top:8px">Atelier Collective only. Supplier members see their own catalogue. No global supplier directory is queried.</p><p class="hint" style="margin-top:15px">Roles, language, and access are illustrative settings in this local prototype. Language preview does not translate content.</p></section></div></div>`;
}
function historyView() {
  return `${heading('ACTIVITY & DRAFTS / THIS SESSION','Every handoff has a story.','A public record of what changed, what was checked, and what you approved.',badge('In-memory demo · resets on reload'))}<div class="page-content two-column"><section class="panel padded"><div class="section-kicker">YOUR RFQ DRAFTS</div><h2 class="editorial-title">Ready for a human next step.</h2>${state.drafts.length?state.drafts.map((draft,index)=>`<article class="history-item">${badge(draft.stale?'Outdated · reapproval required':'Draft created',draft.stale?'amber':'mint')}<h3>${escapeHTML(draft.supplier)} · RFQ-${String(index+1).padStart(3,'0')}</h3><p>${number(draft.quantity)} ${draft.unit} · requirement v${draft.requirementVersion} · supplier source revision ${draft.supplierRevision} · comparison v${draft.comparisonVersion}<br>${escapeHTML(draft.profileName)} · ${escapeHTML(draft.product)}<br>Never sent. No stock reserved. No purchase commitment.</p><div style="margin-top:12px">${button('Open draft','open-draft','secondary',`data-index="${index}"`)}</div></article>`).join(''):`<div class="empty-state" style="margin-top:20px"><h3>Nothing sent. Nothing rushed.</h3><p>Review a supplier in the buyer studio and explicitly approve a local RFQ draft.</p><a class="primary" href="#buyer" style="display:inline-block">Go to buyer studio ↗</a></div>`}</section><section class="panel padded"><div class="section-kicker">PUBLIC OPERATIONAL SUMMARIES</div><h2 class="editorial-title">The coordination trail.</h2>${state.history.length?state.history.map(event=>`<article class="history-item"><span class="hint">${event.time} · ${event.type}</span><h3>${escapeHTML(event.title)}</h3><p>${escapeHTML(event.detail)}</p></article>`).join(''):`<p class="body-copy">Your demo actions will appear here. Start a run, publish supplier information, or review an RFQ draft.</p>`}</section></div>`;
}

function invalidate(reason) {
  state.runToken++;
  state.comparisonVersion++;state.status='stale';state.resultVersion=0;state.forcedNoMatch=false;
  state.drafts.forEach(draft=>{draft.stale=true;});
  recordHistory('Earlier results invalidated',reason,'Source change');
  if($('#approval-dialog').open) {
    const warning=$('#approval-warning');
    warning.hidden=false;warning.textContent='The supplier or request changed while this review was open. This proposal is outdated. Confirmation will be blocked; recheck offers first.';
  }
}
function changeStock() {
  publish({stock:p().lowerStock});
  invalidate(`Kaveri published ${number(primary().stock)} ${p().unit}, source revision ${primary().revision}. Prior approvals cannot authorize the changed proposal.`);
  render();toast('Stock revision published locally. Earlier results and approvals are outdated.');
}
function runFrame(frame) {
  state.status='running';state.hasRequest=true;state.events=[];
  state.events.push({role:'manager',text:`Manager → Supplier · find ${number(state.quantity)} ${p().unit}`,tool:`dispatch_task(supplier, requirement v${state.requirementVersion})`,status:'Assigned'});
  if(frame>=1)state.events.push({role:'supplier',text:'Supplier agent started · checking permitted offers',tool:'find_supplier_offers(workspace: atelier-demo)',status:'Running'});
  if(frame>=2) {
    state.events.push({role:'supplier',text:'Supplier → Manager · 3 offers returned',tool:'find_supplier_offers → 3 records',status:'Complete'});
    state.events.push({role:'evidence',text:'Manager → Evidence · check quantity, terms and coverage',tool:`check_offer_evidence(comparison v${state.comparisonVersion})`,status:'Running'});
  }
  if(frame>=3 && primary().stock<state.quantity)state.events.push({role:'alternatives',text:'Manager → Alternatives · find a full-quantity option',tool:'find_alternatives(requirements unchanged)',status:'Running'});
}
function finishRun() {
  const fits=supplierRecords().filter(eligible);
  state.status=fits.length?'ready':'no-match';
  if(fits.length)state.selected=fits[0].id;
  state.resultVersion=state.comparisonVersion;
  state.events=state.events.filter(event=>event.status!=='Running');
  state.events.push({role:'evidence',text:`Evidence → Manager · ${state.status==='ready'?fits.length+' options meet reported constraints':'no fully supported option'}`,tool:`check_offer_evidence → requirement v${state.requirementVersion}, comparison v${state.comparisonVersion}`,status:'Complete'});
  if(primary().stock<state.quantity)state.events.push({role:'alternatives',text:`Alternatives → Manager · ${fits.length?'Nila can cover the full quantity':'no full-quantity alternative'}`,tool:'find_alternatives → buyer review required',status:'Complete'});
  recordHistory('Supplier comparison refreshed',`${number(state.quantity)} ${p().unit}; comparison v${state.comparisonVersion}. ${state.status==='ready'?'Base-price and quantity checks complete; freight and tax remain unknown.':'No eligible offer; requirements were not relaxed.'}`);
}
function run() {
  const token=++state.runToken;state.forcedNoMatch=false;state.connection='connected';
  if(freezeTime!==null) {runFrame(Math.min(3,Math.floor(freezeTime)));if(freezeTime>=4)finishRun();render();return;}
  runFrame(0);render();
  [1,2,3,4].forEach(frame=>setTimeout(()=>{if(token!==state.runToken)return;if(frame===4)finishRun();else runFrame(frame);render();},frame*650));
}
function changeProfile(profile) {
  if(!profiles[profile]||profile===state.profile)return;
  invalidate('Domain profile changed. Previous request and evidence versions cannot authorize a new draft.');
  state.profile=profile;state.quantity=p().quantity;state.requirementVersion++;
  state.upload=newUpload(p().product);
  state.manualMessage='';state.hasRequest=true;state.selected='kaveri';state.events=[];
  render();toast(`${p().name} profile selected. Recheck offers in the buyer studio.`);
}

function dialogHeader(kicker,title) { return `<div class="dialog-header"><div><div class="eyebrow">${kicker}</div><h2 id="dialog-title">${title}</h2></div><button class="close-dialog" data-action="close-dialog" aria-label="Close detail">×</button></div>`; }
function openDetail(html) { const dialog=$('#detail-dialog');dialog.innerHTML=html;if(!dialog.open)dialog.showModal(); }
function agentDetail(role) {
  const info=roles[role];
  const events=state.events.filter(event=>event.role===role);
  let report=events.length?events.at(-1).text:'No task has been requested for this agent in the current run.';
  if(role==='documents')report=state.upload.extraction==='idle'?'No extraction requested. Supplier lookup never starts document extraction automatically.':`Document job status: ${state.upload.extraction}. Draft fields require supplier review. No independent authenticity check was performed.`;
  openDetail(`${dialogHeader('AGENT TASK & REPORT',info.name+' agent')}<div class="document-hero"><img src="../assets/${role}.png" alt=""><div><h3>${info.subtitle}</h3><p class="hint">${roleStatus(role)==='idle'?'On standby':'Demo state: '+roleStatus(role)}</p></div></div><h3 style="font-size:13px">Assigned task</h3><p class="body-copy" style="margin-top:8px">${info.brief}</p><div class="evidence-row"><span>Tool</span><code>${info.tool}</code></div><div class="evidence-row"><span>Scope</span><span>Atelier Collective · permitted supplier records only</span></div><div class="evidence-row"><span>Requirement</span><span>v${state.requirementVersion} · ${number(state.quantity)} ${p().unit}</span></div><div class="report"><b>Public report</b><br>${escapeHTML(report)}</div><p class="hint">This panel contains concise operational summaries. All activity is simulated; no private model reasoning is displayed.</p>${role==='documents'?`<div style="margin-top:18px">${button('Open supplier evidence desk','go-supplier','primary')}</div>`:''}`);
}
function evidenceDetail(id) {
  const supplier=supplierRecords().find(item=>item.id===id);
  const certificate=id==='kaveri'?primary().certificate:{issuer:'Nila Supply Co. · supplier declaration',id:'NILA-MAT-026',date:'2026-12-11',scope:p().product+' · product'};
  openDetail(`${dialogHeader('SUPPLIER EVIDENCE',supplier.name)}${badge(supplier.evidence?'Supplier-confirmed':'Evidence missing',supplier.evidence?'mint':'amber')}<p class="body-copy" style="margin-top:15px">The source behind this option. Availability is supplier-reported and does not represent a reservation.</p><dl><div class="evidence-row"><dt>Workspace owner</dt><dd>Atelier Collective / ${supplier.name}</dd></div><div class="evidence-row"><dt>Source</dt><dd>Catalogue CSV · revision ${supplier.revision}</dd></div><div class="evidence-row"><dt>Observed</dt><dd>${escapeHTML(supplier.observed)} · supplier declaration</dd></div><div class="evidence-row"><dt>Received</dt><dd>${fixtureTime} (demo time)</dd></div><div class="evidence-row"><dt>Availability</dt><dd>${number(supplier.stock)} ${p().unit} · ${supplier.stock>=state.quantity?'quantity fits':'partial quantity'}</dd></div><div class="evidence-row"><dt>Base-price subtotal</dt><dd>₹${number(supplier.price*state.quantity)} for ${number(state.quantity)} ${p().unit}<br>Freight and tax unknown</dd></div><div class="evidence-row"><dt>Delivery estimate</dt><dd>${supplier.days} days to Bengaluru · not independently confirmed</dd></div><div class="evidence-row"><dt>Freshness & uncertainty</dt><dd>${freshness(supplier.observed)}. Reconfirm before commitment. No live ERP connection.</dd></div></dl>${supplier.evidence?`<div class="file-preview"><div class="eyebrow">ILLUSTRATIVE SOURCE SUMMARY · PAGE 1</div><h3>${p().evidence}</h3><p>${escapeHTML(certificate.issuer)}<br>${escapeHTML(certificate.id)}<br>Coverage: ${escapeHTML(certificate.scope)}<br>Date: ${escapeHTML(certificate.date)}</p></div><p class="hint">Uploaded → extracted → supplier confirmed.<br><b>Not independently verified.</b> This is a simulated document summary, not an authentic certificate.</p>`:`<div class="banner"><span>No supporting declaration is attached. This offer is excluded from confirmed eligibility until the required evidence is supplied.</span></div>`}<div style="margin-top:20px">${button('View supplier task report','agent','secondary','data-role="evidence"')}</div>`);
}
function draftBody(proposal) {
  return `To: ${proposal.supplier}\nRequest: ${number(proposal.quantity)} ${proposal.unit} of ${proposal.product}\nSpecification: ${proposal.spec}\nDestination: Bengaluru\nDelivery requested: within 14 days\nIndicative base price: ₹${number(proposal.price)} / ${proposal.unit==='kg'?'kg':'unit'}\nIndicative subtotal: ₹${number(proposal.price*proposal.quantity)}\nPlease confirm current availability, evidence coverage, delivery, freight, tax, and final quotation.\n\nLOCAL DRAFT ONLY — not sent. No reservation or purchase commitment.`;
}
function reviewApproval() {
  const supplier=selectedRecord();
  if(state.status!=='ready'||!eligible(supplier)||state.resultVersion!==state.comparisonVersion){toast('Recheck the current supplier information before reviewing a draft.');return;}
  state.approval={supplier:supplier.name,supplierId:supplier.id,quantity:state.quantity,unit:p().unit,product:p().product,spec:p().spec,price:supplier.price,profile:state.profile,profileName:p().name,requirementVersion:state.requirementVersion,comparisonVersion:state.comparisonVersion,supplierRevision:supplier.revision,templateVersion:state.templateVersions[state.profile],createdAt:Date.now()};
  const dialog=$('#approval-dialog');
  dialog.innerHTML=`<div class="dialog-header"><div><div class="eyebrow">YOUR APPROVAL, YOUR NEXT STEP</div><h2 id="approval-title">Make room for a good conversation.</h2></div><button class="close-dialog" data-action="close-dialog" aria-label="Close approval review">×</button></div><p class="body-copy">Approve the creation of this exact local RFQ draft. It will not be sent to the supplier.</p><div id="approval-warning" class="banner error" role="alert" hidden style="margin-top:15px"></div><div class="report"><b>${supplier.name}</b><br>${number(state.quantity)} ${p().unit} · ${p().product}<br>₹${number(supplier.price*state.quantity)} base subtotal<br>Freight, tax, final delivery and availability need confirmation.</div><details><summary style="cursor:pointer;font-size:12px;min-height:30px">Read the proposed draft</summary><div class="draft-text">${escapeHTML(draftBody(state.approval))}</div></details><p class="hint" style="margin-top:15px">Bound to requirement v${state.requirementVersion}, supplier source revision ${supplier.revision}, comparison v${state.comparisonVersion}, profile v${state.templateVersions[state.profile]}. Checked again at confirmation.</p><label class="check-label"><input id="approve-checkbox" type="checkbox">I approve creating this local draft only. I understand that no message, reservation, or purchase will be made.</label><div class="dialog-actions">${button('Cancel','close-dialog','secondary')}${button('Approve & create draft','confirm-approval','primary')}</div><hr><p class="hint">DEMO TEST · change the facts while this review stays open.</p>${button(`Simulate stock change to ${number(p().lowerStock)}`,'stock-change','text-button')}`;
  dialog.showModal();
}
function confirmApproval() {
  const proposal=state.approval;
  const supplier=proposal&&supplierRecords().find(item=>item.id===proposal.supplierId);
  const stale=!proposal||proposal.profile!==state.profile||proposal.requirementVersion!==state.requirementVersion||proposal.comparisonVersion!==state.comparisonVersion||proposal.templateVersion!==state.templateVersions[state.profile]||proposal.supplierRevision!==supplier?.revision||state.status!=='ready'||state.resultVersion!==state.comparisonVersion||!eligible(supplier)||Date.now()-proposal.createdAt>300000;
  if(stale) {
    $('#approval-warning').hidden=false;
    $('#approval-warning').textContent='Draft blocked: this review is outdated or expired. Close it, recheck offers, and explicitly approve a new proposal.';
    recordHistory('Outdated approval blocked','No draft was created. A version or eligibility check failed at confirmation.','Approval');
    toast('Approval blocked. The proposal must be rechecked.');return;
  }
  if(!$('#approve-checkbox').checked){toast('Please explicitly approve the local draft before continuing.');$('#approve-checkbox').focus();return;}
  const key=[proposal.profile,proposal.requirementVersion,proposal.comparisonVersion,proposal.supplierId,proposal.supplierRevision,proposal.templateVersion].join(':');
  const existing=state.drafts.find(draft=>draft.key===key);
  if(!existing) {state.drafts.unshift({...proposal,key,body:draftBody(proposal),stale:false});recordHistory('Local RFQ draft created',`${proposal.supplier}; ${number(proposal.quantity)} ${proposal.unit}. Explicit buyer approval recorded. Nothing sent.`,'Approval');}
  $('#approval-dialog').close();state.approval=null;render();
  toast(existing?'This approved draft already exists. No duplicate created.':'RFQ draft created locally. Nothing sent or reserved.');
}

function parseCSV(text) {
  const rows=[];let row=[],field='',quoted=false;
  text=text.replace(/^\uFEFF/,'');
  for(let i=0;i<text.length;i++) {
    const char=text[i];
    if(char==='"') {if(quoted&&text[i+1]==='"'){field+='"';i++;}else quoted=!quoted;}
    else if(char===','&&!quoted){row.push(field.trim());field='';}
    else if((char==='\n'||char==='\r')&&!quoted){if(char==='\r'&&text[i+1]==='\n')i++;row.push(field.trim());if(row.some(Boolean))rows.push(row);row=[];field='';}
    else field+=char;
  }
  if(quoted)throw new Error('The CSV has an unclosed quoted field.');
  row.push(field.trim());if(row.some(Boolean))rows.push(row);
  if(rows.length<2)throw new Error('Include a header row and at least one product row.');
  const headers=rows.shift();
  if(headers.some(header=>!header)||new Set(headers).size!==headers.length)throw new Error('Column names must be non-empty and unique.');
  if(rows.some(values=>values.length!==headers.length))throw new Error('Every CSV row must have the same number of columns as the header.');
  return {headers,rows:rows.map(values=>Object.fromEntries(headers.map((header,index)=>[header,values[index]])))};
}
function loadCSV(text,fileName) {
  try {
    const parsed=parseCSV(text);
    state.upload={...state.upload,...parsed,fileName,step:2,confirmed:false,mapping:{}};
    const aliases={product:['product','item','name'],quantity:['quantity','stock','available'],unit:['unit','units'],price:['price','base_price','rate'],observed:['observed','observed_date','date']};
    for(const [field,names] of Object.entries(aliases))state.upload.mapping[field]=parsed.headers.find(header=>names.includes(header.toLowerCase()))||'';
    render();toast('CSV parsed locally. Review the column mapping and first product row.');
  }catch(error){toast(error.message);}
}
function extract() {
  if(!state.upload.certificate)return;
  const source=state.upload.certificate;
  const scope=state.upload.scope;const reference=state.upload.reference.trim();
  if(!reference){toast('Add a coverage reference before requesting extraction.');$('#document-reference')?.focus();return;}
  state.upload.extraction='working';
  recordHistory('Document agent started','extract_document requested explicitly for a local attachment.','Document');render();
  setTimeout(()=>{
    if(state.upload.certificate!==source||state.upload.extraction!=='working')return;
    state.upload.draft={...(source.sample?sampleCertificate(state.profile):{issuer:'',id:'',date:''}),scope:`${reference} · ${scope}`};
    state.upload.extraction='review';recordHistory('Document draft ready',source.sample?'Sample fields extracted for supplier review. Authenticity unverified.':'Manual entry required. No OCR was performed on the uploaded file.','Document');render();toast('Document draft ready. Review the fields before publication.');
  },freezeTime!==null?0:900);
}

document.addEventListener('click',event=>{
  const target=event.target.closest('[data-action]');if(!target)return;
  const action=target.dataset.action;
  if(action==='close-dialog'){target.closest('dialog')?.close();return;}
  if(action==='agent'){agentDetail(target.dataset.role);return;}
  if(action==='evidence'){evidenceDetail(target.dataset.id);return;}
  if(action==='select-supplier'){state.selected=target.dataset.id;render();toast(`${selectedRecord().name} selected for your review.`);return;}
  if(action==='review-approval'){reviewApproval();return;}
  if(action==='confirm-approval'){confirmApproval();return;}
  if(action==='stock-change'){changeStock();return;}
  if(action==='run'||action==='reconnect'){run();return;}
  if(action==='profile'){changeProfile(target.dataset.profile);return;}
  if(action==='activity'){openDetail(dialogHeader('PUBLIC OPERATIONAL SUMMARIES','Every handoff, visible.')+activityView(true)+`<p class="hint" style="margin-top:20px">Times are illustrative offsets in this simulated run. Events describe assignments, tools, and reports only.</p>`);return;}
  if(action==='go-supplier'){$('#detail-dialog').close();location.hash='supplier';return;}
  if(action==='workspace'){openDetail(dialogHeader('DEMO WORKSPACE','Atelier Collective')+`<p class="body-copy">Riya Kumar · workspace administrator<br>Buyer workspace: atelier-demo<br>Timezone: Asia/Kolkata</p><div class="report">This local prototype has no authentication or cross-tenant data access. Supplier records belong to this illustrative workspace.</div>`);return;}
  if(action==='sample-request') {
    invalidate('The sample request replaces the previous comparison.');
    state.quantity=p().quantity;state.requirementVersion++;state.manualMessage='';run();return;
  }
  if(action==='new-request'){invalidate('A new request superseded the previous comparison.');state.hasRequest=false;state.manualMessage='';state.status='empty';state.events=[];state.requirementVersion++;render();$('#message').focus();return;}
  if(action==='voice') {
    state.voice=!state.voice;
    if(state.voice){$('#message').value=`I need ${number(p().quantity)} ${p().unit} of ${p().product.toLowerCase()}, delivered to Bengaluru within 14 days.`;toast('Voice demo: sample transcript inserted. No microphone is accessed. Review and submit it.');}
    else toast('Voice demo stopped.');
    target.classList.toggle('voice-active',state.voice);target.innerHTML=`<span class="wave" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></span>${state.voice?'Stop voice demo':'Voice demo · try it'}`;return;
  }
  if(['no-match','disconnect','tool-error'].includes(action)) {
    state.runToken++;state.resultVersion=0;
    state.status=action==='no-match'?'no-match':action==='disconnect'?'reconnect':'error';state.forcedNoMatch=action==='no-match';
    state.events=[{role:action==='tool-error'?'supplier':'manager',text:action==='tool-error'?'Supplier lookup failed · retry available':action==='disconnect'?'Connection paused · brief preserved':'Evidence check · no fully supported option',tool:action==='tool-error'?'find_supplier_offers → simulated timeout':action==='disconnect'?'demo_transport → disconnected':'check_offer_evidence → required evidence missing',status:action==='tool-error'?'Failed':action==='disconnect'?'Paused':'Complete'}];
    recordHistory('Demo scenario: '+state.status,'Previous results are not available for approval in this state.');render();return;
  }
  if(action==='reset'){location.href=location.pathname+location.search+'#buyer';location.reload();return;}
  if(action==='sample-csv'){loadCSV(`product,quantity,unit,price,observed\n${p().product},${p().stock},${p().unit},${p().prices[0]},2026-12-11`,'sample-catalogue.csv');return;}
  if(action==='publish-csv') {
    const row=mappedRow();const error=rowError(row);if(error){toast(error);return;}
    if(!$('#catalogue-confirm').checked){toast('Confirm that you reviewed the supplier row before publishing.');$('#catalogue-confirm').focus();return;}
    publish({stock:Number(row.quantity),price:Number(row.price),observed:row.observed});state.upload.step=3;state.upload.confirmed=true;
    invalidate('Supplier published a reviewed catalogue row. Availability and price changed in a new source revision.');recordHistory('Catalogue revision published',`${row.product}; ${row.quantity} ${row.unit}; supplier-confirmed source revision ${primary().revision}.`,'Publication');render();toast('Reviewed row published locally. Buyer results need a fresh check.');return;
  }
  if(action==='sample-certificate'){state.upload.certificate={name:'sample-'+state.profile+'-declaration.pdf',sample:true};state.upload.extraction='idle';render();toast('Sample certificate attached. Request extraction when ready.');return;}
  if(action==='extract'){extract();return;}
  if(action==='extraction-error'){state.upload.extraction='failed';render();return;}
  if(action==='review-document'){state.upload.extraction='review';render();return;}
  if(action==='open-draft'){const draft=state.drafts[Number(target.dataset.index)];openDetail(dialogHeader('LOCAL RFQ · NEVER SENT',draft.supplier)+badge(draft.stale?'Outdated · reapproval required':'Draft created',draft.stale?'amber':'mint')+`<div class="draft-text" style="margin-top:20px">${escapeHTML(draft.body)}</div>`);}
});

document.addEventListener('submit',event=>{
  event.preventDefault();
  // A field named "id" shadows HTMLFormElement.id; read the attribute explicitly.
  const formId=event.target.getAttribute('id');
  if(formId==='quantity-form') {
    const quantity=Number($('#buyer-quantity').value);if(!Number.isInteger(quantity)||quantity<1||quantity>1000000)return;
    if(quantity===state.quantity){toast('Quantity is unchanged.');return;}
    invalidate('Buyer corrected the quantity. Earlier drafts need reapproval.');state.quantity=quantity;state.requirementVersion++;state.manualMessage='';run();return;
  }
  if(formId==='conversation-form') {
    const message=$('#message').value.trim();
    const match=message.match(/(?:\bneed\s+|^)([\d,]+)\s*(?:units?|bags?|totes?|kg|machines?)?\b/i);
    if(!match){toast('For this demo, start with “I need 5,000 units” or use the quantity field.');return;}
    const quantity=Number(match[1].replaceAll(',',''));if(!Number.isInteger(quantity)||quantity<1||quantity>1000000){toast('Use a whole quantity from 1 to 1,000,000.');return;}
    invalidate('A new buyer message changed the request version.');state.quantity=quantity;state.requirementVersion++;state.manualMessage=message;state.voice=false;run();return;
  }
  if(formId==='evidence-form') {
    const data=new FormData(event.target);if(!data.get('reviewed'))return;
    const certificate={issuer:data.get('issuer').trim(),id:data.get('id').trim(),date:data.get('date'),scope:data.get('scope').trim(),confirmed:true};
    if(!certificate.issuer||!certificate.id||!certificate.scope){toast('Please fill in all evidence fields.');return;}
    publish({certificate});
    state.upload.draft={...primary().certificate};state.upload.extraction='published';
    invalidate('Supplier-confirmed evidence was published in a new source revision.');recordHistory('Evidence confirmed by supplier','Document fields reviewed and published. Independently verified: no.','Publication');render();toast('Supplier-confirmed evidence published locally. Recheck buyer results.');return;
  }
  if(formId==='template-form') {
    const extra=$('#additional-field').value.trim();const required=$('#required-field').checked;
    if(required&&!extra){toast('Name the additional field before making it required.');$('#additional-field').focus();return;}
    if(extra&&!p().fields.includes(extra))extras().set(extra,required||extras().get(extra)===true);
    state.templateVersions[state.profile]++;state.requirementVersion++;
    invalidate('Administrator saved a new profile version. Existing facts are preserved; eligibility must be checked again.');
    recordHistory('Domain profile version saved',`${p().name} v${state.templateVersions[state.profile]}${extra?'; field added: '+extra:''}.`,'Profile');render();toast('Profile version saved locally. Buyer comparison requires a recheck.');
  }
});
document.addEventListener('change',async event=>{
  const target=event.target;
  if(target.id==='document-scope'){state.upload.scope=target.value;return;}
  if(target.id==='document-reference'){state.upload.reference=target.value;return;}
  if(target.id==='supplier-profile'){changeProfile(target.value);return;}
  if(target.dataset.map){state.upload.mapping[target.dataset.map]=target.value;state.upload.confirmed=false;$('#catalogue-confirm').checked=false;$('#csv-preview').innerHTML=csvPreview();return;}
  if(target.id==='catalogue-confirm'){state.upload.confirmed=target.checked;return;}
  if(target.id==='csv-upload') {
    const file=target.files[0];if(!file)return;
    state.upload={...state.upload,step:1,rows:null,headers:[],mapping:{},fileName:'',confirmed:false};
    render();
    if(!/\.csv$/i.test(file.name)||file.size>1024*1024){toast('Choose a CSV file smaller than 1 MB.');target.value='';return;}
    const pending=state.upload;
    try {
      const contents=await file.text();
      if(state.upload===pending)loadCSV(contents,file.name);
    }catch{
      if(state.upload===pending)toast('The CSV could not be read. Choose the file again.');
    }
    return;
  }
  if(target.id==='certificate-upload') {
    const file=target.files[0];if(!file)return;
    if(!/\.(pdf|jpe?g|png)$/i.test(file.name)||file.size>5*1024*1024){toast('Choose a PDF, JPG or PNG smaller than 5 MB.');target.value='';return;}
    state.upload.certificate={name:file.name,sample:false};state.upload.extraction='idle';render();toast('Attachment selected locally. No file content is transmitted.');
  }
});
document.addEventListener('input',event=>{if(event.target.id==='document-reference')state.upload.reference=event.target.value;});
// Native dialogs provide Escape, modal focus containment, and return focus.
$('#approval-dialog').addEventListener('close',()=>{state.approval=null;});
if(freezeTime!==null){runFrame(Math.min(3,Math.floor(freezeTime)));if(freezeTime>=4)finishRun();}
navigate();
window.__ready=true;
