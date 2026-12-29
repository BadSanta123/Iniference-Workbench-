"""Evidence-only MoE telemetry. No expert activation/residency inference."""
import json
import math
import re
import time

MAX_LAYERS=256
MAX_EXPERTS=2048
CACHE_RE=re.compile(r'llama_moe_cache:\s*([^:\n]{1,80}):\s*hits\s*=\s*(\d+),\s*misses\s*=\s*(\d+)\s*\((\d+) on the CPU\),\s*hit rate\s*=\s*([\d.]+)%,\s*uploaded\s*=\s*([\d.]+) MiB')
PREFIX='WORKBENCH_MOE_V1 '

def architecture(info):
    meta=info.get('metadata',{})
    arch=meta.get('general.architecture')
    def number(key):
        v=meta.get(f'{arch}.{key}')
        return v if type(v) is int and v>=0 else None
    return {'architecture':arch,'expert_count':number('expert_count'),
            'expert_used_count':number('expert_used_count'),'block_count':number('block_count'),
            'expert_layers':info.get('expert_layers',[]),'source':'GGUF header (selected file)'}

def _integer(x,lo=0,hi=2**53-1):
    return type(x) is int and lo<=x<=hi

def snapshot(raw):
    """Validate an opt-in backend log event. Counts are for the reported window.
    Unknown/omitted expert entries stay unknown, not zero.
    """
    if len(raw)>4_000_000: raise ValueError('MoE event too large')
    data=json.loads(raw)
    if not isinstance(data,dict): raise ValueError('Invalid MoE snapshot')
    window=data.get('window_tokens')
    if not _integer(window,1): raise ValueError('Missing token window')
    layers=data.get('layers')
    if not isinstance(layers,list) or len(layers)>MAX_LAYERS: raise ValueError('Invalid MoE layers')
    seen=set(); result=[]
    for layer in layers:
        idx=layer['layer']; experts=layer['experts']
        if not _integer(idx,0,MAX_LAYERS-1) or idx in seen or not isinstance(experts,list) or len(experts)>MAX_EXPERTS:
            raise ValueError('Invalid MoE layer')
        seen.add(idx); ids=set(); cells=[]
        for e in experts:
            eid=e['id']; count=e.get('activations'); location=e.get('location','unknown')
            if not _integer(eid,0,MAX_EXPERTS-1) or eid in ids or not _integer(count) or location not in ('gpu','ram','ssd','unknown'):
                raise ValueError('Invalid expert')
            ids.add(eid); cells.append({'id':eid,'activations':count,'location':location})
        result.append({'layer':idx,'experts':cells})
    return {'source':'WORKBENCH_MOE_V1','window_tokens':window,'layers':result,'reported_at':time.time()}

def parse_line(line, target):
    """Collect verified aggregate log summaries and optional instrumented snapshots."""
    match=CACHE_RE.search(line)
    if match:
        scope,hits,misses,cpu,rate,uploaded=match.groups()
        rate=float(rate);uploaded=float(uploaded)
        if int(cpu)<=int(misses) and 0<=rate<=100 and math.isfinite(uploaded):
            summaries=target.setdefault('cache_reports',{})
            if len(summaries)<32 or scope in summaries:
                summaries[scope]={'hits':int(hits),'misses':int(misses),'cpu_misses':int(cpu),
                                  'hit_rate':rate,'uploaded_mib':uploaded,'reported_at':time.time()}
    if PREFIX in line:
        try: target['snapshot']=snapshot(line.split(PREFIX,1)[1].strip())
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError): pass
