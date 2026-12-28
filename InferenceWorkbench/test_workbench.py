"""Non-GPU unit tests for GGUF metadata, log parser and command construction."""
import unittest,tempfile,struct
from pathlib import Path
import workbench as w
from gguf import inspect
class WorkbenchTests(unittest.TestCase):
    def test_gguf(self):
        string=lambda s:struct.pack('<Q',len(s.encode()))+s.encode()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'sample.gguf'
            p.write_bytes(b'GGUF'+struct.pack('<IQQ',3,1,2)+string('general.architecture')+struct.pack('<I',8)+string('test')+string('test.block_count')+struct.pack('<II',4,2)+string('weights')+struct.pack('<IQQIQ',2,4,8,1,0))
            result=inspect(p)
            self.assertEqual(result['parameters'],32)
            self.assertEqual(result['metadata']['test.block_count'],2)
            self.assertEqual(result['types'],{'F16':1})
            self.assertEqual(len(w.browse_models(d)),1)
    def test_log(self):
        w.parse_log('--moe-cache-mib : 11506 (23036 free - 8694 model - 22 context - 1716 compute - 1024 margin - 72)')
        w.parse_log("pinned 35437.50 of 101250.00 MiB of mmap'd weights")
        w.parse_log('n_gen =    100, tg =   4.23 t/s, tg_3s =   4.27 t/s')
        w.parse_log('prompt eval time =   17659.18 ms /    67 tokens (  263.57 ms per token,     3.79 tokens per second)')
        w.parse_log('eval time = 178994.78 ms / 1698 tokens (105.48 ms per token, 9.48 tokens per second)')
        self.assertEqual(w.allocation['expert_cache_mib'],11506)
        self.assertEqual(w.allocation['pinned_mib'],35437.5)
        self.assertEqual(w.timing['generation'],9.48)
        self.assertEqual(w.timing['prompt_rate'],3.79)
    def test_command(self):
        a=w.command(w.DEFAULT)
        self.assertEqual(a.count('-ot'),1)
        self.assertIn('--shard',a)
        self.assertIn('--moe-cache-cpu-share',a)
        self.assertIn('127.0.0.1',a)
        self.assertRaises(ValueError,w.parse_cfg,{'cpu_share':1.5})
if __name__=='__main__': unittest.main()
