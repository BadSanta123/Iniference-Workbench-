"""Tests for the evidence-only expert monitor and metadata reader."""
import json, struct, tempfile, unittest
from pathlib import Path
from gguf import inspect
from moe_telemetry import architecture, parse_line, snapshot

class MoETests(unittest.TestCase):
    def test_expert_geometry_beyond_descriptor_preview(self):
        string=lambda s: struct.pack('<Q',len(s.encode()))+s.encode()
        def integer(key,v): return string(key)+struct.pack('<II',4,v)
        def tensor(name): return string(name)+struct.pack('<IQIQ',1,1,1,0)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'tiny.gguf'
            p.write_bytes(b'GGUF'+struct.pack('<IQQ',3,202,4)+
                          string('general.architecture')+struct.pack('<I',8)+string('test')+
                          integer('test.expert_count',64)+integer('test.expert_used_count',4)+integer('test.block_count',8)+
                          b''.join(tensor('tensor'+str(i)) for i in range(201))+
                          tensor('blk.5.ffn_gate_exps.weight'))
            result=architecture(inspect(p))
            self.assertEqual(result['expert_layers'],[5])
            self.assertEqual(result['expert_count'],64)
            self.assertEqual(result['expert_used_count'],4)
            self.assertEqual(result['block_count'],8)

    def test_report_is_aggregate_not_per_expert(self):
        target={}
        parse_line('I llama_moe_cache: small batches: hits = 120, misses = 80 (70 on the CPU), hit rate = 60.00%, uploaded = 24.5 MiB',target)
        stats=target['cache_reports']['small batches']
        self.assertEqual(stats['cpu_misses'],70)
        self.assertEqual(stats['hit_rate'],60)
        self.assertNotIn('snapshot',target)
        parse_line('I llama_moe_cache: invalid: hits = 1, misses = 0 (70 on the CPU), hit rate = 60.00%, uploaded = 24.5 MiB',target)
        self.assertNotIn('invalid',target['cache_reports'])

    def test_snapshot_partial_unknown_and_invalid(self):
        raw={'window_tokens':16,'layers':[{'layer':3,'experts':[{'id':1,'activations':8,'location':'gpu'},{'id':2,'activations':0}]}]}
        target={}
        parse_line('I WORKBENCH_MOE_V1 '+json.dumps(raw),target)
        data=target['snapshot']
        self.assertEqual(data['layers'][0]['experts'][1]['location'],'unknown')
        self.assertEqual(len(data['layers'][0]['experts']),2)
        parse_line('WORKBENCH_MOE_V1 invalid',target)
        self.assertEqual(target['snapshot'],data)
        raw['layers'][0]['experts'][0]['location']='fabricated-tier'
        with self.assertRaises(ValueError): snapshot(json.dumps(raw))

if __name__=='__main__': unittest.main()
