"""Tests for v0.4 additions, no real model or GPU required."""
import json
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import engine_version as v
from model_discovery import known_roots, collect_files, group_files, deduplicate, usable_path
from moe_trace import TraceReader, WINDOW
import workbench as w
from patch_trace_flush import patched

def header():
    return b'MCT1'+struct.pack('<3I',4,2,1)+struct.pack('<3I',0,8,2)+struct.pack('<2I',1,3)+struct.pack('<2d3QI',1,1,100,100,64,2)+struct.pack('<2Q',10,20)

def record(layer,ids,k=2):
    return struct.pack('<3i',layer,k,len(ids))+struct.pack('<'+'i'*len(ids),*ids)

class RoutingTraceTests(unittest.TestCase):
    def test_incremental_reads_and_window(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'trace'; r=TraceReader(p)
            r.poll(); self.assertEqual(r.status,'waiting')
            p.touch(); r.poll(); self.assertEqual(r.status,'empty')
            h=header(); p.write_bytes(h[:17]); r.poll(); self.assertEqual(r.status,'header')
            a=record(1,[0,2,2,4])
            with p.open('ab') as f: f.write(h[17:]+a[:14])
            r.poll(); self.assertEqual(r.status,'header_ready'); self.assertIsNone(r.snapshot())
            with p.open('ab') as f: f.write(a[14:])
            r.poll(); s=r.snapshot()
            self.assertEqual(s['trace_layers'],[1,3]); self.assertEqual(s['expert_count'],8)
            self.assertEqual(s['layers'][0]['sample_tokens'],2)
            counts={e['id']:e['activations'] for e in s['layers'][0]['experts']}
            self.assertEqual(counts,{0:1,2:2,4:1})
            self.assertTrue(all(e['location']=='unknown' for e in s['layers'][0]['experts']))
            with p.open('ab') as f: f.write(record(1,[6,7]*(WINDOW+1))+record(3,[1,2]))
            r.poll(); self.assertEqual(r.records,3)
            s=r.snapshot(); self.assertEqual(s['layers'][0]['sample_tokens'],WINDOW)
            self.assertEqual({e['id']:e['activations'] for e in s['layers'][0]['experts']},{6:WINDOW,7:WINDOW})
            self.assertEqual(s['layers'][1]['sample_tokens'],1)
    def test_bad_trace_does_not_invent_data(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'trace'
            for data in (b'XXXX',header()+record(9,[0,1]),header()+record(1,[99,1])):
                p.write_bytes(data);r=TraceReader(p);r.poll()
                self.assertEqual(r.status,'error');self.assertIsNone(r.snapshot())
    def test_flush_source_patch(self):
        raw='LLAMA_MOE_CACHE_TRACE MCT1\nwrite_trace_header(split_sum);\nfwrite(ids.data(), sizeof(int32_t), ids.size(), trace);'
        out=patched(raw); self.assertEqual(out.count('fflush(trace);'),2)
        with self.assertRaises(ValueError): patched(out)
        with self.assertRaises(ValueError): patched('other source')

class StoreTests(unittest.TestCase):
    def test_magnitude_custom_path_only_and_blob_discovery(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'.magnitude').mkdir(); custom=root/'separate disk';custom.mkdir()
            (root/'.magnitude'/'config.json').write_text(json.dumps({'modelsDirectory':str(custom),'network':{'apiKey':'never-expose'}}))
            roots=known_roots(home=root,env={})
            self.assertIn(str(custom),[r['path'] for r in roots]);self.assertNotIn('never-expose',str(roots))
            a=custom/'Q4.gguf';a.write_bytes(b'GGUFweights')
            b=root/'.ollama'/'models'/'blobs'/('sha256-'+'a'*64);b.parent.mkdir(parents=True);b.write_bytes(a.read_bytes())
            bad=b.with_name('sha256-'+'b'*64);bad.write_bytes(b'not a model')
            manifests=b.parent.parent/'manifests'/'registry.ollama.ai'/'library'/'model';manifests.mkdir(parents=True)
            (manifests/'latest').write_text(json.dumps({'layers':[{'mediaType':'application/vnd.ollama.image.model','digest':'sha256:'+'a'*64}]}))
            files=list(collect_files(root,threading.Event(),lambda **_:None))
            self.assertEqual(len(files),2);self.assertTrue(usable_path(b));self.assertFalse(usable_path(bad))
            result=deduplicate(group_files(files),threading.Event(),lambda **_:None)
            self.assertEqual(len(result),1);self.assertEqual(len(result[0]['locations']),2)
            self.assertTrue(any('model:latest' in l['name'] for l in result[0]['locations']))
    def test_hf_links_and_auxiliary(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); b=root/'blobs'/('d'*64);b.parent.mkdir();b.write_bytes(b'GGUFpayload')
            f=root/'snapshots'/'rev'/'Q4.gguf';f.parent.mkdir(parents=True)
            try: f.symlink_to(b)
            except OSError: self.skipTest('File symlink permission unavailable')
            draft=root/'model-DFlash2.gguf';draft.write_bytes(b'GGUFdraft')
            files=list(collect_files(root,threading.Event(),lambda **_:None))
            result=deduplicate(group_files(files),threading.Event(),lambda **_:None)
            self.assertEqual(len(result),2)
            self.assertTrue(any(g['role']=='auxiliary' for g in result))
            core=next(g for g in result if g['role']=='model')
            self.assertEqual(core['path'],str(f));self.assertEqual(len(core['locations']),2)

class VersionTests(unittest.TestCase):
    def test_build_and_update_comparison(self):
        b=v.parse_build('version: 13731 (abcde012)\nbuilt with compiler')
        self.assertEqual(b['number'],13731)
        self.assertEqual(v.external_build({'build_info':'b13731-abcde012'}),b)
        self.assertEqual(v.describe(b,'running',{'number':13732})['comparison'],'update')
        self.assertEqual(v.describe(b,'running',{'number':13731})['comparison'],'current')
        self.assertEqual(v.describe(None,'external',{'number':13732})['comparison'],'unknown')
        self.assertIsNone(v.external_build({}))
    def test_v3_profiles_default_trace_off(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pid='a'*32
            c={k:w.DEFAULT[k] for k in w.PROFILE_KEYS if k!='moe_trace'}
            p=root/(pid+'.json');p.write_text(json.dumps({'version':1,'id':pid,'name':'CPU 0.95','created':'old','updated':'old','settings':c}))
            with patch.object(w,'PROFILES',root):
                result=w.read_profile(p)
                self.assertFalse(result['settings']['moe_trace'])
                self.assertEqual(result['id'],pid)

if __name__=='__main__': unittest.main()
