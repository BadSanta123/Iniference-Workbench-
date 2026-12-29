"""Cancelable local GGUF catalog. Files are read-only; only the index is written."""
import hashlib
import json
import os
import re
import stat
import threading
from pathlib import Path

CHUNK = 4 * 1024 * 1024
SAMPLE = 64 * 1024

class ScanCancelled(Exception):
    pass

def path_key(path):
    return os.path.normcase(os.path.abspath(os.path.expanduser(str(path))))

def fixed_drives():
    if os.name != 'nt':
        raise ValueError('PC-wide drive discovery is supported on Windows. Use Scan folder on this platform.')
    import ctypes
    kernel = ctypes.windll.kernel32
    mask = kernel.GetLogicalDrives()
    roots = [f'{chr(65+i)}:\\' for i in range(26) if mask & (1<<i)]
    return [root for root in roots if kernel.GetDriveTypeW(ctypes.c_wchar_p(root)) == 3]

def known_roots(configured='', home=None, env=None):
    """Candidate stores only; missing paths are reported, never created."""
    home=Path(home or Path.home())
    env=os.environ if env is None else env
    local=Path(env.get('LOCALAPPDATA') or home/'AppData'/'Local')
    app=Path(env.get('APPDATA') or home/'AppData'/'Roaming')
    cache=Path(env.get('XDG_CACHE_HOME') or home/'.cache')
    hf=Path(env.get('HF_HOME') or cache/'huggingface')
    # Read only the documented local storage path, never return or log other
    # configuration values (the file can contain API keys).
    magnitude_custom=None
    try:
        config_file=home/'.magnitude'/'config.json'
        if config_file.stat().st_size<=2*1024*1024:
            raw=json.loads(config_file.read_text(encoding='utf-8')).get('modelsDirectory')
            if isinstance(raw,str) and Path(raw).is_absolute(): magnitude_custom=raw
    except (OSError,ValueError,AttributeError): pass
    items=[('Configured folder',configured),('Magnitude (custom storage)',magnitude_custom),('Magnitude',home/'.magnitude'/'models'),
           ('Magnitude',env.get('MAGNITUDE_MODELS')),('LM Studio',home/'.lmstudio'/'models'),
           ('Hugging Face',env.get('HF_HUB_CACHE') or env.get('HUGGINGFACE_HUB_CACHE') or hf/'hub'),
           ('Ollama',env.get('OLLAMA_MODELS') or home/'.ollama'/'models'),
           ('llama.cpp',env.get('LLAMA_CACHE') or (local/'llama.cpp' if os.name=='nt' else cache/'llama.cpp')),
           ('GPT4All',local/'nomic.ai'/'GPT4All'),('GPT4All',home/'.local'/'share'/'nomic.ai'/'GPT4All'),
           ('Jan (candidate)',app/'Jan'/'data'/'models'),('Jan (candidate)',home/'.jan'/'models')]
    seen=set(); out=[]
    for name,raw in items:
        if not raw: continue
        path=path_key(raw)
        if path in seen: continue
        seen.add(path)
        out.append({'name':name,'path':path,'exists':Path(path).is_dir()})
    return out

def is_gguf(path):
    try:
        with open(path,'rb') as f: return f.read(4)==b'GGUF'
    except OSError: return False

def blob_candidate(path):
    p=Path(path)
    return p.parent.name.lower()=='blobs' and bool(re.fullmatch(r'(?:sha256[-:])?[a-fA-F0-9]{40,64}',p.name))

def usable_path(path):
    return str(path).lower().endswith('.gguf') or (blob_candidate(path) and is_gguf(path))

def source_name(path):
    parts=[p.casefold() for p in Path(path).parts]
    if '.magnitude' in parts or 'magnitude' in parts: return 'Magnitude'
    if '.lmstudio' in parts: return 'LM Studio'
    if 'huggingface' in parts or any(p.startswith('models--') for p in parts): return 'Hugging Face'
    if '.ollama' in parts or (blob_candidate(path) and (Path(path).parent.parent/'manifests').is_dir()): return 'Ollama'
    if blob_candidate(path): return 'GGUF blob store'
    if 'gpt4all' in parts: return 'GPT4All'
    if 'llama.cpp' in parts: return 'llama.cpp'
    if 'jan' in parts or '.jan' in parts: return 'Jan'
    for root in known_roots():
        try:
            if os.path.commonpath([path_key(path),root['path']])==root['path']: return root['name']
        except ValueError: pass
    return 'Local folder'

def ollama_labels(path):
    """Map a GGUF blob to manifest tags where the manifest identifies a model layer."""
    p=Path(path)
    if not blob_candidate(path): return []
    manifests=p.parent.parent/'manifests'
    digest=p.name.replace('sha256-','sha256:')
    if not manifests.is_dir(): return []
    labels=[]
    try:
        for file in manifests.glob('*/*/*/*'):
            if len(labels)>=64: break
            try:
                if not file.is_file() or file.stat().st_size>1024*1024: continue
                data=json.loads(file.read_text(encoding='utf-8'))
                if any(x.get('digest')==digest and x.get('mediaType')=='application/vnd.ollama.image.model' for x in data.get('layers',[])):
                    labels.append('/'.join(file.relative_to(manifests).parts[:-1])+':'+file.name)
            except (ValueError, OSError, TypeError, AttributeError): continue
    except OSError: pass
    return sorted(labels)

def collect_files(root, cancel, progress):
    """Do not follow directory symlinks or Windows junctions/reparse points."""
    stack = [os.path.abspath(os.path.expanduser(str(root)))]
    while stack:
        if cancel.is_set(): raise ScanCancelled()
        folder = stack.pop()
        progress(dirs=1)
        try:
            with os.scandir(folder) as entries:
                for e in entries:
                    if cancel.is_set(): raise ScanCancelled()
                    if e.name.lower() in ('$recycle.bin', 'system volume information'): continue
                    try:
                        if e.is_symlink():
                            # Hugging Face snapshot files are often symlinks to content blobs.
                            # Never recurse into linked directories.
                            if e.name.lower().endswith('.gguf') and e.is_file() and is_gguf(e.path):
                                progress(found=1); yield (e.path,e.stat().st_size)
                            continue
                        if e.is_dir(follow_symlinks=False):
                            attr = getattr(e.stat(follow_symlinks=False), 'st_file_attributes', 0)
                            if not attr & getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024): stack.append(e.path)
                        elif usable_path(e.path) and e.is_file(follow_symlinks=False):
                            x=e.stat(follow_symlinks=False)
                            if getattr(x,'st_file_attributes',0) & getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024): continue
                            progress(found=1)
                            yield (e.path,x.st_size)
                    except OSError: progress(skipped=1)
        except OSError: progress(skipped=1)

def group_files(files):
    # Overlapping scan roots are deduplicated by normalized absolute file path.
    unique={path_key(p):(str(p),size) for p,size in files}
    groups={}; companions={}
    for path,size in sorted(unique.values()):
        p=Path(path); stem=p.stem
        folder=path_key(p.parent)
        if 'engram' in stem.lower(): companions.setdefault(folder,[]).append((path,size)); continue
        m=re.match(r'^(.*)-(\d{5})-of-(\d{5})$',stem)
        labels=ollama_labels(path)
        name=m[1] if m else (labels[0] if labels else stem)
        role='auxiliary' if re.search(r'(mmproj|draft|dspark|dflash|ngram)',stem,re.I) else 'model'
        key=(path_key(p.parent/name),int(m[3]) if m else 0)
        g=groups.setdefault(key,{'name':name,'path':path,'size':0,'shards':0,
            'expected':int(m[3]) if m else 1,'companion':'','companion_size':0,'companions':[],
            'source':source_name(path),'role':role,'aliases':labels,'_files':[]})
        g['size']+=size; g['shards']+=1; g['_files'].append((path,size))
        if m and m[2]=='00001': g['path']=path
    core_counts={}
    for g in groups.values():
        if g['role']=='model':
            folder=path_key(Path(g['path']).parent); core_counts[folder]=core_counts.get(folder,0)+1
    for g in groups.values():
        sides=companions.get(path_key(Path(g['path']).parent),[])
        if len(sides)==1 and g['role']=='model' and core_counts.get(path_key(Path(g['path']).parent))==1: g['companion'],g['companion_size']=sides[0]
        g['companions']=[p for p,s in sides]
        g['_sides']=sides
        g['_files'].sort()
    return sorted(groups.values(),key=lambda g:(g['name'].casefold(),g['path'].casefold()))

def public_group(g):
    return {k:v for k,v in g.items() if not k.startswith('_')}

def browse_folder(root):
    if not Path(root).expanduser().is_dir(): return []
    return [public_group(g) for g in group_files(collect_files(root,threading.Event(),lambda **_:None))]

def digest_file(path,size,cancel,progress,full):
    if cancel.is_set(): raise ScanCancelled()
    h=hashlib.sha256()
    with open(path,'rb') as f:
        before=os.fstat(f.fileno())
        if before.st_size!=size: raise OSError('File changed during scan')
        if full:
            while True:
                if cancel.is_set(): raise ScanCancelled()
                b=f.read(CHUNK)
                if not b: break
                h.update(b); progress(verified_bytes=len(b))
        else:
            for offset in sorted({0,max(0,size//2-SAMPLE//2),max(0,size-SAMPLE)}):
                if cancel.is_set(): raise ScanCancelled()
                f.seek(offset); h.update(f.read(min(size,SAMPLE)))
        after=os.fstat(f.fileno())
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
            raise OSError('File changed during scan')
    return h.hexdigest()

def deduplicate(groups,cancel,progress,prefer_root=''):
    """Only collapse byte-identical complete model packages. Names/sizes alone
    never prove identity. Confirm sample matches by full SHA-256."""
    candidates={}; out=[]
    for g in groups:
        if cancel.is_set(): raise ScanCancelled()
        # Preserve incomplete/ambiguous packages; do not merge mismatched sidecars.
        if g['shards']!=g['expected'] or len(g['_sides'])>1:
            out.append(public_group(g)); continue
        signature=(g.get('role','model'),tuple(s for _,s in g['_files']),tuple(s for _,s in g['_sides']))
        candidates.setdefault(signature,[]).append(g)
    root=path_key(prefer_root) if prefer_root else ''
    def preferred(g):
        p=path_key(g['path'])
        try: in_root=bool(root) and os.path.commonpath([p,root])==root
        except ValueError: in_root=False
        return (not in_root,blob_candidate(p),p)
    digest_cache={}
    def hashes(g,full):
        # Sidecar is included as a separate role, so core/Engram cannot be confused.
        result=[]
        for p,s in g['_files']+g['_sides']:
            st=os.stat(p)
            if st.st_size!=s: raise OSError('File changed during scan')
            key=(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,full) if st.st_ino else (path_key(p),st.st_size,st.st_mtime_ns,full)
            if key not in digest_cache: digest_cache[key]=digest_file(p,s,cancel,progress,full)
            result.append(digest_cache[key])
        return tuple(result)
    for batch in candidates.values():
        if cancel.is_set(): raise ScanCancelled()
        if len(batch)==1: out.append(public_group(batch[0])); continue
        samples={}
        for g in batch:
            try: samples.setdefault(hashes(g,False),[]).append(g)
            except OSError: progress(skipped=1); out.append(public_group(g))
        for matches in samples.values():
            if len(matches)==1: out.append(public_group(matches[0])); continue
            exact={}
            for g in matches:
                if cancel.is_set(): raise ScanCancelled()
                try: exact.setdefault(hashes(g,True),[]).append(g)
                except OSError: progress(skipped=1); out.append(public_group(g))
            for duplicates in exact.values():
                duplicates.sort(key=preferred)
                canonical=public_group(duplicates[0])
                if len(duplicates)>1:
                    canonical['locations']=[public_group(g) for g in duplicates]
                    progress(duplicates=len(duplicates)-1)
                out.append(canonical)
    return sorted(out,key=lambda g:(g['name'].casefold(),g['path'].casefold()))

class Catalog:
    def __init__(self,path):
        self.path=Path(path); self.lock=threading.RLock()
        self.cancel=threading.Event(); self.data={'files':[],'models':[]}
        self.report={'phase':'idle','dirs':0,'found':0,'skipped':0,'duplicates':0,'verified_bytes':0,'has_index':False}
        try:
            stored=json.loads(self.path.read_text(encoding='utf-8'))
            if stored.get('version')!=1 or not isinstance(stored.get('models'),list) or not isinstance(stored.get('files'),list):
                raise ValueError('Invalid model catalog')
            self.data=stored; self.report.update(phase='complete',has_index=True,models=len(stored['models']))
        except FileNotFoundError: pass
        except (OSError,ValueError,TypeError,AttributeError) as e:
            self.report.update(phase='error',error=f'Could not read saved catalog: {e}')
    def status(self):
        with self.lock: return dict(self.report)
    def models(self):
        with self.lock: return list(self.data['models'])
    def start(self,scope,root):
        with self.lock:
            if self.report['phase'] in ('searching','verifying'): raise ValueError('A model scan is already running.')
            if scope=='pc': roots=fixed_drives()+[r['path'] for r in known_roots(root) if r['exists']]
            elif scope=='apps': roots=[r['path'] for r in known_roots(root) if r['exists']]
            elif scope=='folder':
                if not str(root).strip() or not Path(root).expanduser().is_dir(): raise ValueError('Choose an existing folder first.')
                roots=[str(Path(root).expanduser().resolve())]
            else: raise ValueError('Choose app, PC or folder scan.')
            if not roots: raise ValueError('No accessible model folders were detected. Add a custom folder or scan your PC.')
            self.cancel=threading.Event()
            self.report={'phase':'searching','scope':scope,'roots':roots,'dirs':0,'found':0,
                         'skipped':0,'duplicates':0,'verified_bytes':0,'has_index':self.report.get('has_index',False)}
            threading.Thread(target=self._run,args=(roots,root,self.cancel),daemon=True).start()
            return self.status()
    def stop(self):
        self.cancel.set()
    def _run(self,roots,preferred,cancel):
        def progress(**increments):
            with self.lock:
                for key,value in increments.items(): self.report[key]=self.report.get(key,0)+value
        try:
            with self.lock: old=list(self.data['files'])
            unique={}
            # Keep previously discovered accessible locations from other scans.
            for path,_ in old:
                if cancel.is_set(): raise ScanCancelled()
                try:
                    if Path(path).is_file() and usable_path(path): unique[path_key(path)]=(path,Path(path).stat().st_size)
                except OSError: progress(skipped=1)
            for root in roots:
                with self.lock: self.report['current_root']=root
                for p,s in collect_files(root,cancel,progress): unique[path_key(p)]=(p,s)
            with self.lock: self.report['phase']='verifying'
            models=deduplicate(group_files(unique.values()),cancel,progress,preferred)
            if cancel.is_set(): raise ScanCancelled()
            data={'version':1,'files':list(unique.values()),'models':models}
            with self.lock:
                if cancel.is_set(): raise ScanCancelled()
                tmp=self.path.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(self.path)
                self.data=data
                self.report.update(phase='complete',has_index=True,models=len(models))
        except ScanCancelled:
            with self.lock: self.report['phase']='cancelled'
        except Exception as e:
            with self.lock: self.report.update(phase='error',error=str(e))
