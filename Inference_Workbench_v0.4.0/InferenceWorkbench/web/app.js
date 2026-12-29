'use strict';
const $=id=>document.getElementById(id), esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const gib=n=>n==null?'—':(n/1073741824).toFixed(1)+' GiB', mb=n=>n==null?'—':(n/1e6).toFixed(1)+' MB/s', pct=n=>n==null?'—':n.toFixed(0)+'%', fmt=(n,d=2)=>n==null?'—':Number(n).toFixed(d), fileGB=n=>(n/1e9).toFixed(1)+' GB';
let config={},appliedConfig={},profiles=[],profileWarnings=[],profileBusy=false,state={},models=[],view='chat',busy=false,aborter=null,toastTimer,metadata=null;
let chats;try{chats=JSON.parse(localStorage.getItem('iw.chats')||'[]')}catch{chats=[]}if(!Array.isArray(chats))chats=[];
let activeChat=chats[0]?.id;const samples=[], series={gpu:[],vram:[],cpu:[],ram:[],disk:[],speed:[]};let lastSample=0, lastRender=0;
function toast(t){$('toast').textContent=t;$('toast').classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').classList.remove('show'),5000)}
async function api(path,data){const o=data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Workbench':'local'},body:JSON.stringify(data)};const r=await fetch(path,o);const j=await r.json();if(!r.ok)throw Error(j.error||r.statusText);return j}
function navigate(v){view=v;document.querySelectorAll('.view').forEach(e=>e.classList.toggle('active',e.id==='view-'+v));document.querySelectorAll('nav button').forEach(e=>e.classList.toggle('active',e.dataset.view===v));$('crumb').textContent=({chat:'Chat',models:'Model library',inspector:'Model inspector',performance:'Performance',config:'Configuration',logs:'Engine logs'})[v];if(v==='models')scan();if(v==='performance')renderPerformance();if(v==='logs')renderLogs();if(v==='inspector')liveParams();if(v==='config'){renderProfileStatus();refreshCommand();}}
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>navigate(b.dataset.view));document.querySelectorAll('[data-jump]').forEach(b=>b.onclick=()=>navigate(b.dataset.jump));
function persist(){try{localStorage.setItem('iw.chats',JSON.stringify(chats.slice(0,60)))}catch{toast('Chat history storage is full.')}}
function current(){return chats.find(c=>c.id===activeChat)}
function newChat(){if(busy){toast('Stop the current response first.');return}activeChat=null;renderMessages();renderHistory();navigate('chat');$('prompt').focus()}
function renderHistory(){$('history').innerHTML='';chats.forEach(c=>{const b=document.createElement('button');b.className='history-item'+(c.id===activeChat?' selected':'');b.textContent=c.title||'New chat';b.title=c.title;b.onclick=()=>{if(busy){toast('Stop generating before switching chats.');return}activeChat=c.id;renderHistory();renderMessages();navigate('chat')};$('history').append(b)})}
function renderMessages(){const c=current();let html='';if(!c?.messages.length){html='<div class="empty-chat"><div class="hero-mark">✳</div><h2>Ready when you are</h2><p>Connect to a running model or load one from your library. Hardware readings appear alongside your conversation.</p><button class="outline" id="emptyModels">Open model library</button></div>'}else{for(const m of c.messages){html+=`<article class="message ${m.role}"><div class="msg-label">${m.role==='user'?'You':'Assistant'}</div>${m.reasoning?`<details ${busy&&!m.content?'open':''}><summary>Reasoning</summary>${esc(m.reasoning)}</details>`:''}<div class="msg-body">${esc(m.content|| (m.role==='assistant'&&busy?'Generating…':''))}</div>${m.warning?`<div class="msg-alert">${esc(m.warning)}</div>`:''}</article>`}}
$('messages').innerHTML=html;if($('emptyModels'))$('emptyModels').onclick=()=>navigate('models');$('messages').scrollTop=$('messages').scrollHeight}
function activeId(){return state.upstream?.models?.data?.[0]?.id||''}
function basename(p){return (p||'').split(/[\\/]/).pop()}
function displayName(){let id=activeId();return id?basename(id).replace(/\.gguf$/i,''):(state.managed&&state.run_config?basename(state.run_config.model):'No model connected')}
function repetition(s){let t=s.slice(-1800);if(t.length<150)return false;for(let k=1;k<=90;k++){let x=t.slice(-k);if(!x.trim())continue;let n=Math.max(10,Math.ceil(140/k));if(t.endsWith(x.repeat(n)))return true}return false}
async function send(){if(busy){aborter?.abort();return}let prompt=$('prompt').value.trim();if(!prompt)return;if(state.upstream?.status!=='ready'){toast('No ready llama.cpp server. Load a model or connect to port '+config.backend_port+'.');return}if(!current()){let c={id:Date.now().toString(),title:prompt.slice(0,50),messages:[]};chats.unshift(c);activeChat=c.id}let params=state.managed&&state.run_config&&!sameModel(appliedConfig.model,state.run_config.model)?state.run_config:appliedConfig;let c=current();c.messages.push({role:'user',content:prompt});let payload=c.messages.map(m=>({role:m.role,content:m.content}));let answer={role:'assistant',content:'',reasoning:''};c.messages.push(answer);$('prompt').value='';busy=true;aborter=new AbortController();$('send').innerHTML='Stop <span>■</span>';renderHistory();renderMessages();persist();let got=false;try{
const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json','X-Workbench':'local'},signal:aborter.signal,body:JSON.stringify({messages:payload,model:activeId()||undefined,stream:true,temperature:params.temperature,top_k:params.top_k,top_p:params.top_p,min_p:params.min_p,repeat_penalty:params.repeat_penalty,repeat_last_n:params.repeat_last_n,max_tokens:params.max_tokens,seed:params.seed})});if(!r.ok){let j=await r.json();throw Error(j.error||r.statusText)}const reader=r.body.getReader(),decoder=new TextDecoder();let buffer='';
while(true){const {done,value}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});let lines=buffer.split('\n');buffer=lines.pop();for(let line of lines){if(!line.startsWith('data:'))continue;let raw=line.slice(5).trim();if(raw==='[DONE]')continue;let chunk;try{chunk=JSON.parse(raw)}catch{continue}if(chunk.error)throw Error(typeof chunk.error==='string'?chunk.error:chunk.error.message||JSON.stringify(chunk.error));let d=chunk.choices?.[0]?.delta||{};if(d.content){answer.content+=d.content;got=true}if(d.reasoning_content||d.reasoning){answer.reasoning+=d.reasoning_content||d.reasoning;got=true}if($('repeatGuard').checked&&(repetition(answer.content)||repetition(answer.reasoning))){answer.warning='Repetition guard stopped a probable output loop. This is a heuristic, not a diagnosis.';aborter.abort();break}}
if(performance.now()-lastRender>100){renderMessages();lastRender=performance.now()}if(aborter.signal.aborted)break}
if(!got&&!answer.warning)answer.warning='No text returned by the backend.'}catch(e){if(e.name==='AbortError'){if(!answer.warning)answer.warning='Generation interrupted.'}else answer.warning=e.message}finally{busy=false;$('send').innerHTML='Send <span>↑</span>';renderMessages();persist()}}
$('send').onclick=send;$('prompt').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send()}};$('benchmarkPrompt').onclick=()=>{$('prompt').value='Explain in approximately 1,000 words how modern CPU cache hierarchies work, including L1, L2, L3, memory controllers, DDR5 bandwidth and cache coherency.';$('prompt').focus()};
$('newChat').onclick=newChat;$('clearChats').onclick=()=>{if(busy)return toast('Stop the response first.');if(confirm('Clear local chat history?')){chats=[];activeChat=null;persist();renderHistory();renderMessages()}};
let discovery={},scanAttempted=false,lastDiscoveryPhase='';
const scanning=()=>['searching','verifying'].includes(discovery.phase);
function renderDiscovery(){
  if(!$('scanStatus'))return;
  const d=discovery,active=scanning();
  $('scanApps').disabled=active;$('scanModels').disabled=active;$('scanPc').disabled=active;$('saveRoot').disabled=active;
  $('cancelScan').disabled=!active;$('scanProgress').hidden=!active;
  $('scanStatus').textContent=({idle:'Model discovery',searching:'Searching model files…',verifying:'Checking duplicate copies…',complete:'Catalog updated',cancelled:'Scan cancelled',error:'Scan could not finish'})[d.phase]||'Model discovery';
  $('scanDetail').textContent=d.error|| (d.phase==='searching'?('Searching '+(d.current_root||'selected locations')):d.phase==='verifying'?'Matching candidates are verified by file contents. Large copies can take time.':d.phase==='cancelled'?'Previous catalog retained.':d.phase==='complete'?'Models remain in their original locations.':'Search common AI app folders, a custom folder or all fixed drives on this PC.');
  $('scanCounts').textContent=[d.dirs!=null?d.dirs.toLocaleString()+' folders checked':'',d.found!=null?d.found+' GGUF files found':'',d.duplicates?d.duplicates+' verified duplicate copies grouped':'',d.skipped?d.skipped+' inaccessible/changed entries skipped':'',d.verified_bytes?gib(d.verified_bytes)+' verified':'',d.models!=null?d.models+' unique entries':''].filter(Boolean).join(' · ');
}
async function scan(auto=true){
  try{
    discovery=await api('/api/discovery');renderDiscovery();
    const roots=await api('/api/discovery/roots');$('knownRoots').innerHTML=roots.map(r=>'<div class="root-location"><strong>'+esc(r.name)+'</strong><span>'+ (r.exists?'Found':'Not found')+'</span><small title="'+esc(r.path)+'">'+esc(r.path)+'</small></div>').join('');
    models=await api('/api/models');renderModels();
    if(auto&&!scanAttempted&&!discovery.has_index&&!scanning()){
      scanAttempted=true;await startDiscovery('apps',false);
    }
  }catch(e){$('modelsList').textContent=e.message}
}
async function startDiscovery(scope,confirmPc=true){
  if(scanning())return;
  if(scope==='pc'&&confirmPc&&!confirm('Search all accessible Windows fixed drives for GGUF files? Duplicate candidates are verified by file contents; this may take a while. No model files will be moved or deleted.'))return;
  try{discovery=await api('/api/discovery/start',{scope});lastDiscoveryPhase=discovery.phase;renderDiscovery();renderModels()}
  catch(e){toast(e.message)}
}
function renderModels(){
  let q=$('modelSearch').value.toLowerCase();
  let list=models.filter(m=>(m.locations||[m]).some(l=>[l.name,l.path,l.source,...(l.aliases||[]),...profilesFor(l.path).map(p=>p.name)].some(x=>String(x).toLowerCase().includes(q))));
  $('modelCount').textContent=list.length+' unique model'+(list.length===1?'':'s');
  $('modelsList').replaceChildren();
  if(!list.length){$('modelsList').innerHTML='<div class="panel empty-panel">'+(scanning()?'Searching for GGUF files…':'No models in this catalog. Search a folder or scan your PC.')+'</div>';return}
  for(const model of list){
    const locations=model.locations||[model];let m=locations.find(l=>sameModel(l.path,readConfig().model))||locations.find(l=>profilesFor(l.path).length)||locations[0];
    let row=document.createElement('div');row.className='model-row';let quant=model.name.match(/(?:IQ|Q)[0-9][A-Z0-9_]+|MXFP4|BF16|F16/i)?.[0]||'GGUF';
    row.innerHTML='<div class="model-symbol">✳</div><div class="model-summary"><strong class="library-name"></strong><small class="library-meta"></small><small class="library-path"></small></div><span class="size"></span><div class="row-buttons"><button class="outline inspect">Inspect</button><button class="primary load">Configure</button></div>';
    const update=()=>{
      const name=row.querySelector('.library-name'),meta=row.querySelector('.library-meta'),path=row.querySelector('.library-path');
      name.textContent=m.name;name.title=m.path;path.textContent=m.path;path.title=m.path;
      const count=profilesFor(m.path).length,incomplete=m.shards<m.expected;
      meta.textContent=quant+' · '+(m.source||'Local folder')+' · '+(m.role==='auxiliary'?'Auxiliary file · ': '')+m.shards+' file'+(m.shards===1?'':'s')+(m.companion?' + Engram':'')+(incomplete?' · incomplete split':'')+' · '+count+' saved configuration'+(count===1?'':'s');
      row.querySelector('.size').textContent=fileGB(m.size+m.companion_size);
      row.querySelector('.load').disabled=incomplete||m.role==='auxiliary';
      row.querySelector('.load').title=m.role==='auxiliary'?'Auxiliary GGUF is not a standalone core model':incomplete?'Missing split files':'';
    };
    row.querySelector('.inspect').onclick=()=>{$('inspectPath').value=m.path;navigate('inspector');inspectFile()};
    row.querySelector('.load').onclick=()=>openModel(m);
    if(locations.length>1){
      const wrap=document.createElement('div');wrap.className='location-field';
      const select=document.createElement('select');select.setAttribute('aria-label','File location for '+model.name);
      locations.forEach((l,i)=>select.add(new Option(l.path+(profilesFor(l.path).length?' · saved profiles':''),String(i))));
      select.value=String(locations.indexOf(m));select.onchange=()=>{m=locations[Number(select.value)];update()};
      const label=document.createElement('small');label.textContent=locations.length+' identical locations · choose file';
      wrap.append(label,select);row.append(wrap);
    }
    update();$('modelsList').append(row);
  }
}
$('scanApps').onclick=()=>startDiscovery('apps');
$('scanModels').onclick=()=>startDiscovery('folder');
$('scanPc').onclick=()=>startDiscovery('pc');
$('cancelScan').onclick=async()=>{try{await api('/api/discovery/stop',{});toast('Cancelling scan…')}catch(e){toast(e.message)}};
$('modelSearch').oninput=renderModels;
$('saveRoot').onclick=async()=>{try{let root=$('modelRoot').value.trim();appliedConfig=await api('/api/config',{root});config={...readConfig(),root};buildConfig();await startDiscovery('folder')}catch(e){toast(e.message)}};
function showInspector(){let path=state.run_config?.model||config.model;$('inspectPath').value=path;navigate('inspector');if(path)inspectFile()}
$('inspectActive').onclick=showInspector;$('inspectBtn').onclick=inspectFile;$('inspectCompanion').onclick=()=>{if(!config.shard)return toast('No companion file configured.');$('inspectPath').value=config.shard;inspectFile()};
async function inspectFile(){let path=$('inspectPath').value.trim();if(!path)return toast('Enter a GGUF file path.');$('inspectResult').innerHTML='Reading GGUF tensor descriptors…';try{metadata=await api('/api/inspect',{path});let m=metadata.metadata,a=m['general.architecture']||'Unknown',v=k=>m[a+'.'+k]??'Not declared';let count=(metadata.parameters/1e9).toFixed(2)+'B';let data=[['Name',m['general.name']||basename(path)],['Architecture',a],['File size',fileGB(metadata.size)],['Tensor elements (this file)',count],['Tensor count',metadata.tensor_count.toLocaleString()],['Layers',v('block_count')],['Experts per layer',v('expert_count')],['Experts used per token',v('expert_used_count')],['Native context',v('context_length')],['Embedding length',v('embedding_length')],['Attention heads',v('attention.head_count')],['GGUF version',metadata.version]];$('inspectResult').innerHTML=`<div class="section-heading"><h2>File metadata</h2><small>${esc(basename(path))}</small></div><div class="inspect-grid">${data.map(([k,v])=>`<div><small>${esc(k)}</small><strong>${esc(v)}</strong></div>`).join('')}</div><h2>Tensor types</h2><div class="inspect-grid">${Object.entries(metadata.types).map(([k,v])=>`<div><small>${esc(k)}</small><strong>${v} tensors</strong></div>`).join('')}</div><div class="section-heading"><h2>All metadata keys</h2><small>Large arrays summarised</small></div><div class="scroll-table"><table class="data-table"><thead><tr><th>Key</th><th>Value</th></tr></thead><tbody>${Object.entries(m).map(([k,v])=>`<tr><td>${esc(k)}</td><td>${esc(typeof v==='object'?JSON.stringify(v):String(v).slice(0,2048))}</td></tr>`).join('')}</tbody></table></div><div class="section-heading" style="margin-top:18px"><h2>Tensor descriptors</h2><small>First ${metadata.tensors.length} of ${metadata.tensor_count}</small></div><div class="scroll-table"><table class="data-table"><thead><tr><th>Tensor</th><th>Shape</th><th>Type</th></tr></thead><tbody>${metadata.tensors.map(t=>`<tr><td>${esc(t.name)}</td><td>${esc(t.shape.join(' × '))}</td><td>${esc(t.type)}</td></tr>`).join('')}</tbody></table></div>`;}catch(e){$('inspectResult').textContent=e.message}}
const groups=[
['Engine & files','Choose the existing executable and model files.',[['engine','llama-server executable','text','wide'],['root','Models directory','text','wide'],['model','Core GGUF file','text','wide'],['shard','External GGUF companion / Engram (optional)','text','wide'],['backend_port','Local server port','number']]],
['Memory & compute','Changes require a model reload.',[['context','Context tokens','number'],['ngl','GPU layers (99 = all eligible)','number'],['threads','Generation threads','number'],['batch_threads','Batch threads','number'],['batch','Logical batch','number'],['ubatch','Micro-batch','number'],['parallel','Parallel slots','number'],['flash','Flash Attention',['auto','on','off']],['mmap','Load mode',['auto','mmap','none','mlock','mmap+mlock','dio']],['gpu_margin','VRAM safety margin (MiB)','number'],['lazy','Lazy Engram loading','bool'],['cpu_experts','Keep routed experts on CPU side','bool'],['cache_fit','Auto-fit GPU expert cache','bool'],['cache_mib','Manual expert cache (MiB)','number'],['cpu_share','CPU share of eligible cache misses (0–1)','number',null,'0.05'],['spec','Speculative decoding',['none','ngram-simple','ngram-mod','ngram-cache']]]],
['MoE diagnostics','Opt-in routing trace. Requires model reload; tracing may reduce generation speed and consumes temporary disk space.',[['moe_trace','Capture native expert routing trace','bool']]],
['Reasoning & sampling','Reasoning options require reload; sampling applies to the next request.',[['reasoning','Reasoning mode',['auto','on','off']],['reasoning_budget','Reasoning token budget (-1 unlimited)','number'],['preserve','Preserve reasoning in history','bool'],['temperature','Temperature','number',null,'0.05'],['top_k','Top K','number'],['top_p','Top P','number',null,'0.01'],['min_p','Min P','number',null,'0.01'],['repeat_penalty','Repeat penalty','number',null,'0.01'],['repeat_last_n','Repeat window (tokens)','number'],['max_tokens','Maximum response tokens','number'],['seed','Seed (-1 random)','number']]]];
function buildConfig(){ $('configFields').innerHTML=groups.map(([title,desc,fields])=>`<div class="panel"><div class="section-heading"><div><h2>${title}</h2><small>${desc}</small></div></div><div class="config-grid">${fields.map(([k,label,type,wide,step])=>{let val=config[k];if(type==='bool')return `<div class="field toggle"><input id="f_${k}" type="checkbox" ${val?'checked':''}><label for="f_${k}">${label}</label></div>`;return `<div class="field ${wide||''}"><label for="f_${k}">${label}</label>${Array.isArray(type)?`<select id="f_${k}">${type.map(v=>`<option value="${esc(v)}" ${v===val?'selected':''}>${esc(v)}</option>`).join('')}</select>`:`<input id="f_${k}" type="${type}" value="${esc(val)}" ${type==='number'?'step="'+(step||'1')+'"':''}>`}</div>`}).join('')}</div></div>`).join('');$('modelRoot').value=config.root||'';$('configBanner').textContent='Configured settings are a launch profile, not necessarily the live backend configuration. Model loading flags depend on your llama.cpp build; unsupported arguments will appear in Engine logs.';renderProfilePanel();
const modelInput=$('f_model');modelInput.addEventListener('change',()=>{if(!profilesFor(modelInput.value).some(p=>p.id===config.profile_id))config.profile_id='';renderProfilePanel()});
$('configFields').oninput=renderProfileStatus}
function readConfig(){let out={...config};for(const [, , fs] of groups)for(const [k,l,t] of fs){const e=$('f_'+k);if(e)out[k]=t==='bool'?e.checked:t==='number'?Number(e.value):e.value}if(!profilesFor(out.model).some(p=>p.id===out.profile_id))out.profile_id='';return out}

function modelKey(p){let k=String(p||'').trim().replace(/\\/g,'/');return /^[a-z]:\//i.test(k)||k.startsWith('//')?k.toLowerCase():k}
function sameModel(a,b){return modelKey(a)===modelKey(b)}
function profilesFor(model){return profiles.filter(p=>sameModel(p.settings.model,model))}
function selectedProfile(){return profilesFor($('f_model')?.value||config.model).find(p=>p.id===config.profile_id)}
function profileMatches(p,c){return !!p&&Object.entries(p.settings).every(([k,v])=>k==='model'?sameModel(v,c[k]):v===c[k])}
function draftEdited(){const current=readConfig();return Object.keys(current).some(k=>current[k]!==config[k])}
function renderProfileStatus(){
  if(!$('profileSelect'))return;
  const c=readConfig(),p=selectedProfile();
  let exact=profileMatches(p,c);
  $('profileStatus').textContent=p?(exact?'Saved snapshot':'Edited settings'):'Custom settings';
  $('profileStatus').classList.toggle('dirty',!!p&&!exact);
  $('newProfile').disabled=profileBusy||!c.model?.trim();
  for(const id of ['updateProfile','renameProfile','deleteProfile'])$(id).disabled=profileBusy||!p;
  $('profileSelect').disabled=profileBusy;
  $('profileName').disabled=profileBusy;
}
function renderProfilePanel(resetName=true){
  let model=$('f_model')?.value||config.model||'',items=profilesFor(model),p=items.find(x=>x.id===config.profile_id);
  $('profileModel').textContent=model?basename(model):'Select a GGUF model first';
  $('profileModel').title=model;
  let select=$('profileSelect');select.replaceChildren(new Option('Custom / current settings',''));
  items.forEach(x=>select.add(new Option(x.name,x.id)));
  select.value=p?.id||'';
  if(resetName)$('profileName').value=p?.name||'';
  $('profileWarnings').textContent=profileWarnings.length?'Some profile files could not be read: '+profileWarnings.join('; '):'';
  renderProfileStatus();
}
async function refreshProfiles(){
  const result=await api('/api/profiles');profiles=result.profiles;profileWarnings=result.warnings||[];
}
function applyProfile(p,base=readConfig()){
  config={...base,...p.settings,profile_id:p.id};
  buildConfig();refreshCommand();
}
function openModel(m){
  const c=readConfig();
  if(sameModel(c.model,m.path)){navigate('config');return}
  if(draftEdited()&&!confirm('Discard unsaved changes to this configuration?'))return;
  const saved=profilesFor(m.path).slice().sort((a,b)=>b.updated.localeCompare(a.updated));
  if(saved.length){applyProfile(saved[0],c);toast('Selected saved configuration: '+saved[0].name)}
  else{
    config={...c,model:m.path,shard:m.companion||'',profile_id:''};
    config.lazy=!!m.companion;config.cpu_experts=/deepseek|moe|a\d+b/i.test(m.name);config.cache_fit=config.cpu_experts;config.ngl=config.cpu_experts?99:8;
    buildConfig();
    if(m.companions.length>1)toast('Multiple Engram files found. Select the correct companion manually.');
  }
  navigate('config');
}
$('profileSelect').onchange=()=>{
  const id=$('profileSelect').value,c=readConfig(),p=profilesFor(c.model).find(x=>x.id===id);
  if(!id){config.profile_id='';renderProfilePanel();return}
  if(!p|| (draftEdited()&&!confirm('Replace the unsaved editor settings with "'+p.name+'"?'))){$('profileSelect').value=selectedProfile()?.id||'';return}
  applyProfile(p,c);toast('Configuration selected. Reload the model to apply launch settings.');
};
async function profileAction(action){
  if(profileBusy)return;
  const c=readConfig(),selected=selectedProfile(),name=$('profileName').value.trim();
  if(action!=='new'&&!selected)return;
  if(action==='update'&&!confirm('Overwrite settings in "'+selected.name+'"?'))return;
  if(action==='delete'&&!confirm('Delete "'+selected.name+'"? The model files will not be touched.'))return;
  profileBusy=true;renderProfileStatus();
  try{
    if(action==='delete'){
      await api('/api/profiles/delete',{id:selected.id});config={...c,profile_id:''};
    }else if(action==='rename'){
      let p=await api('/api/profiles/rename',{id:selected.id,name});config={...c,profile_id:p.id};
    }else{
      let p=await api('/api/profiles/save',{...(action==='update'?{id:selected.id}:{}),name:action==='update'?selected.name:name,settings:c});
      config={...c,...p.settings,profile_id:p.id};
    }
    await refreshProfiles();
    buildConfig();refreshCommand();
    toast(action==='delete'?'Configuration deleted':action==='rename'?'Configuration renamed':'Named configuration saved. No model was restarted.');
  }catch(e){toast(e.message)}
  finally{profileBusy=false;renderProfileStatus()}
}
$('newProfile').onclick=()=>profileAction('new');$('updateProfile').onclick=()=>profileAction('update');$('renameProfile').onclick=()=>profileAction('rename');$('deleteProfile').onclick=()=>profileAction('delete');

async function refreshCommand(){try{let r=await api('/api/command',readConfig());$('commandPreview').textContent=r.command}catch(e){$('commandPreview').textContent=e.message}}
$('refreshCommand').onclick=refreshCommand;$('copyCommand').onclick=()=>copy($('commandPreview').textContent);$('saveConfig').onclick=async()=>{try{config=await api('/api/config',readConfig());appliedConfig={...config};buildConfig();refreshCommand();toast('Settings saved')}catch(e){toast(e.message)}};
$('startServer').onclick=async()=>{try{let c=readConfig();if(c.shard&&c.lazy&&['none','mlock','dio'].includes(c.mmap))return toast('Lazy Engram loading requires memory mapping.');let result=await api('/api/start',c);config=result.config||c;appliedConfig={...config};toast('Server starting. Watch Engine logs.');navigate('logs')}catch(e){toast(e.message)}};
$('stopServer').onclick=async()=>{if(!state.managed)return toast('Only a server started by Workbench can be stopped here.');if(!confirm('Stop the managed llama.cpp process?'))return;try{await api('/api/stop',{});toast('Managed server stopped.')}catch(e){toast(e.message)}};
$('engineAction').onclick=()=>navigate('config');
async function copy(s){try{await navigator.clipboard.writeText(s);toast('Copied')}catch{toast('Clipboard unavailable. Select the text to copy.')}}$('copyLogs').onclick=()=>copy($('logs').textContent);
function renderLogs(){let e=$('logs');e.textContent=state.logs?.join('\n')||'No managed server output yet. External server logs are not intercepted.'}
function graph(canvas,data,color,max,grid=false){if(!canvas)return;let w=canvas.clientWidth||200,h=canvas.clientHeight||31,dpr=window.devicePixelRatio||1;canvas.width=w*dpr;canvas.height=h*dpr;const ctx=canvas.getContext('2d');ctx.scale(dpr,dpr);ctx.clearRect(0,0,w,h);if(grid){ctx.strokeStyle=getComputedStyle(document.documentElement).getPropertyValue('--border').trim()||'#e5eaf0';for(let i=1;i<=4;i++){let yy=i*h/5;ctx.beginPath();ctx.moveTo(0,yy);ctx.lineTo(w,yy);ctx.stroke()}}let d=data.map(x=>x??null);if(!d.some(x=>x!=null))return;let den=Math.max(max||1,...d.filter(x=>x!=null));let pts=d.map((x,i)=>[i*w/Math.max(1,d.length-1),h-3-(x??0)/den*(h-6)]);ctx.beginPath();ctx.moveTo(0,h);pts.forEach(([x,y])=>ctx.lineTo(x,y));ctx.lineTo(pts.at(-1)[0],h);ctx.closePath();ctx.fillStyle=color+'17';ctx.fill();ctx.beginPath();let moving=true;pts.forEach(([x,y],i)=>{if(d[i]===null){moving=true;return}if(moving){ctx.moveTo(x,y);moving=false}else ctx.lineTo(x,y)});ctx.strokeStyle=color;ctx.lineWidth=1.8;ctx.stroke()}
const col={gpu:'#3876db',vram:'#7866c9',cpu:'#168469',ram:'#259eac',disk:'#c78932',speed:'#285cce'};
function hardware(){let t=state.telemetry||{},g=t.gpu||{},c=t.cpu||{},r=t.ram||{},d=t.disk||{};let entries=[['gpu',g.name||'GPU',pct(g.util),'GPU utilisation',[g.temp!=null?g.temp.toFixed(0)+' °C':'',g.power!=null?g.power.toFixed(0)+' W':'',g.clock!=null?g.clock.toFixed(0)+' MHz':''].filter(Boolean).join(' · '),100],['vram','GPU memory',g.used!=null?gib(g.used):'—','Dedicated VRAM',g.total?gib(g.total)+' total':'',100],['cpu','CPU',pct(c.util),c.physical?c.physical+' cores / '+c.logical+' threads':'CPU utilisation',c.clock?Math.round(c.clock)+' MHz':'',100],['ram','System RAM',r.used!=null?gib(r.used):'—','Physical memory',r.total?gib(r.total)+' total':'',100],['disk','Storage read',mb(d.read),'All disks',d.write!=null?'Write '+mb(d.write):'',null]];$('hardwareCards').innerHTML=entries.map(([key,n,val,sub,extra])=>`<div class="hardware-card"><div class="hw-top"><div class="hw-label" title="${esc(n)}">${esc(n)}</div><div class="hw-value">${esc(val)}</div></div><canvas id="spark_${key}"></canvas><div class="hw-sub"><span>${esc(sub)}</span><span>${esc(extra)}</span></div></div>`).join('');entries.forEach(([k,n,v,s,e,max])=>graph($('spark_'+k),series[k],col[k],max));$('telemetryStatus').textContent=t.time?'LIVE':'WAITING';$('telemetryStatus').classList.toggle('live',!!t.time)}
function memRows(items,total){return '<div class="bar">'+items.map(([l,v,c])=>`<span style="width:${Math.max(0,Math.min(100,100*v/Math.max(total,1)))}%;background:${c}"></span>`).join('')+'</div>'+items.map(([l,v,c])=>`<div class="mem-row"><span class="mem-label"><i class="swatch" style="background:${c}"></i>${esc(l)}</span><span>${(v/1024).toFixed(2)} GiB</span></div>`).join('')}
function memoryHtml(){const a=state.allocation||{},t=state.telemetry||{},g=t.gpu||{},r=t.ram||{};let h='';if(g.total){let used=g.used/1048576,total=g.total/1048576;h+=`<div class="memory-block"><div class="memory-title"><strong>Dedicated VRAM</strong><span>${gib(g.used)} / ${gib(g.total)}</span></div>${memRows([['Used (all processes)',used,'#7866c9'],['Available',Math.max(0,total-used),'#e4e9ef']],total)}</div>`}else h+='<div class="tiny-note">GPU memory readings unavailable.</div>';if(a.free_at_start_mib){let items=[['Model weights',a.model_mib,'#3876db'],['MoE expert cache',a.expert_cache_mib,'#168469'],['Context',a.context_mib,'#a58add'],['Compute buffers',a.compute_mib,'#c78932'],['Margin / remainder',Math.max(0,a.free_at_start_mib-a.model_mib-a.expert_cache_mib-a.context_mib-a.compute_mib),'#d8dee8']];h+=`<div class="memory-block"><div class="memory-title"><strong>Runtime startup budget</strong><span>${(a.free_at_start_mib/1024).toFixed(1)} GiB</span></div>${memRows(items,a.free_at_start_mib)}<p class="tiny-note">Reported by MoE cache fit; budget, not live allocations.</p></div>`}else h+='<p class="tiny-note">Internal GPU budget appears when the managed runtime reports MoE cache fit values.</p>';if(r.total){let used=r.used/1048576,total=r.total/1048576;h+=`<div class="memory-block"><div class="memory-title"><strong>Physical RAM</strong><span>${gib(r.used)} / ${gib(r.total)}</span></div>${memRows([['Used (system-wide)',used,'#259eac'],['Available',Math.max(0,total-used),'#e4e9ef']],total)}</div>`}if(a.mapped_mib){h+=`<div class="memory-block"><div class="memory-title"><strong>Mapped host weights</strong><span>${(a.mapped_mib/1024).toFixed(1)} GiB</span></div>${memRows([['Pinned',a.pinned_mib,'#168469'],['Not pinned',Math.max(0,a.mapped_mib-a.pinned_mib),'#d8dee8']],a.mapped_mib)}<p class="tiny-note">Mapped is not the same as resident RAM. Do not add these figures to system usage.</p></div>`}if(state.storage?.core!=null){let x=state.storage, total=x.core+(x.companion||0);h+=`<div class="memory-block"><div class="memory-title"><strong>Model files on disk</strong><span>${fileGB(total)}</span></div>${memRows([['Core selected GGUF',x.core/1048576,'#3876db'],...(x.companion?[['Companion GGUF',x.companion/1048576,'#c78932']]:[])],total/1048576)}<p class="tiny-note">File sizes, not live disk-resident bytes. Split models show selected file only.</p></div>`}return h}
function metrics(){let t=state.timing||{};return [['Generation',t.generation==null?'—':fmt(t.generation)+' t/s'],['Recent rate',t.recent==null?'—':fmt(t.recent)+' t/s'],['Generated',t.tokens==null?'—':t.tokens.toLocaleString()],['Prompt rate',t.prompt_rate==null?'—':fmt(t.prompt_rate)+' t/s']]}
function renderPerformance(){let m=metrics();$('perfCards').innerHTML=m.map(([k,v])=>`<div class="metric-card"><small>${esc(k)}</small><strong>${esc(v)}</strong></div>`).join('');graph($('speedChart'),series.speed,col.speed,null,true);$('perfMemory').innerHTML=memoryHtml();renderLiveMonitor($('flow'),state);}
function liveParams(){let r=state.run_config;let props=state.upstream?.props?.default_generation_settings;let settings=r?Object.entries(r).filter(([k])=>!['engine','root','model','shard','profile_id'].includes(k)):Object.entries(props?.params||{}).filter(([k,v])=>typeof v!=='object');let title=r?('Running launch profile'+(state.run_profile?' · '+state.run_profile:'')):props?'Backend-reported defaults':'Runtime parameters';$('liveParams').innerHTML='<div class="section-heading"><h2>'+esc(title)+'</h2><small>'+(r?'Parameters used at launch':props?'Not necessarily per-request values':'Unavailable')+'</small></div>'+(settings.length?'<div class="scroll-table"><table class="data-table"><tbody>'+settings.map(([k,v])=>'<tr><td>'+esc(k.replaceAll('_',' '))+'</td><td>'+esc(v)+'</td></tr>').join('')+'</tbody></table></div>':'<p class="tiny-note">Load or connect to a model to view reported settings.</p>')}
let updateAlertKey='';
function renderEngineVersion(){
  const e=state.engine_version||{},b=e.build||{},latest=e.latest||{},label=$('engineBuild'),src=$('engineBuildSource'),link=$('engineRelease');
  label.textContent='llama.cpp · '+(b.label||'unknown');
  src.textContent=(e.source||'Checking engine')+(e.release_error?' · update check failed':latest.label?' · latest '+latest.label:' · checking releases');
  label.title=b.error||b.label||'Backend has not reported its version';
  src.title=e.release_error||'Build numbers on custom forks may not be comparable with upstream releases.';
  link.hidden=e.comparison!=='update';
  if(e.comparison==='update'){
    link.textContent='New release '+latest.label+' ↗';link.title='Open official release page; check custom engine compatibility before updating.';
    let key=b.label+' / '+latest.label;
    if(updateAlertKey!==key){updateAlertKey=key;toast('llama.cpp update available: '+latest.label+' (check build compatibility).')}
  }
}
$('engineCheck').onclick=async()=>{try{await api('/api/engine/check-update',{});toast('Checking for a llama.cpp update…')}catch(e){toast(e.message)}};
function statusRender(){renderEngineVersion();let s=state.upstream?.status||'offline',status=s==='ready'?'Connected':s==='loading'||state.managed?'Starting engine':s==='error'?'Backend error':'Engine offline';let ss=s==='ready'?'ready':state.managed||s==='loading'?'loading':s;[$('sideDot'),$('modelDot')].forEach(e=>e.className='statusdot '+ss);$('sideStatus').textContent=status;$('activeModel').textContent=s==='ready'?displayName():state.managed?'Loading '+basename(state.run_config?.model):'No model connected';$('chatModel').textContent=s==='ready'||state.managed?displayName():'No model connected';let props=state.upstream?.props||{},slot=state.upstream?.slots?.[0]||{},ctx=slot.n_ctx||props.default_generation_settings?.n_ctx||state.run_config?.context;let used=slot.n_past??slot.n_tokens??null;$('chatContext').textContent=ctx?(used!=null?used.toLocaleString()+' / ':'')+Number(ctx).toLocaleString():'—';$('chatModelInfo').textContent=s==='ready'?(state.managed?'Managed runtime':'External server')+' · localhost:'+state.upstream.port+(state.run_profile?' · '+state.run_profile:''):state.managed?'Starting model…':'Load a model or connect to a running llama.cpp server';$('chatTiming').textContent=state.timing?.generation!=null?fmt(state.timing.generation)+' t/s · '+(state.timing.tokens||0)+' tokens':status;$('engineAction').textContent=state.managed?'Engine settings':s==='ready'?'Connected · settings':'Configure engine';$('sideMemory').innerHTML=memoryHtml();$('sideInference').innerHTML='<div class="inference-grid">'+metrics().map(([k,v])=>`<div><small>${esc(k)}</small><strong>${esc(v)}</strong></div>`).join('')+'</div>';hardware();renderLiveMonitor($('liveMonitor'),state);if(view==='performance')renderPerformance();if(view==='logs')renderLogs();if(view==='inspector')liveParams()}
function record(){const t=state.telemetry||{},g=t.gpu||{},c=t.cpu||{},r=t.ram||{},d=t.disk||{};if(!t.time||t.time===lastSample)return;lastSample=t.time;let a={time:new Date(t.time*1000).toISOString(),gpu:g.util??null,vram:g.total?100*g.used/g.total:null,cpu:c.util??null,ram:r.total?100*r.used/r.total:null,disk:d.read==null?null:d.read/1e6,speed:state.timing?.generation??null,pcie_rx:g.pcie_rx??null,pcie_tx:g.pcie_tx??null};for(let k in series){series[k].push(a[k]);if(series[k].length>90)series[k].shift()}samples.push(a);if(samples.length>14400)samples.shift()}
$('exportCsv').onclick=()=>{if(!samples.length)return toast('No telemetry samples yet.');let keys=Object.keys(samples[0]),data=keys.join(',')+'\n'+samples.map(x=>keys.map(k=>x[k]??'').join(',')).join('\n');let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type:'text/csv'}));a.download='workbench-telemetry.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)};
async function poll(){try{state=await api('/api/state');record();statusRender();
discovery=state.discovery||discovery;
const phase=discovery.phase;
if(view==='models'){renderDiscovery();if(phase!==lastDiscoveryPhase&&['complete','cancelled','error'].includes(phase)){models=await api('/api/models');renderModels()}}
lastDiscoveryPhase=phase}catch(e){$('sideStatus').textContent='Dashboard disconnected'}finally{setTimeout(poll,1400)}}
const appearanceDefaults={theme:'system',layout:'standard'};
let appearance={...appearanceDefaults};
try{const saved=JSON.parse(localStorage.getItem('iw.appearance')||'{}');if(['system','light','dark','slate'].includes(saved.theme))appearance.theme=saved.theme;if(['standard','focus','monitor'].includes(saved.layout))appearance.layout=saved.layout}catch{}
const colorPreference=window.matchMedia('(prefers-color-scheme: dark)');
function applyAppearance(){
  const theme=appearance.theme==='system'?(colorPreference.matches?'dark':'light'):appearance.theme;
  document.documentElement.dataset.theme=theme;document.documentElement.dataset.layout=appearance.layout;
  $('themeSelect').value=appearance.theme;$('layoutSelect').value=appearance.layout;
  $('layoutDescription').textContent=({standard:'Balanced view with live hardware telemetry alongside every page.',focus:'Expanded chat and configuration space; hardware remains available under Performance.',monitor:'Wider telemetry dashboard with larger, two-column hardware cards on wide displays.'})[appearance.layout];
  try{localStorage.setItem('iw.appearance',JSON.stringify(appearance))}catch{}
  if(state.telemetry){hardware();renderLiveMonitor($('liveMonitor'),state);if(view==='performance')renderPerformance()}
}
$('appearanceAction').onclick=()=>$('appearanceDialog').showModal();
$('closeAppearance').onclick=$('doneAppearance').onclick=()=>$('appearanceDialog').close();
$('themeSelect').onchange=()=>{appearance.theme=$('themeSelect').value;applyAppearance()};
$('layoutSelect').onchange=()=>{appearance.layout=$('layoutSelect').value;applyAppearance()};
colorPreference.addEventListener('change',()=>{if(appearance.theme==='system')applyAppearance()});
applyAppearance();

(async()=>{config=await api('/api/config');appliedConfig={...config};await refreshProfiles();buildConfig();$('inspectPath').value=config.model;renderHistory();renderMessages();poll()})().catch(e=>toast(e.message));
