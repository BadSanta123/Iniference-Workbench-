"""Read GGUF metadata and tensor descriptors without reading weight payloads."""
import os, struct, math, collections, re

FORMATS={0:'B',1:'b',2:'H',3:'h',4:'I',5:'i',6:'f',7:'?',10:'Q',11:'q',12:'d'}
TYPES={0:'F32',1:'F16',2:'Q4_0',3:'Q4_1',6:'Q5_0',7:'Q5_1',8:'Q8_0',9:'Q8_1',10:'Q2_K',11:'Q3_K',12:'Q4_K',13:'Q5_K',14:'Q6_K',15:'Q8_K',16:'IQ2_XXS',17:'IQ2_XS',18:'IQ3_XXS',19:'IQ1_S',20:'IQ4_NL',21:'IQ3_S',22:'IQ2_S',23:'IQ4_XS',24:'I8',25:'I16',26:'I32',27:'I64',28:'F64',29:'IQ1_M',30:'BF16'}
def inspect(path):
    length=os.path.getsize(path)
    with open(path,'rb') as f:
        def read(n):
            if n<0 or n>length-f.tell(): raise ValueError('GGUF truncated or invalid')
            b=f.read(n)
            if len(b)!=n: raise ValueError('GGUF truncated')
            return b
        def num(fmt): return struct.unpack('<'+fmt,read(struct.calcsize('<'+fmt)))[0]
        def skip(n):
            if n<0 or n>length-f.tell(): raise ValueError('GGUF truncated')
            f.seek(n,1)
        def string(keep=True):
            n=num('Q')
            if not keep or n>262144:
                skip(n); return '[large string omitted]'
            return read(n).decode('utf-8','replace')
        def val(t,depth=0,keep=True):
            if depth>8: raise ValueError('Nested GGUF arrays too deep')
            if t in FORMATS:
                if keep: return num(FORMATS[t])
                skip(struct.calcsize('<'+FORMATS[t])); return None
            if t==8: return string(keep)
            if t==9:
                subtype,n=num('I'),num('Q')
                if n>100_000_000: raise ValueError('Invalid GGUF array count')
                if subtype in FORMATS: skip(n*struct.calcsize('<'+FORMATS[subtype]))
                else:
                    for _ in range(n): val(subtype,depth+1,False)
                return {'array_elements':n,'element_type':subtype}
            raise ValueError('Unknown GGUF value type '+str(t))
        if read(4)!=b'GGUF': raise ValueError('Not a GGUF file')
        version=num('I')
        if version not in (2,3): raise ValueError('Only GGUF versions 2 and 3 are supported')
        tensors,kv=num('Q'),num('Q')
        if tensors>1_000_000 or kv>1_000_000: raise ValueError('Invalid GGUF counts')
        meta={}
        for _ in range(kv):
            key=string(); meta[key]=val(num('I'))
        hist=collections.Counter(); params=0; examples=[]; expert_layers=set()
        for _ in range(tensors):
            name=string(); dims=num('I')
            match=re.match(r'blk\.(\d+)\.ffn_.*_exps(?:\.|$)', name)
            if match: expert_layers.add(int(match[1]))
            if dims>8: raise ValueError('Invalid tensor dimensions')
            shape=[num('Q') for _ in range(dims)]
            t,off=num('I'),num('Q')
            count=math.prod(shape); params+=count
            label=TYPES.get(t,'GGML type '+str(t)); hist[label]+=1
            if len(examples)<200: examples.append({'name':name,'shape':shape,'type':label,'parameters':count,'offset':off})
        return {'path':path,'size':length,'version':version,'tensor_count':tensors,'parameters':params,'metadata':meta,'types':dict(hist),'tensors':examples,'tensor_sample_limit':200,'expert_layers':sorted(expert_layers)}
