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
                        if e.is_symlink(): continue
                        if e.is_dir(follow_symlinks=False):
                            attr = getattr(e.stat(follow_symlinks=False), 'st_file_attributes', 0)
                            if not attr & getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024): stack.append(e.path)
                        elif e.name.lower().endswith('.gguf') and e.is_file(follow_symlinks=False):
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
        if re.search(r'(mmproj|\bmtp\b|draft|dspark)',stem,re.I): continue
        m=re.match(r'^(.*)-(\d{5})-of-(\d{5})$',stem)
        name=m[1] if m else stem
        key=(path_key(p.parent/name),int(m[3]) if m else 0)
        g=groups.setdefault(key,{'name':name,'path':path,'size':0,'shards':0,
            'expected':int(m[3]) if m else 1,'companion':'','companion_size':0,'companions':[],
            '_files':[]})
        g['size']+=size; g['shards']+=1; g['_files'].append((path,size))
        if m and m[2]=='00001': g['path']=path
    for g in groups.values():
        sides=companions.get(path_key(Path(g['path']).parent),[])
        if len(sides)==1: g['companion'],g['companion_size']=sides[0]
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
        signature=(tuple(s for _,s in g['_files']),tuple(s for _,s in g['_sides']))
        candidates.setdefault(signature,[]).append(g)
    root=path_key(prefer_root) if prefer_root else ''
    def preferred(g):
        p=path_key(g['path'])
        try: in_root=bool(root) and os.path.commonpath([p,root])==root
        except ValueError: in_root=False
        return (not in_root,p)
    def hashes(g,full):
        # Sidecar is included as a separate role, so core/Engram cannot be confused.
        return tuple(digest_file(p,s,cancel,progress,full) for p,s in g['_files']+g['_sides'])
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
            if scope=='pc': roots=fixed_drives()
            elif scope=='folder':
                if not str(root).strip() or not Path(root).expanduser().is_dir(): raise ValueError('Choose an existing folder first.')
                roots=[str(Path(root).expanduser().resolve())]
            else: raise ValueError('Choose PC or folder scan.')
            if not roots: raise ValueError('No accessible fixed drives were detected.')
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
                    if Path(path).is_file(): unique[path_key(path)]=(path,Path(path).stat().st_size)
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
