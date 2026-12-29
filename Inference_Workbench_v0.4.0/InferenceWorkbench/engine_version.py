"""Read-only llama.cpp build identification and stable-release checks."""
import json, re, subprocess, time, urllib.request
from pathlib import Path

RELEASE_API='https://api.github.com/repos/ggml-org/llama.cpp/releases/latest'
RELEASES='https://github.com/ggml-org/llama.cpp/releases'
INTERVAL=900

def parse_build(text):
    if not isinstance(text,str): return None
    m=re.search(r'\b(?:version|build)\s*:\s*(\d+)\s*(?:\(([0-9a-f]{4,40})\))?',text,re.I)
    if not m: m=re.search(r'\bb(\d+)(?:-([0-9a-f]{4,40}))?\b',text,re.I)
    if not m: return None
    return {'number':int(m[1]),'commit':m[2] or '','label':'b'+m[1]+(' · '+m[2] if m[2] else '')}

def probe(path):
    if not path or not Path(path).is_file(): return {'error':'Select an existing llama-server executable.'}
    try:
        r=subprocess.run([path,'--version'],cwd=str(Path(path).resolve().parent),capture_output=True,text=True,
                         encoding='utf-8',errors='replace',timeout=8,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        b=parse_build(r.stdout+'\n'+r.stderr)
        return b or {'error':'Executable did not report a recognized build number.'}
    except (OSError,subprocess.TimeoutExpired) as e: return {'error':str(e)}

def external_build(props):
    b=props.get('build_info') if isinstance(props,dict) else None
    if isinstance(b,str): return parse_build(b)
    if isinstance(b,dict):
        n=b.get('build_number')
        if type(n) is int and n>=0:
            return parse_build('build: '+str(n)+' ('+str(b.get('commit',''))+')')
    return None

def latest_release():
    req=urllib.request.Request(RELEASE_API,headers={'User-Agent':'Inference-Workbench/0.4.0','Accept':'application/vnd.github+json'})
    with urllib.request.urlopen(req,timeout=8) as r:
        data=json.loads(r.read(1024*1024))
    tag=data.get('tag_name','')
    m=re.fullmatch(r'b(\d+)',tag)
    if not m: raise ValueError('Latest stable release uses an unrecognized tag')
    return {'number':int(m[1]),'label':tag,'url':RELEASES,'checked_at':time.time()}

def describe(build,source,latest,error=''):
    out={'build':build or {},'source':source,'latest':latest or {},'release_error':error,'release_url':RELEASES}
    if build and 'number' in build and latest and 'number' in latest:
        out['comparison']='update' if latest['number']>build['number'] else 'current' if latest['number']==build['number'] else 'ahead'
    else: out['comparison']='unknown'
    return out
