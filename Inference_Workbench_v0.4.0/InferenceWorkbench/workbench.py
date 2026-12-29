"""Inference Workbench: local Windows-first llama.cpp dashboard."""
import json, os, re, subprocess, sys, threading, time, tempfile, urllib.request, urllib.error, webbrowser, mimetypes, shutil, uuid
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from collections import deque
from urllib.parse import urlsplit
from gguf import inspect
from moe_telemetry import architecture, parse_line as parse_moe_line
from model_discovery import Catalog, browse_folder, known_roots, usable_path, blob_candidate
from moe_trace import TraceReader
import engine_version as versions
try: import psutil
except ImportError: psutil=None
try: import pynvml
except ImportError: pynvml=None

BASE=Path(__file__).resolve().parent
PORT=int(os.environ.get('WORKBENCH_PORT','8091'))
DEFAULT_ROOT=str(Path.home()/'.lmstudio'/'models')
DEEP_DIR=str(Path.home()/'.lmstudio'/'models'/'Cloudromm Deepseek V4_1_1214'/'Deepseek V4.1 Flash 1214')
DEFAULT={
 'engine':str(Path.home()/'Desktop'/'AI Engines'/'Lama'/'llama-b13731-bin-win-cuda-12.4-x64'/'llama-server.exe'),
 'root':DEFAULT_ROOT,'model':str(Path(DEEP_DIR)/'DeepSeek-V4.1-Flash-1214-Cloudroom-128G-IQ1_S.gguf'),
 'shard':str(Path(DEEP_DIR)/'engram-DeepSeek-V4.1-Flash-1214-IQ4_NL.gguf'),
 'backend_port':8080,'context':4096,'ngl':99,'threads':8,'batch_threads':16,'batch':1024,'ubatch':128,
 'parallel':1,'flash':'on','lazy':True,'mmap':'auto','cpu_experts':True,'cache_fit':True,'cache_mib':0,'cpu_share':0.5,
 'reasoning_budget':512,'preserve':False,'temperature':0.7,'top_k':40,'top_p':0.95,'min_p':0.05,
 'moe_trace':False, 'profile_id':'', 'repeat_penalty':1.15,'repeat_last_n':256,'max_tokens':2048,'seed':-1,'reasoning':'auto','spec':'none','gpu_margin':1024,
}
CONFIG=BASE/'settings.json'
PROFILES=BASE/'profiles'
CATALOG=Catalog(BASE/'model_catalog.json')
# Machine-wide paths and ports stay shared; include the model & companion
# as part of each independently named snapshot.
PROFILE_KEYS=tuple(k for k in DEFAULT if k not in ('engine','root','backend_port','profile_id'))
LOCK=threading.RLock()
cfg=DEFAULT.copy()
try:
    cfg.update({k:v for k,v in json.loads(CONFIG.read_text()).items() if k in DEFAULT})
except (OSError,ValueError): pass
process=None; run_profile=''; logs=deque(maxlen=600); run_config=None; timing={}; allocation={}; moe={}; moe_metadata={}; telemetry={}; upstream={}; inventory_cache={}
STOP=threading.Event()
trace_reader=None; trace_report={'status':'disabled'}
running_build=None; configured_build={}; version_key=None; latest_build={}; release_error=''
UPDATE_CHECK=threading.Event()
NO_WINDOW=getattr(subprocess,'CREATE_NO_WINDOW',0)
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))

def config_snapshot():
    with LOCK: return dict(cfg)
def local_url(path,port=None):
    return 'http://127.0.0.1:'+str(port or config_snapshot()['backend_port'])+path
def request_local(path, data=None, timeout=2, port=None):
    req=urllib.request.Request(local_url(path,port),data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json'})
    return opener.open(req,timeout=timeout)
def get_json(path,port=None):
    with request_local(path,port=port) as r: return json.load(r)
def parse_cfg(data):
    out=config_snapshot()
    for k,v in data.items():
        if k not in DEFAULT: continue
        d=DEFAULT[k]
        if type(d)==bool:
            if not isinstance(v,bool): raise ValueError(k+' must be true or false')
        elif type(d)==int:
            v=int(v)
        elif type(d)==float:
            v=float(v)
            if not __import__('math').isfinite(v): raise ValueError(k+' must be finite')
        else: v=str(v)
        out[k]=v
    ranges={'backend_port':(1024,65535),'context':(512,1048576),'ngl':(0,999),'threads':(1,256),'batch_threads':(1,256),'batch':(1,65536),'ubatch':(1,65536),'parallel':(1,16),'cache_mib':(0,1048576),'cpu_share':(0,1),'reasoning_budget':(-1,1000000),'temperature':(0,2),'top_k':(0,1000),'top_p':(0,1),'min_p':(0,1),'repeat_penalty':(1,2),'repeat_last_n':(-1,1048576),'max_tokens':(1,1048576),'seed':(-1,4294967295),'gpu_margin':(128,32768)}
    for k,(lo,hi) in ranges.items():
        if not lo<=out[k]<=hi: raise ValueError(f'{k}: use {lo}–{hi}')
    if out['backend_port']==PORT: raise ValueError('Backend port must differ from dashboard port')
    if out['ubatch']>out['batch']: raise ValueError('Micro-batch cannot exceed batch size')
    for k,allowed in [('mmap',('auto','mmap','none','mlock','mmap+mlock','dio')),('flash',('on','off','auto')),('reasoning',('on','off','auto')),('spec',('none','ngram-simple','ngram-mod','ngram-cache'))]:
        if out[k] not in allowed: raise ValueError(k+' is invalid')
    if out['profile_id'] and not re.fullmatch(r'[0-9a-f]{32}',out['profile_id']):
        raise ValueError('Invalid profile identifier')
    return out

def model_key(path):
    return os.path.normcase(os.path.abspath(os.path.expanduser(path.strip()))) if path.strip() else ''

def profile_path(pid):
    if not isinstance(pid,str) or not re.fullmatch(r'[0-9a-f]{32}',pid):
        raise ValueError('Invalid profile identifier')
    return PROFILES/(pid+'.json')

def profile_name(name):
    if not isinstance(name,str) or not name.strip() or len(name.strip())>100 or any(ord(c)<32 for c in name):
        raise ValueError('Enter a profile name (1–100 characters; no control characters).')
    return name.strip()

def read_profile(path):
    p=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(p,dict) or p.get('version')!=1 or profile_path(p.get('id'))!=path:
        raise ValueError('Invalid profile file')
    profile_name(p.get('name'))
    if not all(isinstance(p.get(k),str) for k in ('created','updated')): raise ValueError('Invalid profile timestamps')
    settings=p.get('settings')
    if not isinstance(settings,dict) or set(settings)-set(PROFILE_KEYS) or set(PROFILE_KEYS)-set(settings)-{'moe_trace'}:
        raise ValueError('Incomplete or unsupported profile settings')
    checked=parse_cfg({'moe_trace':False,**settings})
    if not checked['model'].strip() or not (checked['model'].lower().endswith('.gguf') or blob_candidate(checked['model'])):
        raise ValueError('Missing model path')
    p['settings']={k:checked[k] for k in PROFILE_KEYS}
    p['model_key']=model_key(checked['model'])
    return p

def list_profiles():
    profiles=[]; warnings=[]
    with LOCK:
        for path in sorted(PROFILES.glob('*.json')):
            try: profiles.append(read_profile(path))
            except (ValueError,TypeError,KeyError,OSError,OverflowError) as e:
                warnings.append(f'{path.name}: {e}')
        profiles.sort(key=lambda p:(p['name'].casefold(),p['id']))
    return {'profiles':profiles,'warnings':warnings}

def get_profile(pid):
    path=profile_path(pid)
    if not path.is_file(): raise ValueError('Profile no longer exists.')
    return read_profile(path)

def write_profile(p):
    path=profile_path(p['id'])
    PROFILES.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps({k:v for k,v in p.items() if k!='model_key'},indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    tmp.replace(path)
    return read_profile(path)

def check_profile_name(name,model,pid=None):
    for p in list_profiles()['profiles']:
        if p['id']!=pid and p['model_key']==model_key(model) and p['name'].casefold()==name.casefold():
            raise ValueError('A profile with that name already exists for this model.')

def save_profile(data):
    name=profile_name(data.get('name'))
    raw=data.get('settings')
    if not isinstance(raw,dict) or not all(k in raw for k in PROFILE_KEYS):
        raise ValueError('A complete configuration is required.')
    c=parse_cfg(raw)
    if not c['model'].strip() or not usable_path(c['model']): raise ValueError('Choose a core GGUF model first.')
    pid=data.get('id')
    with LOCK:
        old=get_profile(pid) if pid is not None else None
        if old and old['model_key']!=model_key(c['model']): raise ValueError('Cannot overwrite a profile belonging to a different model.')
        check_profile_name(name,c['model'],pid)
        now=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
        return write_profile({'version':1,'id':pid if old else uuid.uuid4().hex,'name':name,
            'created':old['created'] if old else now,'updated':now,'settings':{k:c[k] for k in PROFILE_KEYS}})

def rename_profile(data):
    name=profile_name(data.get('name'))
    with LOCK:
        p=get_profile(data.get('id'))
        check_profile_name(name,p['settings']['model'],p['id'])
        p['name']=name; p['updated']=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
        return write_profile(p)

def delete_profile(pid):
    with LOCK:
        # Delete only an existing, valid profile, never a path supplied by the client.
        get_profile(pid)
        profile_path(pid).unlink()

def profile_label(c):
    if not c.get('profile_id'): return ''
    try: p=get_profile(c['profile_id'])
    except (OSError,ValueError,TypeError,KeyError): return ''
    if p['model_key']!=model_key(c['model']): return ''
    exact=all(p['settings'][k]==c[k] for k in PROFILE_KEYS)
    return p['name']+('' if exact else ' (modified)')

def save_config(data):
    global cfg
    c=parse_cfg(data)
    with LOCK:
        tmp=CONFIG.with_suffix('.tmp'); tmp.write_text(json.dumps(c,indent=2),encoding='utf-8'); tmp.replace(CONFIG); cfg=c
    return c
def command(c):
    a=[c['engine'],'-m',c['model'],'--host','127.0.0.1','--port',str(c['backend_port']),'-ngl',str(c['ngl']),'-c',str(c['context']),'-t',str(c['threads']),'-tb',str(c['batch_threads']),'-b',str(c['batch']),'-ub',str(c['ubatch']),'-np',str(c['parallel']),'-fa',c['flash'],'--metrics']
    if c['mmap']!='auto': a+=['--load-mode',c['mmap']]
    overrides=[]
    if c['shard']:
        a+=['--shard',c['shard']]
        if c['lazy']: a+=['--lazy-mode','on']; overrides.append(r'per_layer_token_embd\.weight=CPU')
    if c['cpu_experts']: overrides.append(r'([0-9]+\.)ffn_.*_exps\.=CPU')
    if overrides: a+=['-ot',','.join(overrides)]
    if c['cpu_experts']:
        if c['cache_fit']: a+=['--moe-cache-fit']
        elif c['cache_mib']: a+=['--moe-cache-mib',str(c['cache_mib'])]
        if c['cache_fit'] or c['cache_mib']: a+=['--moe-cache-cpu-share',str(c['cpu_share'])]
    a+=['--fit-target',str(c['gpu_margin'])]
    if c['reasoning_budget']!=-1: a+=['--reasoning-budget',str(c['reasoning_budget'])]
    if not c['preserve']: a+=['--no-reasoning-preserve']
    if c['reasoning']!='auto': a+=['--reasoning',c['reasoning']]
    if c['spec']!='none': a+=['--spec-type',c['spec']]
    return a

def parse_log(line):
    global running_build
    with LOCK:
        if re.search(r'\b(?:build|version)\s*:\s*\d+\s*\([0-9a-f]{4,40}\)',line,re.I) and not running_build:
            running_build=versions.parse_build(line) or running_build
        logs.append(line.rstrip())
        parse_moe_line(line,moe)
        match=re.search(r'n_gen\s*=\s*(\d+).*?\btg\s*=\s*([\d.]+).*?tg_3s\s*=\s*([\d.]+)',line)
        if match: timing.update(tokens=int(match[1]),generation=float(match[2]),recent=float(match[3]))
        match=re.search(r'(?<!prompt )\beval time\s*=\s*([\d.]+) ms /\s*(\d+) tokens.*?([\d.]+) tokens per second',line)
        if match: timing.update(tokens=int(match[2]),generation=float(match[3]),finished=True,duration_ms=float(match[1]))
        match=re.search(r'prompt eval time\s*=\s*([\d.]+) ms /\s*(\d+) tokens.*?([\d.]+) tokens per second',line)
        if match: timing.update(prompt_tokens=int(match[2]),prompt_rate=float(match[3]),prompt_ms=float(match[1]))
        match=re.search(r'--moe-cache-mib\s*:\s*(\d+)\s*\((\d+) free - (\d+) model - (\d+) context - (\d+) compute - (\d+) margin',line)
        if match: allocation.update(dict(zip(('expert_cache_mib','free_at_start_mib','model_mib','context_mib','compute_mib','margin_mib'),map(int,match.groups()))))
        match=re.search(r'pinned ([\d.]+) of ([\d.]+) MiB of mmap',line)
        if match: allocation.update(pinned_mib=float(match[1]),mapped_mib=float(match[2]))
        match=re.search(r'(\d+) MiB of weights in the CPU',line)
        if match: allocation['host_weights_mib']=int(match[1])
        if 'processing task,' in line: timing.clear(); timing['finished']=False
        if 'stop processing:' in line: timing['finished']=True
def collect_output(p):
    try:
        for line in p.stdout:
            with LOCK:
                if process is p: parse_log(line)
    finally:
        p.wait()
        with LOCK:
            if process is p: parse_log('[Workbench] Server exited: '+str(p.returncode))
def start_server(c):
    global process,run_config,run_profile,trace_reader,trace_report,running_build,upstream
    with LOCK:
        if process and process.poll() is None: raise ValueError('Stop the managed server before loading another model.')
        for k in ['engine','model']+(['shard'] if c['shard'] else []):
            if not Path(c[k]).is_file(): raise ValueError('File not found: '+c[k])
        if not usable_path(c['model']): raise ValueError('Choose a GGUF model.')
        if c['shard'] and Path(c['shard']).suffix.lower()!='.gguf': raise ValueError('Companion must be GGUF.')
        if c['model']==c['shard']: raise ValueError('Core and companion must differ.')
        import socket
        with socket.socket() as sock:
            if sock.connect_ex(('127.0.0.1',c['backend_port']))==0: raise ValueError('Backend port is in use. Connect to that server or stop it first.')
        args=command(c)
        logs.clear(); timing.clear(); allocation.clear(); moe.clear(); running_build=None; upstream={}
        run_config=c.copy(); run_profile=profile_label(c)
        # Per-run file, never append a new model's observations to an old trace.
        env=os.environ.copy()
        env.pop('LLAMA_MOE_CACHE_TRACE',None)
        old_reader=trace_reader
        trace_reader=None
        if old_reader:
            try: old_reader.path.unlink(missing_ok=True)
            except OSError: pass
        if c['moe_trace']:
            fd,path=tempfile.mkstemp(prefix='iw-moe-',suffix='.trace')
            os.close(fd)
            trace_reader=TraceReader(path)
            env['LLAMA_MOE_CACHE_TRACE']=path
            trace_report=trace_reader.report()
        else: trace_report={'status':'disabled'}
        try:
            process=subprocess.Popen(args,cwd=str(Path(c['engine']).parent),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',bufsize=1,creationflags=NO_WINDOW,env=env)
        except Exception:
            if trace_reader:
                try: trace_reader.path.unlink(missing_ok=True)
                except OSError: pass
            trace_reader=None; trace_report={'status':'error','error':'Engine launch failed'}
            raise
        if trace_reader: logs.append('[Workbench] Native MoE trace enabled: '+str(trace_reader.path))
        logs.append('[Workbench] Started llama-server PID '+str(process.pid))
        threading.Thread(target=collect_output,args=(process,),daemon=True).start()
def stop_server():
    with LOCK: p=process
    if p and p.poll() is None:
        p.terminate()
        try: p.wait(timeout=8)
        except subprocess.TimeoutExpired: p.kill(); p.wait()
    with LOCK: allocation.clear(); timing.clear()
def browse_models(root):
    return browse_folder(root)
def gpu_info():
    if pynvml:
        try:
            pynvml.nvmlInit(); h=pynvml.nvmlDeviceGetHandleByIndex(0)
            mem=pynvml.nvmlDeviceGetMemoryInfo(h); u=pynvml.nvmlDeviceGetUtilizationRates(h)
            name=pynvml.nvmlDeviceGetName(h)
            r={'name':name.decode() if isinstance(name,bytes) else name,'util':u.gpu,'memory_util':u.memory,'used':mem.used,'total':mem.total}
            for k,fn in [('temp',lambda:pynvml.nvmlDeviceGetTemperature(h,pynvml.NVML_TEMPERATURE_GPU)),('power',lambda:pynvml.nvmlDeviceGetPowerUsage(h)/1000),('clock',lambda:pynvml.nvmlDeviceGetClockInfo(h,pynvml.NVML_CLOCK_GRAPHICS)),('pcie_rx',lambda:pynvml.nvmlDeviceGetPcieThroughput(h,pynvml.NVML_PCIE_UTIL_RX_BYTES)*1024),('pcie_tx',lambda:pynvml.nvmlDeviceGetPcieThroughput(h,pynvml.NVML_PCIE_UTIL_TX_BYTES)*1024)]:
                try: r[k]=fn()
                except Exception: pass
            pynvml.nvmlShutdown(); return r
        except Exception: pass
    try:
        p=subprocess.run(['nvidia-smi','--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,clocks.current.graphics','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=2,creationflags=NO_WINDOW)
        a=p.stdout.splitlines()[0].split(','); v=lambda i:float(a[i].strip()) if a[i].strip().replace('.','',1).isdigit() else None
        return {'name':a[0].strip(),'util':v(1),'used':v(2)*1048576,'total':v(3)*1048576,'temp':v(4),'power':v(5),'clock':v(6)}
    except Exception: return {}
def monitor():
    global telemetry, upstream
    last=None; ts=time.monotonic(); cpu_name=os.environ.get('PROCESSOR_IDENTIFIER','CPU')
    if psutil:
        psutil.cpu_percent(None)
    while not STOP.is_set():
        try:
            t={'time':time.time(),'gpu':gpu_info(),'cpu':{},'ram':{},'disk':{}}
            if psutil:
                m=psutil.virtual_memory(); fr=psutil.cpu_freq(); disk=psutil.disk_io_counters(); now=time.monotonic()
                t['cpu']={'name':cpu_name,'util':psutil.cpu_percent(None),'cores':psutil.cpu_percent(None,percpu=True),'clock':fr.current if fr else None,'logical':psutil.cpu_count(),'physical':psutil.cpu_count(logical=False)}
                t['ram']={'used':m.total-m.available,'total':m.total,'available':m.available}
                if last and disk:
                    dt=max(.001,now-ts); t['disk']={'read':max(0,(disk.read_bytes-last.read_bytes)/dt),'write':max(0,(disk.write_bytes-last.write_bytes)/dt),'scope':'All disks'}
                last,ts=disk,now
                path=config_snapshot()['root']
                try:
                    usage=shutil.disk_usage(path); t['disk']['free']=usage.free; t['disk']['total']=usage.total
                except OSError: pass
            with LOCK: telemetry=t
        except Exception as e:
            with LOCK: telemetry={'error':str(e)}
        STOP.wait(1.5)
def poll_model_metadata():
    # Header-only inspection runs independently of fast telemetry polling.
    global moe_metadata
    previous=None
    while not STOP.is_set():
        with LOCK:
            active=bool(process and process.poll() is None and run_config)
            path=(run_config if active else cfg).get('model','')
        key=None
        try:
            if not path or not usable_path(path): raise OSError()
            st=Path(path).stat(); key=(path,st.st_size,st.st_mtime_ns)
        except OSError: pass
        if key!=previous:
            with LOCK: moe_metadata={}
            if key:
                try: summary=architecture(inspect(path))
                except (OSError,ValueError,OverflowError): summary={}
                with LOCK: moe_metadata={'path':path,**summary}
            previous=key
        STOP.wait(2)

def poll_upstream():
    global upstream
    iteration=0; prev={}
    while not STOP.is_set():
        with LOCK: port=run_config['backend_port'] if process and process.poll() is None and run_config else cfg['backend_port']
        info={'status':'offline','port':port}
        try:
            with request_local('/health',timeout=1,port=port) as r: info['status']='ready' if r.status==200 else 'loading'
            if iteration%5==0 or prev.get('status')!='ready' or prev.get('port')!=port:
                try: info['models']=get_json('/v1/models',port)
                except Exception: pass
                try: info['props']=get_json('/props',port)
                except Exception: pass
            else:
                for k in ('models','props'):
                    if k in prev: info[k]=prev[k]
            try: info['slots']=get_json('/slots',port)
            except Exception: pass
        except urllib.error.HTTPError as e:
            info['status']='loading' if e.code==503 else 'error'
        except Exception: pass
        with LOCK: upstream=info
        prev=info; iteration+=1; STOP.wait(2)
def poll_trace():
    global trace_report
    previous=None
    while not STOP.is_set():
        with LOCK:
            reader=trace_reader
            active=bool(process and process.poll() is None)
        if reader:
            reader.poll()
            key=(reader,reader.records)
            snap=reader.snapshot() if key!=previous else None
            previous=key
            report=reader.report()
            if not active and report['read_bytes']>=report['bytes']:
                report['ended']=True
            with LOCK:
                if reader is trace_reader:
                    trace_report=report
                    if snap and ('snapshot' not in moe or moe['snapshot'].get('source')=='MCT1 routing trace'):
                        moe['snapshot']=snap
            # Delay cleanup until next launch or dashboard exit so buffered data can be read.
        STOP.wait(.65)

def poll_versions():
    global configured_build,version_key,latest_build,release_error
    next_check=0; last_attempt=-60
    while not STOP.is_set():
        with LOCK: path=(run_config if process and process.poll() is None else cfg).get('engine','')
        try:
            st=Path(path).stat(); key=(path,st.st_mtime_ns,st.st_size)
        except OSError: key=(path,None,None)
        if key!=version_key:
            result=versions.probe(path)
            with LOCK: configured_build=result; version_key=key
        if time.monotonic()>=next_check or (UPDATE_CHECK.is_set() and time.monotonic()-last_attempt>=30):
            UPDATE_CHECK.clear(); last_attempt=time.monotonic()
            try:
                result=versions.latest_release()
                with LOCK: latest_build=result; release_error=''
            except Exception as e:
                with LOCK: release_error=str(e)[:250]
            next_check=time.monotonic()+versions.INTERVAL
        STOP.wait(1)

def version_state(managed):
    if managed:
        build=running_build or versions.external_build(upstream.get('props',{}))
        source='Running engine'
        if not build:
            if version_key and run_config and version_key[0]==run_config['engine']:
                build=configured_build; source='Launch executable'
            else: source='Running engine · awaiting build report'
    elif upstream.get('status') in ('ready','loading'):
        build=versions.external_build(upstream.get('props',{})); source='External engine'
    else:
        build=configured_build if version_key and version_key[0]==cfg['engine'] else None
        source='Configured executable · offline'
    return versions.describe(build,source,latest_build,release_error)

def state():
    with LOCK:
        managed=bool(process and process.poll() is None)
        storage={}
        for k,p in [('core',((run_config if managed else cfg) or cfg).get('model')),('companion',((run_config if managed else cfg) or cfg).get('shard'))]:
            if p:
                try: storage[k]=Path(p).stat().st_size
                except OSError: pass
        model_path=((run_config if managed else cfg) or cfg).get('model','')
        evidence=moe_metadata if moe_metadata.get('path')==model_path else {}
        # External server model identity cannot be established from selected file.
        if not managed and upstream.get('status')=='ready': evidence={}
        last_moe=bool(not managed and upstream.get('status')!='ready' and run_config and run_config.get('model')==model_path and (moe or trace_report.get('status')!='disabled'))
        return {'version':'0.4.0','engine_version':version_state(managed),'moe':{'metadata':evidence,'trace':dict(trace_report) if managed or last_moe else {'status':'disabled'},**(moe if managed or last_moe else {}),**({'last_run':True} if last_moe else {})},'storage':storage,'discovery':CATALOG.status(),'config':dict(cfg),'managed':managed,'run_config':run_config if managed else None,'run_profile':run_profile if managed else '','upstream':upstream,'telemetry':telemetry,'allocation':dict(allocation) if managed else {},'timing':dict(timing) if managed else {},'logs':list(logs)[-150:]}
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    def log_message(self,*a): pass
    def send_json(self,data,status=200):
        body=json.dumps(data,ensure_ascii=False,default=str).encode()
        self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
    def safe_host(self):
        return self.headers.get('Host','').split(':')[0] in ('127.0.0.1','localhost')
    def do_GET(self):
        if not self.safe_host(): return self.send_json({'error':'Local access only'},403)
        path=urlsplit(self.path).path
        try:
            if path=='/api/state': return self.send_json(state())
            if path=='/api/models': return self.send_json(CATALOG.models())
            if path=='/api/discovery': return self.send_json(CATALOG.status())
            if path=='/api/discovery/roots': return self.send_json(known_roots(config_snapshot()['root']))
            if path=='/api/config': return self.send_json(config_snapshot())
            if path=='/api/profiles': return self.send_json(list_profiles())
            file={'/':'index.html','/app.js':'app.js','/style.css':'style.css','/monitor.js':'monitor.js'}.get(path)
            if not file: return self.send_json({'error':'Not found'},404)
            b=(BASE/'web'/file).read_bytes(); self.send_response(200); self.send_header('Content-Type',mimetypes.guess_type(file)[0] or 'text/plain'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
        except Exception as e: self.send_json({'error':str(e)},500)
    def do_POST(self):
        if not self.safe_host() or self.headers.get('X-Workbench')!='local': return self.send_json({'error':'Local interface only'},403)
        origin=self.headers.get('Origin')
        if origin and origin not in (f'http://127.0.0.1:{PORT}',f'http://localhost:{PORT}'): return self.send_json({'error':'Invalid origin'},403)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size>4_000_000: raise ValueError('Request too large')
            data=json.loads(self.rfile.read(size) or '{}')
            if self.path=='/api/config': return self.send_json(save_config(data))
            if self.path=='/api/engine/check-update':
                UPDATE_CHECK.set(); return self.send_json({'ok':True})
            if self.path=='/api/discovery/start': return self.send_json(CATALOG.start(data.get('scope'),config_snapshot()['root']))
            if self.path=='/api/discovery/stop':
                CATALOG.stop(); return self.send_json({'ok':True})
            if self.path=='/api/profiles/save': return self.send_json(save_profile(data))
            if self.path=='/api/profiles/rename': return self.send_json(rename_profile(data))
            if self.path=='/api/profiles/delete':
                delete_profile(data.get('id')); return self.send_json({'ok':True})
            if self.path=='/api/command': return self.send_json({'command':subprocess.list2cmdline(command(parse_cfg(data)))})
            if self.path=='/api/start':
                with LOCK:
                    if process and process.poll() is None: raise ValueError('Stop the managed server before loading another model.')
                    c=save_config(data)
                    start_server(c)
                return self.send_json({'ok':True,'config':c})
            if self.path=='/api/stop': stop_server(); return self.send_json({'ok':True})
            if self.path=='/api/inspect':
                p=str(data.get('path',''))
                if not usable_path(p): raise ValueError('Select a GGUF file.')
                return self.send_json(inspect(p))
            if self.path=='/api/chat': return self.chat(data)
            return self.send_json({'error':'Not found'},404)
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception as e: self.send_json({'error':str(e)},400)
    def chat(self,data):
        # Stream from the loopback API; client disconnect closes upstream stream.
        payload={k:v for k,v in data.items() if k in ('messages','model','temperature','top_k','top_p','min_p','repeat_penalty','repeat_last_n','max_tokens','seed','stream')}
        payload['stream']=True
        with LOCK:
            port=run_config['backend_port'] if process and process.poll() is None and run_config else cfg['backend_port']
        try: r=request_local('/v1/chat/completions',payload,timeout=900,port=port)
        except urllib.error.HTTPError as e:
            return self.send_json({'error':e.read().decode('utf-8','replace')},e.code)
        except Exception as e: return self.send_json({'error':str(e)},503)
        with r:
            self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.send_header('Cache-Control','no-cache'); self.end_headers()
            try:
                for line in r:
                    self.wfile.write(line); self.wfile.flush()
            except (BrokenPipeError,ConnectionResetError): pass
def main():
    try:
        server=ThreadingHTTPServer(('127.0.0.1',PORT),Handler)
    except OSError as e:
        print(f'Cannot start Workbench on port {PORT}: {e}. Close the previous Workbench console before upgrading.',flush=True)
        raise SystemExit(1)
    threading.Thread(target=poll_model_metadata,daemon=True).start(); threading.Thread(target=monitor,daemon=True).start(); threading.Thread(target=poll_upstream,daemon=True).start(); threading.Thread(target=poll_trace,daemon=True).start(); threading.Thread(target=poll_versions,daemon=True).start()
    url=f'http://127.0.0.1:{PORT}'; print('Inference Workbench:',url,flush=True)
    if '--no-browser' not in sys.argv: threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        STOP.set(); CATALOG.stop(); stop_server(); server.server_close()
        if trace_reader:
            try: trace_reader.path.unlink(missing_ok=True)
            except OSError: pass
if __name__=='__main__': main()
