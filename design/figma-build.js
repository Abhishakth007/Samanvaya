// Run with Figma use_figma. Native editable layouts, existing raster characters.
const ids = [], frames = [], variables = [];
const record = n => { ids.push(n.id); return n; };
for (const style of ['Regular', 'Medium', 'Bold']) await figma.loadFontAsync({family:'Manrope',style});
const page = figma.currentPage;
const hex = h => ({r:parseInt(h.slice(1,3),16)/255,g:parseInt(h.slice(3,5),16)/255,b:parseInt(h.slice(5,7),16)/255});
const colors = {canvas:'#F7F8F2',ink:'#173D35',action:'#176653',stage:'#DCEBE3',gold:'#DDBF70',border:'#D2DDD5',white:'#FFFFFF',muted:'#52685E',warning:'#7A4B0A',warningBg:'#FFF1D9',blue:'#DFEBF5',coral:'#F8E4DD',lavender:'#EAE5F5'};
const collection = figma.variables.createVariableCollection('Samanvaya / foundations');
const mode = collection.defaultModeId;
const vars = {};
for (const [name,value] of Object.entries(colors)) {
  const v = figma.variables.createVariable('palette/'+name, collection, 'COLOR');
  v.scopes = ['FRAME_FILL','SHAPE_FILL','TEXT_FILL','STROKE_COLOR'];
  v.setValueForMode(mode,{...hex(value),a:1}); v.setVariableCodeSyntax('WEB','--sv-'+name); variables.push(v.id);
  const semantic = figma.variables.createVariable('semantic/'+name,collection,'COLOR');
  semantic.scopes = v.scopes; semantic.setValueForMode(mode,{type:'VARIABLE_ALIAS',id:v.id}); semantic.setVariableCodeSyntax('WEB','--sv-'+name); variables.push(semantic.id); vars[name]=semantic;
}
const paint = name => [figma.variables.setBoundVariableForPaint({type:'SOLID',color:hex(colors[name])},'color',vars[name])];
function stack(parent,name,w,direction='VERTICAL',gap=16,bg=null,pad=0) {
  const n=record(figma.createAutoLayout(direction)); n.name=name; if(parent)parent.appendChild(n);
  n.resize(w,1); n.layoutSizingHorizontal='FIXED'; n.layoutSizingVertical='HUG'; n.itemSpacing=gap;
  n.paddingLeft=n.paddingRight=n.paddingTop=n.paddingBottom=pad; n.fills=bg?paint(bg):[]; n.clipsContent=false; return n;
}
function txt(parent,str,w,size=14,bold=false,color='ink') {
  const t=record(figma.createText()); parent.appendChild(t); t.name=str.slice(0,65); t.fontName={family:'Manrope',style:bold?'Bold':'Regular'};
  t.fontSize=size; t.resize(w,20); t.textAutoResize='HEIGHT'; t.lineHeight={unit:'PERCENT',value:145}; t.characters=str; t.fills=paint(color); return t;
}
function panel(parent,name,w,bg='white',pad=20) {const p=stack(parent,name,w,'VERTICAL',16,bg,pad);p.cornerRadius=20;p.strokes=paint('border');p.strokeWeight=1;return p;}
function pill(parent,label,w,bg='stage') {const p=stack(parent,label,w,'HORIZONTAL',0,bg,8);p.cornerRadius=12;txt(p,label,w-16,11,true,bg==='warningBg'?'warning':'action');return p;}
const buttonSet=await figma.importComponentSetByKeyAsync('cc8b558dc7d9684011b6b99ce8e6509399bc836b');
const base=buttonSet.children.find(n=>n.type==='COMPONENT'&&n.name==='Variant=Primary, State=Default, Size=Medium');if(!base)throw Error('Imported button missing');
const labelKey=Object.keys(buttonSet.componentPropertyDefinitions).find(k=>k.startsWith('Label#'));if(!labelKey)throw Error('Button label property missing');
for(const t of base.findAll(n=>n.type==='TEXT')) {for(const f of t.getRangeAllFontNames(0,t.characters.length))await figma.loadFontAsync(f);}
function button(parent,label,w=200){const b=record(base.createInstance());parent.appendChild(b);b.name='Action / '+label;b.setProperties({[labelKey]:label});b.resize(w,44);b.fills=paint('action');b.cornerRadius=12;for(const c of b.findAll(n=>n.type==='TEXT')){c.fills=paint('white');ids.push(c.id);}return b;}
const hashes={manager:'2fab4143b25914baaa5baa2f331b69503dd88a58',supplier:'a3528eaf97c5d72a2d59719d8b2ff70021beff2b',evidence:'c621f942c0985a3b03f86e00328bea21e2e4281e',alternatives:'78cbe699be9668b0c3e8a94d0e2f3f8aab4a8ad2',documents:'e3f006c7aabc0ab8be4a9b70f609e68be966a328',team:'3e6d35a0a0952c7dad2b407054c8a904274d0670'};
function artwork(parent,role,w,h=w){const n=record(figma.createFrame());parent.appendChild(n);n.name='Blender / '+role;n.resize(w,h);n.fills=[{type:'IMAGE',imageHash:hashes[role],scaleMode:'FIT'}];return n;}
const components={};
for(const [i,role] of ['manager','supplier','evidence','alternatives','documents'].entries()){
  const c=record(figma.createComponent());page.appendChild(c);c.name='Agent / '+role;c.description='Role identity. State labels remain readable when motion is paused. Image is a locally rendered Blender asset.';c.layoutMode='VERTICAL';c.resize(114,180);c.primaryAxisSizingMode='AUTO';c.counterAxisSizingMode='FIXED';c.itemSpacing=4;c.paddingLeft=c.paddingRight=8;c.paddingTop=c.paddingBottom=8;c.fills=[];c.x=3000+i*150;c.y=-400;
  artwork(c,role,98,108);txt(c,role[0].toUpperCase()+role.slice(1),98,12,true);const s=txt(c,role==='manager'?'Coordinating':'Ready',98,11,false,'muted');const prop=c.addComponentProperty('Status','TEXT',s.characters);s.componentPropertyReferences={characters:prop};components[role]=c;
}
function agent(parent,role,status){const c=components[role];const n=record(c.createInstance());parent.appendChild(n);const key=Object.keys(c.componentPropertyDefinitions).find(k=>k.startsWith('Status#'));if(key)n.setProperties({[key]:status});return n;}
let count=0;
function screen(name,subtitle,section='Buyer workspace') {
  const root=stack(page,name,1440,'HORIZONTAL',0,'canvas'); root.resize(1440,1040);root.layoutSizingVertical='FIXED';root.clipsContent=true;root.x=3000+(count%2)*1540;root.y=Math.floor(count/2)*1160;count++;frames.push({id:root.id,name});
  const side=stack(root,'Workspace navigation',184,'VERTICAL',28,'ink',24);side.resize(184,1040);side.layoutSizingVertical='FIXED';txt(side,'samanvaya',136,22,true,'white');txt(side,'THE AGENT ATELIER',136,10,true,'gold');
  for(const s of ['Buyer workspace','Supplier studio','Templates','Activity history'])txt(side,s,136,14,s===section,s===section?'white':'stage');
  const brand=stack(side,'Workspace identity',136,'VERTICAL',10,null,0);txt(brand,'ACME SOURCING',136,10,true,'gold');txt(brand,'Private workspace\nEnglish · हिंदी',136,13,false,'stage');txt(side,'Design preview\nSimulated data',136,11,false,'stage');
  const main=stack(root,'Main content',1256,'VERTICAL',24,null,24);
  const header=stack(main,'Page heading',1208,'HORIZONTAL',24);const title=stack(header,'Title',900,'VERTICAL',6);txt(title,name.replace(/^\d+ · /,''),900,30,true);txt(title,subtitle,900,14,false,'muted');pill(header,'INTERACTIVE DESIGN',240);
  return {root,main};
}
function note(parent,title,body,w=280,bg='white'){const c=panel(parent,title,w,bg);txt(c,title,w-40,15,true);txt(c,body,w-40,13,false,'muted');return c;}
function event(parent,label,body,w){const p=stack(parent,label,w,'VERTICAL',4);txt(p,label,w,12,true);txt(p,body,w,12,false,'muted');return p;}
function stage(parent,w=552){
 const p=panel(parent,'Live coordination stage',w,'stage');const inner=w-40;const h=stack(p,'Stage heading',inner,'HORIZONTAL',16);txt(h,'Your team, at work.',inner-140,23,true);pill(h,'3 tasks running',124,'white');
 const center=stack(p,'Manager directing specialists',inner,'HORIZONTAL',16);artwork(center,'manager',164,180);const brief=stack(center,'Manager task brief',inner-180,'VERTICAL',8);txt(brief,'SAMA · MANAGER',inner-180,11,true);txt(brief,'“Check stock, validate evidence, then report the gaps.”',inner-180,17,true);txt(brief,'To you: “I’m checking the details so you can choose with confidence.”',inner-180,12,false,'muted');
 txt(p,'TASKS ASSIGNED  →  SPECIALISTS STARTED',inner,10,true,'muted');const row=stack(p,'Specialist team',inner,'HORIZONTAL',8);agent(row,'supplier','Checking stock');agent(row,'evidence','Reading sources');agent(row,'alternatives','Standby');agent(row,'documents','Tool-triggered');
 txt(p,'ACTIVITY · PUBLIC TASK REPORTS',inner,10,true,'muted');event(p,'Manager → Supplier · catalogue.search','Find suppliers with 5,000 units and delivery within 14 days.',inner);event(p,'Supplier → Evidence · source handoff','3 candidates found. Check document scope and expiry.',inner);event(p,'Evidence → Manager · result','2 documents current. 1 claim still needs confirmation.',inner);
 txt(p,'Motion: on     Pause animation     View task details',inner,11,false,'action');return p;
}
{
const {main}=screen('01 · Find the right supplier. Together.','A clear request. A visible team. An answer you can inspect.');
const row=stack(main,'Buyer three-column workspace',1208,'HORIZONTAL',20);
const chat=panel(row,'Conversation',288);pill(chat,'VOICE + TEXT',248);txt(chat,'Tell Sama what you need.',248,22,true);txt(chat,'You · English',248,11,true,'muted');txt(chat,'I need 5,000 cotton tote bags, delivered to Bengaluru in 14 days.',248,16);note(chat,'Sama','Of course. I’ll check supplier stock, delivery estimates and the supporting documents.',248,'stage');txt(chat,'YOUR REQUIREMENT',248,10,true,'muted');txt(chat,'Cotton tote bags\n5,000 units · Bengaluru\nDelivery within 14 days\nEvidence: product certificate',248,14);button(chat,'Edit requirement',248);txt(chat,'Listening preview · microphone off',248,11,false,'muted');button(chat,'Try voice demo',248);
stage(row);
const results=stack(row,'Recommendation rail',328,'VERTICAL',16);const c=panel(results,'Current recommendation',328);pill(c,'2 MATCHES · 1 NEEDS REVIEW',288);txt(c,'A shortlist with receipts.',288,22,true);txt(c,'Kaveri Supply Co.',288,18,true);txt(c,'₹42 / unit · 6,000 available\n10–12 days · supplier estimate',288,14);txt(c,'Source: supplier catalogue v12\nUpdated 8 minutes ago',288,12,false,'muted');button(c,'Compare suppliers',288);note(results,'Evidence is visible','Open the source, see the exact page or row, and know what is still uncertain.',328);note(results,'Nothing committed yet','You review every reservation, substitution or purchase action.',328,'warningBg');
}
{
const {main}=screen('02 · Compare with confidence.','Every number has a source. Every uncertainty stays visible.');
const row=stack(main,'Comparison and evidence',1208,'HORIZONTAL',24);const comparison=panel(row,'Supplier comparison',776);
txt(comparison,'Your shortlist · 5,000 units',736,24,true);
for(const values of [['SUPPLIER','PRICE / UNIT','AVAILABLE','DELIVERY'],['Kaveri Supply Co.','₹42','6,000','10–12 days'],['Nila Trading','₹45','8,000','12–14 days'],['Western Supply','₹39','Unknown','Needs review']]){const r=stack(comparison,'Supplier row',736,'HORIZONTAL',16);values.forEach((v,i)=>txt(r,v,[244,140,140,164][i],14,values[0]==='SUPPLIER'));}
note(comparison,'Why Kaveri is first','Meets the requested quantity. Lowest supplied price among the matching candidates. Delivery remains an estimate; certificate scope needs buyer review.',736,'stage');button(comparison,'Review draft request',280);
const evidence=panel(row,'Source drawer',408);pill(evidence,'SUPPLIER-PROVIDED',368);txt(evidence,'Product certificate',368,24,true);artwork(evidence,'evidence',140);txt(evidence,'Kaveri · cotton tote bags\nScope: product family\nReference: CERT-DEMO-014\nSource: certificate.pdf · page 1\nPublished with catalogue v12',368,14);note(evidence,'Extracted ≠ authenticated','This is a supplier-provided document. Extraction reads its contents; authenticity has not been independently verified.',368,'warningBg');button(evidence,'Open source preview',368);
}
{
const {main}=screen('03 · Stock changed. Your team responds.','A supplier update invalidates the earlier recommendation before you approve.');
const banner=panel(main,'Stock update',1208,'warningBg');txt(banner,'Kaveri availability changed: 6,000 → 3,000 units',1168,24,true);txt(banner,'Catalogue v13 supersedes v12. The previous shortlist and approval are now out of date.',1168,14);
const row=stack(main,'Recheck workspace',1208,'HORIZONTAL',24);stage(row,552);const p=panel(row,'Alternative proposal',632);pill(p,'RECHECK COMPLETE',592);txt(p,'Nila can cover the full request.',592,28,true);txt(p,'8,000 available · ₹45/unit · 12–14 days\nPrice difference: +₹15,000 for 5,000 units',592,16);note(p,'Manager → Alternatives','Find a full-quantity option. Do not substitute or reserve without buyer approval.',592,'stage');txt(p,'Your choice',592,17,true);button(p,'Review Nila proposal',280);button(p,'Change quantity instead',280);txt(p,'No automatic substitution. Previous approval cannot be reused.',592,13,false,'muted');
}
{
const {main}=screen('04 · You make the final call.','Review the latest data and the exact action before anything leaves your workspace.');
const row=stack(main,'Approval review',1208,'HORIZONTAL',24);const summary=panel(row,'Action summary',752);pill(summary,'AWAITING BUYER APPROVAL',712);txt(summary,'Create a draft request for quote',712,28,true);txt(summary,'Supplier: Nila Trading\nQuantity: 5,000 cotton tote bags\nIndicative total: ₹225,000 before tax and shipping\nRequested delivery: within 14 days\nEvidence: product certificate · supplier-provided\nSource version: Nila catalogue v8',712,17);note(summary,'Before you approve','The server rechecks the source version. If stock or terms changed, this review expires and Sama asks you to review again.',712,'warningBg');button(summary,'Approve and create draft',340);txt(summary,'This creates a draft only. It does not send a message, reserve inventory or place an order.',712,13,false,'muted');
const c=panel(row,'Calm approval state',432,'stage');artwork(c,'manager',240);txt(c,'“Everything is ready for your review.”',392,24,true);txt(c,'Agents rest while you decide.\nNo urgent countdown. No implied commitment.',392,15);pill(c,'NEXT: DRAFT CREATED',260,'white');
}
{
const {main}=screen('05 · Supplier studio','Keep your catalogue current. Give buyers facts they can trust.','Supplier studio');
const row=stack(main,'Catalogue and ingestion',1208,'HORIZONTAL',24);const left=panel(row,'Supplier catalogue',744);txt(left,'Kaveri Supply Co. · catalogue',704,24,true);pill(left,'PROFILE: TEXTILES · V3',280);txt(left,'Product                 Stock             Price            Delivery',704,13,true,'muted');txt(left,'Cotton tote bag        6,000             ₹42              10–12 days\nCanvas pouch           2,400             ₹28              7–9 days',704,16);button(left,'Update stock',260);note(left,'Publish with a version','Your edit becomes catalogue v13. Affected buyer recommendations are marked out of date and rechecked.',704,'stage');txt(left,'Import a catalogue',704,20,true);txt(left,'1  Choose business profile\n2  Download its template or map your columns\n3  Fix missing fields and units\n4  Review and publish',704,15);button(left,'Upload CSV / map columns',340);
const right=panel(row,'Document attachment',440);artwork(right,'documents',132);txt(right,'Add certificates and supporting files',400,24,true);txt(right,'PDF, JPG or PNG\nAttach to: company / product / batch\nChoose the evidence type from your business profile.',400,15);button(right,'Choose document',400);txt(right,'Files stay private to the authorised workspace. Uploading does not publish extracted claims.',400,13,false,'muted');button(right,'Extract fields for review',400);txt(right,'Invokes extract_document(file_id, profile_version) only when requested.',400,12,false,'muted');
}
{
const {main}=screen('06 · Review what the document says.','Extraction proposes fields. The supplier confirms the published facts.','Supplier studio');
const row=stack(main,'Extraction review',1208,'HORIZONTAL',24);const source=panel(row,'Document preview',504,'stage');pill(source,'CERTIFICATE.PDF · PAGE 1',360,'white');txt(source,'PRODUCT CERTIFICATE',464,24,true);txt(source,'Example document preview\n\nProduct family: Cotton tote bags\nCertificate reference: CERT-DEMO-014\nIssuer: Example testing laboratory\nExpiry: 30 June 2027\n\nHighlighted source region appears beside each extracted field.',464,17);txt(source,'Demo artwork only · not an authentic certificate',464,12,false,'muted');
const fields=panel(row,'Suggested fields',680);txt(fields,'Suggested fields · 3 need your review',640,24,true);for(const [a,b] of [['Certificate reference','CERT-DEMO-014 · page 1 · review'],['Applies to','Cotton tote bags · product family · confirm scope'],['Expiry date','30 June 2027 · page 1 · confirm'],['Issuer verification','Not performed · supplier-provided evidence']])note(fields,a,b,640);button(fields,'Confirm fields and publish',360);txt(fields,'Low confidence or missing values remain unresolved. Retry extraction or type the value with a source reference.',640,13,false,'muted');
}
{
const {main}=screen('07 · Your business, your vocabulary.','Workspace administrators choose fields, units and evidence requirements.','Templates');
const row=stack(main,'Template configuration',1208,'HORIZONTAL',24);const p=panel(row,'Domain profiles',360);txt(p,'Business profiles',320,24,true);for(const name of ['Textiles · metres / units','Food · kg / batches','Machinery · units / capacity','Custom business profile'])note(p,name,'Select to review fields and evidence rules.',320);const fields=panel(row,'Profile editor',824);pill(fields,'TEXTILES · VERSION 3',300);txt(fields,'A template adapts to the business.',784,28,true);txt(fields,'Shared fields\nProduct ID · name · quantity · unit · currency · price · delivery estimate\n\nTextile fields\nMaterial · dimensions · GSM · colour · minimum order\n\nEvidence rules\nCertificate type · company/product/batch scope · expiry · source reference\n\nPublication rules\nMissing required fields block publication. Optional gaps remain visible.',784,16);button(fields,'Preview template / CSV',320);txt(fields,'Changing required fields creates a new profile version. Existing records keep their original version until migrated and reviewed.',784,13,false,'muted');
}
{
const {main}=screen('08 · Clear states, even when things go wrong.','Every state offers a useful next step. Motion never carries the only meaning.','Activity history');
const row=stack(main,'Recovery states',1208,'HORIZONTAL',24);for(const [name,body,action] of [['Connection interrupted','Your request is saved. Activity may be incomplete until the event stream reconnects.','Reconnect / type instead'],['No complete match','No supplier currently meets all the requirements. Review gaps or change the request.','Adjust requirement'],['Extraction failed','The document could not be read. Your original file is preserved; no fields were published.','Retry / enter manually']]){const c=panel(row,name,386,'white');txt(c,name,346,24,true);txt(c,body,346,16);button(c,action,346);}
const history=panel(main,'Activity history',1208);txt(history,'A readable record of what happened',1168,24,true);txt(history,'09:41  Request v1 accepted · 5,000 units\n09:41  Supplier and evidence tasks started\n09:42  Source v12 returned · shortlist available\n09:44  Supplier published v13 · stock reduced to 3,000\n09:44  Earlier recommendation invalidated · alternatives checked\n09:45  Buyer reviewed Nila v8 · draft RFQ created',1168,15);txt(history,'Pause animations · Reduce motion · Language · Text input · Source access denied state',1168,13,false,'muted');
}
{
const root=stack(page,'09 · Mobile buyer / 390',390,'VERTICAL',20,'canvas',20);root.x=6080;root.y=0;root.resize(390,1000);root.layoutSizingVertical='FIXED';root.clipsContent=true;frames.push({id:root.id,name:root.name});txt(root,'samanvaya',350,24,true);pill(root,'DESIGN PREVIEW',200);txt(root,'Your team is on it.',350,30,true);txt(root,'5,000 cotton tote bags · Bengaluru',350,14,false,'muted');const rail=stack(root,'Compact agent rail',350,'HORIZONTAL',12,'stage',12);artwork(rail,'manager',96,112);const s=stack(rail,'Team status',218,'VERTICAL',8);txt(s,'Sama is coordinating',218,17,true);txt(s,'Supplier · checking\nEvidence · reviewing\nAlternatives · ready',218,13);note(root,'Manager → Supplier','Check quantity and delivery. Return source versions.',350);note(root,'Kaveri Supply Co.','₹42/unit · 6,000 available\nSupplier catalogue v12 · updated 8m ago',350);button(root,'Compare suppliers',350);button(root,'Talk or type to Sama',350);txt(root,'Activity remains available as a text timeline. Reduced motion keeps every status visible.',350,13,false,'muted');
}
figma.currentPage.selection=[await figma.getNodeByIdAsync(frames[0].id)];
return {createdNodeIds:ids,variableIds:variables,collectionId:collection.id,frames,components:Object.fromEntries(Object.entries(components).map(([k,v])=>[k,v.id])),frameCount:frames.length};
