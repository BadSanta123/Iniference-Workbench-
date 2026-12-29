"""Non-GPU unit tests for GGUF metadata, log parser and command construction."""
import unittest,tempfile,struct,threading,time,json
from unittest.mock import patch
from pathlib import Path
import workbench as w
from gguf import inspect
from model_discovery import Catalog,group_files,deduplicate,ScanCancelled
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
class ProfilesTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.original=w.config_snapshot()
        self.settings={**self.original,'model':str(self.root/'A.gguf'),'shard':'','lazy':False,
                       'cpu_experts':False,'cache_fit':False,'profile_id':''}
        self.patch=patch.multiple(w,PROFILES=self.root/'profiles',CONFIG=self.root/'settings.json',cfg=self.original.copy())
        self.patch.start();self.addCleanup(self.patch.stop)
    def save(self,name,**settings):
        return w.save_profile({'name':name,'settings':{**self.settings,**settings}})
    def test_multiple_profiles_roundtrip_and_global_settings_unchanged(self):
        a=self.save('Daily chat',context=4096,temperature=.7)
        b=self.save('Long context',context=32768,temperature=.3)
        self.assertNotEqual(a['id'],b['id'])
        self.assertEqual(len(list(w.PROFILES.glob('*.json'))),2)
        self.assertEqual(w.get_profile(a['id'])['settings']['context'],4096)
        self.assertEqual(w.get_profile(b['id'])['settings']['context'],32768)
        self.assertNotIn('engine',a['settings'])
        self.assertNotIn('backend_port',a['settings'])
        self.assertEqual(w.config_snapshot(),self.original)
        self.assertFalse(w.CONFIG.exists())
    def test_duplicate_names_allowed_across_models_only(self):
        self.save('Fast')
        with self.assertRaises(ValueError): self.save(' fast ')
        self.save('Fast',model=str(self.root/'B.gguf'))
        self.assertEqual(len(w.list_profiles()['profiles']),2)
    def test_update_rename_delete_and_run_label(self):
        a=self.save('Fast')
        b=w.save_profile({'id':a['id'],'name':'Fast','settings':{**self.settings,'context':8192}})
        self.assertEqual(a['id'],b['id']);self.assertEqual(b['settings']['context'],8192)
        with self.assertRaises(ValueError):
            w.save_profile({'id':a['id'],'name':'Fast','settings':{**self.settings,'model':str(self.root/'B.gguf')}})
        renamed=w.rename_profile({'id':a['id'],'name':'Research'})
        self.assertEqual(renamed['settings'],b['settings'])
        c={**self.settings,**renamed['settings'],'profile_id':a['id']}
        self.assertEqual(w.profile_label(c),'Research')
        self.assertEqual(w.profile_label({**c,'context':4096}),'Research (modified)')
        w.delete_profile(a['id']);self.assertEqual(w.list_profiles()['profiles'],[])
        self.assertEqual(w.profile_label(c),'')
    def test_invalid_inputs_and_corrupt_record(self):
        for x in ('../settings','',None):
            with self.assertRaises(ValueError): w.delete_profile(x)
        with self.assertRaises(ValueError): self.save('Bad',cpu_share=2)
        with self.assertRaises(ValueError): self.save('   ')
        with self.assertRaises(ValueError): w.save_profile({'name':'Partial','settings':{'model':'A.gguf'}})
        self.save('Valid')
        (w.PROFILES/('f'*32+'.json')).write_text('invalid')
        out=w.list_profiles()
        self.assertEqual(len(out['profiles']),1);self.assertEqual(len(out['warnings']),1)
    def test_legacy_config_does_not_require_profile_id(self):
        config=w.save_config({k:v for k,v in self.settings.items() if k!='profile_id'})
        self.assertEqual(config['profile_id'],'')
        self.assertEqual(json.loads(w.CONFIG.read_text())['model'],self.settings['model'])

class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
    def file(self,relative,data):
        p=self.root/relative;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        return (str(p),len(data))
    def dedup(self,files):
        return deduplicate(group_files(files),threading.Event(),lambda **_:None,str(self.root))
    def test_overlap_exact_duplicate_and_distinct_same_name(self):
        a=self.file('a/model.gguf',b'A'*100)
        b=self.file('b/model.gguf',b'A'*100)
        c=self.file('c/model.gguf',b'B'*100)
        result=self.dedup([a,a,b,c])
        self.assertEqual(len(result),2)
        self.assertEqual(sorted(len(x.get('locations',[x])) for x in result),[1,2])
        self.assertEqual(Path(a[0]).read_bytes(),b'A'*100)
        self.assertTrue(Path(b[0]).exists())
    def test_same_sample_not_same_full_file(self):
        data=bytearray(1024*1024);a=self.file('a/A.gguf',data)
        data[250000]=1;b=self.file('b/B.gguf',data)
        self.assertEqual(len(self.dedup([a,b])),2)
    def test_split_and_companion_not_merged_unless_all_equal(self):
        files=[]
        for folder,side in [('one',b'x'),('two',b'x'),('three',b'y')]:
            files.extend([self.file(f'{folder}/Deep-00001-of-00002.gguf',b'one'),
                          self.file(f'{folder}/Deep-00002-of-00002.gguf',b'two'),
                          self.file(f'{folder}/engram.gguf',side)])
        result=self.dedup(files);self.assertEqual(len(result),2)
        self.assertTrue(all(g['shards']==2 and g['companion'] for g in result))
    def test_persistent_catalog_and_cancel(self):
        self.file('a/model.gguf',b'abc');self.file('b/copy.gguf',b'abc')
        catalog=Catalog(self.root/'catalog.json')
        catalog.start('folder',str(self.root))
        deadline=time.monotonic()+4
        while catalog.status()['phase'] in ('searching','verifying') and time.monotonic()<deadline: time.sleep(.01)
        self.assertEqual(catalog.status()['phase'],'complete')
        self.assertEqual(len(catalog.models()),1)
        self.assertEqual(len(Catalog(catalog.path).models()),1)
        cancel=threading.Event();cancel.set()
        with self.assertRaises(ScanCancelled): deduplicate(group_files([(str(self.root/'a/model.gguf'),3)]),cancel,lambda **_:None)
        self.assertTrue(Path(self.root/'b/copy.gguf').exists())
if __name__=='__main__': unittest.main()
