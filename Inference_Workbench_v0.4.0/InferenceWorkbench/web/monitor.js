'use strict';
// All rates and expert observations come from backend samples. Missing != zero.
let monitorMode='flow';
try{if(localStorage.getItem('iw.monitorMode')==='moe')monitorMode='moe'}catch{}
const monitorRoots=new Map();
const monEsc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const monRate=n=>Number.isFinite(n)&&n>=0?(n>=1e9?(n/1e9).toFixed(2)+' GB/s':(n/1e6).toFixed(1)+' MB/s'):'—';
const monGiB=n=>Number.isFinite(n)?(n/1073741824).toFixed(1)+' GiB':'—';
const monCount=n=>Number.isFinite(n)?n.toLocaleString():'—';
const monStamp=ts=>Number.isFinite(ts)?new Date(ts*1000).toLocaleTimeString():'—';
const monFresh=t=>Number.isFinite(t?.time)&&Date.now()/1000-t.time<8;
const monSet=(root,key,value)=>{let node=root.querySelector('[data-mon="'+key+'"]');if(node&&node.textContent!==value)node.textContent=value};
function monitorShell(root){
  root.innerHTML='<div class="monitor-heading"><div><h2>Live data paths</h2><small data-mon="status">Waiting for telemetry</small></div><div class="monitor-switch" role="group" aria-label="Live monitor view"><button type="button" data-mode="flow">Data flow</button><button type="button" data-mode="moe">MoE heatmap</button></div></div><div class="monitor-content"></div>';
  root.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{monitorMode=b.dataset.mode;try{localStorage.setItem('iw.monitorMode',monitorMode)}catch{};for(const [el,v] of monitorRoots)renderLiveMonitor(el,v.state)});
}
const gpuArt='<div class="device-art gpu-art" aria-hidden="true"><i class="gpu-bracket"></i><i class="fan"></i><i class="fan"></i><i class="fan"></i><i class="gpu-contacts"></i></div>';
const ramArt='<div class="device-art ram-art" aria-hidden="true"><div class="dimm"><i></i><i></i><i></i><i></i></div><div class="dimm"><i></i><i></i><i></i><i></i></div></div>';
const diskArt='<div class="device-art ssd-art" aria-hidden="true"><div class="ssd-pcb"><b></b><i></i><i></i><span></span></div></div>';
function flowTemplate(){
  return '<div class="device-flow">'+
    '<div class="flow-device gpu-node">'+gpuArt+'<div class="device-copy"><strong>Graphics card</strong><small data-mon="gpuName">—</small><b data-mon="vram">—</b></div></div>'+
    '<div class="flow-link pcie-link"><div class="wire-pair" aria-hidden="true"><i class="wire up" data-dir="rx"></i><i class="wire down" data-dir="tx"></i></div><div class="link-copy"><strong>PCIe · GPU device total</strong><div><span>↑ Host → GPU </span><b data-mon="rx">—</b></div><div><span>↓ GPU → host </span><b data-mon="tx">—</b></div><small>NVIDIA NVML</small></div></div>'+
    '<div class="flow-device host-node">'+ramArt+'<div class="device-copy"><strong>CPU + System RAM</strong><small data-mon="cpuName">—</small><b data-mon="ram">—</b><small>DRAM bandwidth: not measured</small></div></div>'+
    '<div class="flow-link disk-link"><div class="wire-pair" aria-hidden="true"><i class="wire up" data-dir="read"></i><i class="wire down" data-dir="write"></i></div><div class="link-copy"><strong>Storage I/O · all disks</strong><div><span>↑ Read to host </span><b data-mon="read">—</b></div><div><span>↓ Write to storage </span><b data-mon="write">—</b></div><small>OS disk counters</small></div></div>'+
    '<div class="flow-device storage-node">'+diskArt+'<div class="device-copy"><strong>SSD / storage</strong><small>Model files remain on disk</small><b data-mon="files">—</b></div></div>'+
    '</div><p class="tiny-note monitor-note">Measured device/system totals, not isolated GPU↔RAM or SSD↔RAM transfers. Lines indicate direction when traffic is reported; animation is illustrative. — means unavailable.</p>';
}
function updateFlow(root,state){
  const t=state.telemetry||{},fresh=monFresh(t),g=fresh?t.gpu||{}:{},r=fresh?t.ram||{}:{},d=fresh?t.disk||{}:{},c=fresh?t.cpu||{}:{};
  monSet(root,'gpuName',g.name||'GPU not reported');
  monSet(root,'vram',Number.isFinite(g.used)&&Number.isFinite(g.total)?monGiB(g.used)+' / '+monGiB(g.total):'—');
  monSet(root,'cpuName',c.physical?c.physical+' cores · '+c.logical+' threads':'Host memory controller');
  monSet(root,'ram',Number.isFinite(r.used)&&Number.isFinite(r.total)?monGiB(r.used)+' / '+monGiB(r.total):'—');
  let fileCount=state.storage?.core,comp=state.storage?.companion;
  monSet(root,'files',Number.isFinite(fileCount)?monGiB(fileCount+(comp||0))+' selected files':'—');
  for(const [k,v] of Object.entries({rx:g.pcie_rx,tx:g.pcie_tx,read:d.read,write:d.write})){
    monSet(root,k,monRate(v));const wire=root.querySelector('[data-dir="'+k+'"]');
    wire.classList.toggle('moving',Number.isFinite(v)&&v>0);
    wire.classList.toggle('unknown',!Number.isFinite(v));
  }
}
function moeTemplate(){
  return '<div class="moe-overview" data-mon="moeStats"></div><div class="moe-trace-status" data-mon="traceStatus"></div>'+
    '<div class="moe-map-wrap"><div class="moe-map-head"><strong>Experts by layer</strong><small data-mon="mapLabel">No expert report</small></div>'+
    '<canvas class="moe-map" aria-label="MoE layer by expert activation heatmap. Unknown cells are gray." hidden></canvas><div class="moe-empty" data-mon="mapEmpty">Waiting for model metadata</div>'+
    '<div class="moe-axis"><span>Expert ID →</span><span data-mon="mapAxis"></span></div>'+
    '<div class="moe-legend"><span><i class="heat-unknown"></i>Unknown</span><span><i class="heat-zero"></i>0</span><span><i class="heat-low"></i>Low</span><span><i class="heat-high"></i>High</span></div><small data-mon="cellTip" class="moe-tip">Hover a cell for details.</small></div>'+
    '<div class="moe-table-wrap"><table class="moe-table"><thead><tr><th>Reported location</th><th>Experts</th><th>Active</th></tr></thead><tbody data-mon="locations"></tbody></table></div>'+
    '<div class="moe-reports" data-mon="reports"></div><p class="tiny-note monitor-note" data-mon="moeNote"></p>';
}
function renderMoE(root,state){
  const m=state.moe||{},meta=m.metadata||{},a=state.allocation||{},raw=m.snapshot,t=m.trace||{},native=raw?.source==='MCT1 routing trace';
  // Snapshot is a historical observation; do not claim current residency when stale.
  const snap=(state.managed||m.last_run)&&raw?raw:null;
  const messages={disabled:'Native routing trace is off. Enable Capture native expert routing trace in Configuration, then reload the model.',waiting:'Waiting for the engine to create the routing trace.',empty:'Trace exists but is empty. Generate a response; if it stays empty, this engine may not implement or flush MCT1 routing traces.',header:'Waiting for a complete trace header.',header_ready:'Trace header found; awaiting routed expert selections.',reading:'Reading real expert IDs from the engine’s MCT1 trace.',locked:'Trace file is temporarily locked; retrying.',error:'Trace error: '+(t.error||'unsupported format')};
  monSet(root,'traceStatus',(messages[t.status]||'No native trace status.')+(t.bytes!=null?' · '+monCount(t.bytes)+' bytes · '+monCount(t.records||0)+' records':'')+(t.bytes>536870912?' · Trace exceeds 512 MB; stop/unload when finished.':'')+(t.ended?' · Engine stopped':''));
  const age=snap?Math.max(0,Date.now()/1000-snap.reported_at):Infinity;
  const recent=state.managed&&age<8;
  const stats=[['Routed experts / layer',monCount(meta.expert_count??snap?.expert_count)],['Selected / token / layer',monCount(meta.expert_used_count??snap?.expert_used_count)],['MoE layers in file',meta.expert_layers?.length?monCount(meta.expert_layers.length):'—'],['GPU cache budget',Number.isFinite(a.expert_cache_mib)?(a.expert_cache_mib/1024).toFixed(2)+' GiB':'—']];
  const statsHtml=stats.map(([k,v])=>'<div><small>'+monEsc(k)+'</small><strong>'+monEsc(v)+'</strong></div>').join('');
  const statsNode=root.querySelector('[data-mon="moeStats"]');if(statsNode.innerHTML!==statsHtml)statsNode.innerHTML=statsHtml;
  const grid=root.querySelector('.moe-map'),empty=root.querySelector('[data-mon="mapEmpty"]');
  const observed=new Map((snap?.layers||[]).map(l=>[l.layer,new Map(l.experts.map(e=>[e.id,e]))]));
  const sampled=new Map((snap?.layers||[]).filter(l=>native&&l.sample_tokens>0).map(l=>[l.layer,l]));
  const cell=(layer,id)=>observed.get(layer)?.get(id)||(sampled.has(layer)&&id<sampled.get(layer).expert_count?{activations:0,location:'unknown'}:undefined);
  const layerIDs=[...new Set([...(meta.expert_layers||[]),...(snap?.trace_layers||[]),...observed.keys()])].filter(x=>Number.isInteger(x)&&x>=0&&x<256).sort((a,b)=>a-b);
  let expertCount=Math.min(2048,Math.max(0,Number(meta.expert_count)||0,Number(snap?.expert_count)||0));
  for(const layer of observed.values())for(const id of layer.keys())expertCount=Math.min(2048,Math.max(expertCount,id+1));
  // Do not assume every transformer block has routed experts.
  const show=layerIDs.length>0&&expertCount>0;
  grid.hidden=!show;empty.hidden=show;
  monSet(root,'mapLabel',snap?(recent?'Latest reported window':'Last reported window')+' · '+(native?'up to '+monCount(snap.window_tokens)+' observed token rows / layer':monCount(snap.window_tokens)+' tokens'):'No live routing data');
  monSet(root,'mapAxis',show?'0 – '+(expertCount-1):'');
  let counts={gpu:[0,0],ram:[0,0],ssd:[0,0],unknown:[0,0]},active=0,max=0;
  for(const layer of observed.values())for(const e of layer.values()){const row=counts[e.location]||counts.unknown;row[0]++;if(e.activations>0){row[1]++;active++};max=Math.max(max,e.activations)}
  if(native)for(const [id,l] of sampled)counts.unknown[0]+=Math.max(0,l.expert_count-(observed.get(id)?.size||0));
  if(show){
    const width=Math.max(260,grid.clientWidth||400),height=Math.min(225,Math.max(80,layerIDs.length*6)),scale=Math.min(2,window.devicePixelRatio||1);
    const signature=JSON.stringify([layerIDs,expertCount,snap?.reported_at,width,height,document.documentElement.dataset.theme]);
    if(grid.dataset.signature!==signature){
      grid.dataset.signature=signature;grid.width=Math.ceil(width*scale);grid.height=Math.ceil(height*scale);grid.style.height=height+'px';
      const ctx=grid.getContext('2d');ctx.scale(scale,scale);
      const css=getComputedStyle(grid),unknown=css.getPropertyValue('--heat-unknown').trim(),zero=css.getPropertyValue('--heat-zero').trim();
      const dx=width/expertCount,dy=height/layerIDs.length;
      for(let row=0;row<layerIDs.length;row++)for(let id=0;id<expertCount;id++){
        let e=cell(layerIDs[row],id),n=e?.activations;
        ctx.fillStyle=n==null?unknown:n===0?zero:'hsl('+Math.round(204-164*Math.sqrt(n/Math.max(1,max)))+' 84% '+Math.round(44+12*n/Math.max(1,max))+'%)';
        ctx.fillRect(id*dx,row*dy,Math.max(.3,dx-Math.min(.7,dx*.15)),Math.max(.3,dy-Math.min(1,dy*.16)));
      }
      grid.onmousemove=event=>{const rect=grid.getBoundingClientRect(),id=Math.min(expertCount-1,Math.max(0,Math.floor((event.clientX-rect.left)/rect.width*expertCount))),row=Math.min(layerIDs.length-1,Math.max(0,Math.floor((event.clientY-rect.top)/rect.height*layerIDs.length))),layer=layerIDs[row],e=cell(layer,id);monSet(root,'cellTip','Layer '+layer+' · expert '+id+' · '+(e?monCount(e.activations)+' activations · '+e.location+(sampled.has(layer)?' · '+sampled.get(layer).sample_tokens+' observed token rows':''):'not reported'))};
      grid.onmouseleave=()=>monSet(root,'cellTip','Hover a cell for layer, expert and memory location.');
    }
  }else{monSet(root,'mapEmpty',meta.architecture?'No routed expert layer geometry reported for this file.':'Load or select a GGUF model to inspect expert geometry.')}
  const rows=[['VRAM','gpu'],['System RAM','ram'],['SSD','ssd'],['Unknown','unknown']].map(([name,k])=>'<tr><td>'+name+'</td><td>'+(snap&&(!native||k==='unknown')?monCount(counts[k][0]):'—')+'</td><td>'+(snap&&(!native||k==='unknown')?monCount(counts[k][1]):'—')+'</td></tr>').join('');
  const loc=root.querySelector('[data-mon="locations"]');if(loc.innerHTML!==rows)loc.innerHTML=rows;
  const cache=Object.entries(m.cache_reports||{}),reports=root.querySelector('[data-mon="reports"]');
  const reportHtml=cache.length?'<strong>Engine cache reports</strong>'+cache.map(([name,v])=>'<div class="cache-report"><div><b>'+monEsc(name)+'</b><small>'+monStamp(v.reported_at)+'</small></div><div>'+v.hit_rate.toFixed(1)+'% hits · '+monCount(v.hits)+' hits / '+monCount(v.misses)+' misses</div><small>'+monCount(v.cpu_misses)+' CPU misses · '+v.uploaded_mib.toFixed(2)+' MiB uploaded</small></div>').join(''):'<div class="cache-report"><strong>Cache hit / miss rate</strong><small>Not reported by the active backend.</small></div>';
  if(reports.innerHTML!==reportHtml)reports.innerHTML=reportHtml;
  monSet(root,'moeNote',snap&&native?'Active expert-layer pairs: '+monCount(active)+' across '+monCount(sampled.size)+' observed layers. Per-layer rolling windows are not synchronized across slots. Routing trace supplies no VRAM/RAM/SSD placement. Gray = unsampled; zero = not selected in the observed window. Last data '+monStamp(snap.reported_at)+'.':snap?'Reported expert-layer pairs: '+monCount(active)+' active in the last window. Location is the engine-reported tier, not a count of every physical copy. Missing cells remain unknown. Snapshot '+monStamp(snap.reported_at)+'.':'Architecture counts are static GGUF metadata; cache budget is from startup logs. Routing needs a supported native trace or instrumented log events. Placement needs explicit backend residency data. Gray cells are unknown, not inactive.');
}
function renderLiveMonitor(root,state){
  if(!root)return;let entry=monitorRoots.get(root);if(!entry){entry={};monitorRoots.set(root,entry);monitorShell(root)}entry.state=state;
  const mode=monitorMode;
  if(entry.mode!==mode){entry.mode=mode;root.querySelector('.monitor-content').innerHTML=mode==='flow'?flowTemplate():moeTemplate();root.querySelectorAll('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)))}
  monSet(root,'status',mode==='flow'?(monFresh(state.telemetry)?'Updated '+monStamp(state.telemetry.time):'Telemetry unavailable'):(state.managed?'Managed backend · expert observations':state.moe?.last_run?'Last managed run · historical report':state.upstream?.status==='ready'?'External backend · expert data unavailable':'Selected file · no managed expert observations'));
  if(mode==='flow')updateFlow(root,state);else renderMoE(root,state)
}
