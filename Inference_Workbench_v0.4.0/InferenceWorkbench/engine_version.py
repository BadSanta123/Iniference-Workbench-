"""Read-only llama.cpp build identification and stable/development release checks.

llama.cpp publishes stable vX.Y.Z releases and bNNNN development builds.
Compare like with like; never treat a semantic version as a commit count.
"""
import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

RELEASE_API='https://api.github.com/repos/ggml-org/llama.cpp/releases/latest'
DEVELOPMENT_API='https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=20'
RELEASES='https://github.com/ggml-org/llama.cpp/releases'
INTERVAL=900
MAX_RESPONSE=8*1024*1024


def _numeric(n, commit=''):
    commit=commit or ''
    return {'number':int(n),'commit':commit,'label':'b'+str(n)+(' · '+commit if commit else '')}


def parse_build(text):
    if not isinstance(text,str): return None
    # Current CLI: version: 1.2.0-dev (build 13539, commit cd2112d)
    # Stable CLI: version: 1.2.0 (build ..., commit ...)
    sem=re.search(r'\bversion\s*:\s*v?(\d+\.\d+\.\d+)(-[a-z0-9.-]+)?(?![\w.-])',text,re.I)
    if not sem:
        sem=re.fullmatch(r'v(\d+\.\d+\.\d+)(-[a-z0-9.-]+)?',text.strip(),re.I)
    if sem:
        extra=re.search(r'\bbuild\s*:?\s*(\d+)\s*,\s*commit\s*[:=]?\s*`?([0-9a-f]{4,40})',text,re.I)
        if sem[2]:
            # A dev/prerelease version is not the stable version.
            if extra: return _numeric(extra[1],extra[2])
            return {'label':'v'+sem[1]+sem[2],'commit':''}
        result={'semver':[int(x) for x in sem[1].split('.')],'label':'v'+sem[1],'commit':extra[2] if extra else ''}
        if extra: result['number']=int(extra[1])
        return result
    # Legacy CLI and /props strings.
    m=re.search(r'\b(?:version|build)\s*:\s*(\d+)\b(?![.])\s*(?:\(([0-9a-f]{4,40})\))?',text,re.I)
    if not m: m=re.search(r'\bb(\d+)(?:-([0-9a-f]{4,40}))?\b',text,re.I)
    if not m: return None
    return _numeric(m[1],m[2])


def probe(path):
    if not path or not Path(path).is_file(): return {'error':'Select an existing llama-server executable.'}
    try:
        r=subprocess.run([path,'--version'],cwd=str(Path(path).resolve().parent),capture_output=True,text=True,
                         encoding='utf-8',errors='replace',timeout=8,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        b=parse_build(r.stdout+'\n'+r.stderr)
        return b or {'error':'Executable did not report a recognized version or build number.'}
    except (OSError,subprocess.TimeoutExpired) as e: return {'error':str(e)}


def external_build(props):
    b=props.get('build_info') if isinstance(props,dict) else None
    if isinstance(b,str): return parse_build(b)
    if isinstance(b,dict):
        n=b.get('build_number')
        ver=b.get('version')
        commit=b.get('commit','')
        commit=commit if isinstance(commit,str) and re.fullmatch(r'[0-9a-f]{4,40}',commit,re.I) else ''
        if isinstance(ver,str):
            text='version: '+ver
            if type(n) is int and n>=0: text+=f' (build {n}, commit {commit or "unknown"})'
            result=parse_build(text)
            if result and ('semver' in result or 'number' in result): return result
        if type(n) is int and n>=0: return _numeric(n,commit)
    return None


def _json(url):
    req=urllib.request.Request(url,headers={'User-Agent':'Inference-Workbench/0.4.0-update-hotfix','Accept':'application/vnd.github+json'})
    with urllib.request.urlopen(req,timeout=8) as r:
        raw=r.read(MAX_RESPONSE+1)
    if len(raw)>MAX_RESPONSE: raise ValueError('GitHub response too large')
    return json.loads(raw)


def _release(tag):
    if not isinstance(tag,str): return None
    m=re.fullmatch(r'b(\d+)',tag)
    if m: return {'number':int(m[1]),'label':tag,'url':RELEASES+'/tag/'+tag}
    m=re.fullmatch(r'v(\d+)\.(\d+)\.(\d+)',tag)
    if m: return {'semver':[int(x) for x in m.groups()],'label':tag,'url':RELEASES+'/tag/'+tag}
    return None


def latest_release():
    """Fetch latest stable plus recent published development builds independently.

    A partial result remains usable; alert only on a comparable version.
    """
    stable=development=None
    errors={}
    try:
        data=_json(RELEASE_API)
        if not isinstance(data,dict) or data.get('draft') or data.get('prerelease'):
            raise ValueError('No published stable release returned')
        stable=_release(data.get('tag_name'))
        if not stable: raise ValueError('Unrecognized stable release tag')
    except Exception as exc:
        errors['stable']=str(exc)[:180]
    try:
        releases=_json(DEVELOPMENT_API)
        if not isinstance(releases,list): raise ValueError('Unexpected release listing')
        found=[]
        for entry in releases:
            if not isinstance(entry,dict) or entry.get('draft'): continue
            release=_release(entry.get('tag_name'))
            if release and 'number' in release: found.append(release)
        if found: development=max(found,key=lambda r:r['number'])
        elif stable and 'number' in stable: development=stable
        else: errors['development']='No development build found in the recent release list'
    except Exception as exc:
        errors['development']=str(exc)[:180]
        if stable and 'number' in stable: development=stable
    if not stable and not development:
        raise ValueError('Release checks failed: '+'; '.join(errors.values()))
    return {'stable':stable or {},'development':development or {},'errors':errors,'checked_at':time.time()}


def describe(build,source,latest,error=''):
    """Adapt the two release channels to the existing v0.4 dashboard contract."""
    build=build or {}
    latest=latest or {}
    # Backward compatibility with the previous single-release state/test fixtures.
    if 'stable' in latest or 'development' in latest:
        stable=latest.get('stable') or {}
        dev=latest.get('development') or {}
        if 'semver' in build:
            chosen=stable
            if not chosen: source+=' · stable check unavailable'
        elif 'number' in build:
            chosen=dev
            if stable and stable.get('label')!=dev.get('label'):
                source+=' · stable '+stable['label']
            if not chosen:
                source+=' · development check unavailable'
                chosen=stable
        else:
            chosen=stable or dev
        release_errors=latest.get('errors',{})
    else:
        chosen=latest
        stable=latest if 'semver' in latest else {}
        dev=latest if 'number' in latest else {}
        release_errors={}
    out={'build':build,'source':source,'latest':chosen or {},'stable':stable,'development':dev,
         'release_error':error,'release_errors':release_errors,'release_url':RELEASES}
    # Prefer semantic-version comparison for builds explicitly identified as stable.
    if 'semver' in build and 'semver' in chosen:
        local,remote=tuple(build['semver']),tuple(chosen['semver'])
    elif 'semver' not in build and 'number' in build and 'number' in chosen and 'semver' not in chosen:
        local,remote=build['number'],chosen['number']
    else:
        out['comparison']='unknown'
        return out
    out['comparison']='update' if remote>local else 'current' if remote==local else 'ahead'
    return out
