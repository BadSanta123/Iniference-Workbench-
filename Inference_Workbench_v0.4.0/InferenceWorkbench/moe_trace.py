"""Tail llama.cpp MCT1 binary routing traces without inventing memory residency."""
from collections import Counter, deque
import struct
import time
from pathlib import Path

WINDOW = 64
READ_LIMIT = 1024 * 1024

class Incomplete(Exception): pass

class TraceReader:
    def __init__(self, path):
        self.path = Path(path)
        self.offset = 0
        self.buffer = bytearray()
        self.geometry = None
        self.rows = {}
        self.records = 0
        self.last = None
        self.error = ''
        self.status = 'waiting'
        self.size = 0

    def header(self):
        b = self.buffer
        pos = 0
        def take(fmt):
            nonlocal pos
            n = struct.calcsize('<'+fmt)
            if pos+n > len(b): raise Incomplete()
            vals = struct.unpack_from('<'+fmt,b,pos)
            pos += n
            return vals
        if len(b)<4: raise Incomplete()
        if b[:4]!=b'MCT1': raise ValueError('Unsupported routing trace magic (expected MCT1)')
        pos=4
        layers, used, groups=take('3I')
        if not 1<=layers<=256 or not 1<=used<=2048 or not 1<=groups<=256: raise ValueError('Unsupported trace dimensions')
        geometry={}
        for _ in range(groups):
            _, experts, n=take('3I')
            if not 1<=experts<=2048 or not 1<=n<=layers or used>experts: raise ValueError('Invalid trace group')
            for layer in take(f'{n}I'):
                if layer>=layers or layer in geometry: raise ValueError('Invalid trace layer')
                geometry[layer]=experts
            take('2d'); take('3Q')
            (tensors,)=take('I')
            if tensors>1024: raise ValueError('Invalid trace tensor count')
            take(f'{tensors}Q')
        self.geometry=geometry
        self.used=used
        del b[:pos]

    def poll(self):
        if self.error: return
        try:
            self.size=self.path.stat().st_size
            if self.size<self.offset: raise ValueError('Trace was truncated during capture')
            with self.path.open('rb') as f:
                f.seek(self.offset)
                data=f.read(READ_LIMIT)
            self.offset+=len(data)
            self.buffer.extend(data)
            if not self.size: self.status='empty'; return
            if self.geometry is None:
                try: self.header()
                except Incomplete: self.status='header'; return
            pos=0
            while len(self.buffer)-pos>=12:
                layer,k,n=struct.unpack_from('<3i',self.buffer,pos)
                if layer not in self.geometry or not 1<=k<=self.geometry[layer] or not 1<=n<=1_048_576 or n%k:
                    raise ValueError('Invalid routing record')
                end=pos+12+4*n
                if end>len(self.buffer): break
                ids=struct.unpack_from(f'<{n}i',self.buffer,pos+12)
                if any(i<0 or i>=self.geometry[layer] for i in ids): raise ValueError('Expert ID outside trace geometry')
                rows=self.rows.setdefault(layer,deque(maxlen=WINDOW))
                for i in range(max(0,n-WINDOW*k),n,k): rows.append(ids[i:i+k])
                self.records+=1
                self.last=time.time()
                pos=end
            if pos: del self.buffer[:pos]
            self.status='reading' if self.records else 'header_ready'
        except FileNotFoundError: self.status='waiting'
        except PermissionError: self.status='locked'
        except (ValueError,OSError,struct.error) as e:
            self.status='error'; self.error=str(e)

    def report(self):
        return {'status':self.status,'bytes':self.size,'read_bytes':self.offset,'records':self.records,
                'last_activity':self.last,'error':self.error,'path':str(self.path),'source':'MCT1 routing trace'}

    def snapshot(self):
        if not self.records: return None
        layers=[]
        for layer,rows in sorted(self.rows.items()):
            counts=Counter(i for row in rows for i in row)
            layers.append({'layer':layer,'expert_count':self.geometry[layer],'sample_tokens':len(rows),
                           'experts':[{'id':i,'activations':n,'location':'unknown'} for i,n in sorted(counts.items())]})
        return {'source':'MCT1 routing trace','window_tokens':WINDOW,'layers':layers,'reported_at':self.last,
                'trace_layers':sorted(self.geometry),'expert_count':max(self.geometry.values()),'expert_used_count':self.used}
