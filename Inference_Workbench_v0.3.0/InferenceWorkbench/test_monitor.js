// Dependency-free frontend logic tests; no browser or GPU is needed.
// Run with Node.js: node test_monitor.js
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const ctx=vm.createContext({console,localStorage:{getItem:()=>null},window:{devicePixelRatio:1},document:{documentElement:{dataset:{theme:'dark'}}},getComputedStyle:()=>({getPropertyValue:()=> '#8899aa'})});
vm.runInContext(fs.readFileSync(__dirname+'/web/monitor.js','utf8'),ctx);
const makeRoot=()=>{const nodes=new Map();
 return {querySelector(selector){if(!nodes.has(selector))nodes.set(selector,{textContent:'',innerHTML:'',hidden:false,style:{},dataset:{},clientWidth:400,classList:{toggle(){}},getContext:()=>({scale(){},fillRect(){}})});return nodes.get(selector)}};
};
const n=(r,k)=>r.querySelector('[data-mon="'+k+'"]');
const flow=makeRoot();ctx.updateFlow(flow,{});assert.equal(n(flow,'rx').textContent,'—');assert.equal(n(flow,'read').textContent,'—');
ctx.updateFlow(flow,{telemetry:{time:Date.now()/1000,gpu:{pcie_rx:1430000000,pcie_tx:0},disk:{read:831100000,write:500000}}});
assert.equal(n(flow,'rx').textContent,'1.43 GB/s');assert.equal(n(flow,'read').textContent,'831.1 MB/s');assert.equal(n(flow,'tx').textContent,'0.0 MB/s');
ctx.updateFlow(flow,{telemetry:{time:Date.now()/1000-30,gpu:{pcie_rx:1430000000}}});assert.equal(n(flow,'rx').textContent,'—');
const root=makeRoot();
const metadata={expert_count:256,expert_used_count:8,expert_layers:[1,2,3]};
ctx.renderMoE(root,{moe:{metadata}});assert.equal(n(root,'mapLabel').textContent,'No live routing data');assert.match(n(root,'locations').innerHTML,/<td>—<\/td>/);
const snap={window_tokens:16,reported_at:Date.now()/1000,layers:[{layer:1,experts:[{id:2,activations:14,location:'gpu'},{id:3,activations:0,location:'ram'},{id:4,activations:3,location:'ssd'}]}]};
ctx.renderMoE(root,{managed:true,moe:{metadata,snapshot:snap,cache_reports:{'small batches':{hits:50,misses:20,cpu_misses:19,hit_rate:71.43,uploaded_mib:3,reported_at:Date.now()/1000}}}});
assert.match(n(root,'moeNote').textContent,/2 active/);assert.match(n(root,'reports').innerHTML,/71.4% hits/);
assert.match(n(root,'locations').innerHTML,/<td>VRAM<\/td><td>1<\/td><td>1<\/td>/);
ctx.renderMoE(root,{moe:{metadata,last_run:true,snapshot:snap}});assert.match(n(root,'mapLabel').textContent,/Last reported/);
console.log('Monitor logic checks passed');
