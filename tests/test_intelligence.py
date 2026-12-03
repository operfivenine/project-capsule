"""v0.9: safe proposal, explicit application, integrity, portability."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import capsule
import handoff
import intelligence
import new_project

class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)/'P'
        new_project.create(self.root,'Intelligence Demo')
        self.manifest=self.root/'capsule.json'
        self._add_file('f-theme','themes/Daylight_Glow_v1_2.theme')
        self._add_file('f-src','src/main.py')
        self._add_file('f-img','assets/cover.png')
        self._add_file('f-report','reports/SHA256SUMS.txt')
        self._add_file('f-random','binary.zzz')
        d=self._load()
        d['collections'].append({'id': 'themes', 'title': 'Темы'})
        d['items'].append({'id':'daylight-glow','title':'Daylight Glow','type':'theme',
            'collection':'themes','file_ids':[], 'version':'1.2',
            'status':{'channel':'unknown','integrity':'unknown','functional':'not_tested','review':'unreviewed'}})
        self._save(d)
    def tearDown(self): self.tmp.cleanup()
    def _load(self): return json.loads(self.manifest.read_text(encoding='utf-8'))
    def _save(self,data): self.manifest.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    def _add_file(self,fid,path):
        d=self._load();d['files'].append({'id':fid,'path':path,'presence':'missing','role':'Preserve user role'})
        self._save(d)

    def test_preview_is_read_only_and_includes_evidence(self):
        old=self.manifest.read_bytes();old_html=(self.root/'INDEX.html').read_bytes()
        p=intelligence.proposal(self.manifest)
        self.assertEqual(old,self.manifest.read_bytes())
        self.assertEqual(old_html,(self.root/'INDEX.html').read_bytes())
        proposals={x['id']:x for x in p['proposals']}
        self.assertEqual(proposals['category@f-theme']['category'],'theme')
        self.assertEqual(proposals['category@f-src']['category'],'source')
        self.assertEqual(proposals['category@f-img']['category'],'image')
        self.assertEqual(proposals['category@f-report']['category'],'report')
        self.assertEqual(proposals['category@f-random']['category'],'other')
        self.assertEqual(proposals['link@f-theme@daylight-glow']['kind'],'link')

    def test_apply_selected_is_non_destructive_and_rebuilds_html(self):
        plan=intelligence.proposal(self.manifest)
        old=self._load();doc=(self.root/'DECISIONS.md').read_bytes()
        res=intelligence.apply(self.manifest,plan,['category@f-theme','link@f-theme@daylight-glow'])
        d=self._load()
        self.assertEqual(res['category_count'],1)
        self.assertEqual(res['link_count'],1)
        f=next(f for f in d['files'] if f['id']=='f-theme')
        self.assertEqual(f['category'],'theme')
        self.assertEqual(f['role'],'Preserve user role')
        self.assertEqual(next(i for i in d['items'] if i['id']=='daylight-glow')['file_ids'],['f-theme'])
        self.assertEqual(old['items'][-1]['status'],d['items'][-1]['status'])
        self.assertEqual(old['files'][:5],d['files'][:5])
        self.assertEqual(doc,(self.root/'DECISIONS.md').read_bytes())
        self.assertIn('Категория', (self.root/'INDEX.html').read_text())
        self.assertEqual(d['events'][-1]['kind'],'file_organization')
        self.assertFalse(capsule.validate(d))

    def test_no_double_application(self):
        plan=intelligence.proposal(self.manifest)
        intelligence.apply(self.manifest,plan,['category@f-theme'])
        with self.assertRaisesRegex(intelligence.IntelligenceRejected,'changed since preview'):
            intelligence.apply(self.manifest,plan,['category@f-src'])

    def test_stale_plan_refused(self):
        plan=intelligence.proposal(self.manifest)
        d=self._load();d['project']['description']='changed';self._save(d)
        with self.assertRaisesRegex(intelligence.IntelligenceRejected,'changed since preview'):
            intelligence.apply(self.manifest,plan,['category@f-src'])

    def test_no_selection_and_duplicate_refused(self):
        p=intelligence.proposal(self.manifest)
        for selected in ([],['category@f-theme','category@f-theme']):
            with self.assertRaisesRegex(intelligence.IntelligenceRejected,'unique'):
                intelligence.apply(self.manifest,p,selected)

    def test_unknown_proposal_refused(self):
        with self.assertRaisesRegex(intelligence.IntelligenceRejected,'Unknown'):
            intelligence.apply(self.manifest,intelligence.proposal(self.manifest),['link@unknown@no'])

    def test_tampered_proposal_refused(self):
        p=intelligence.proposal(self.manifest)
        p['proposals'][0]['category']='release'
        with self.assertRaisesRegex(intelligence.IntelligenceRejected,'no longer matches'):
            intelligence.apply(self.manifest,p,[p['proposals'][0]['id']])

    def test_ambiguity_not_linked(self):
        d=self._load();d['items'].append(copy.deepcopy(d['items'][-1]))
        d['items'][-1]['id']='daylight-glow-alternate'
        self._save(d)
        p=intelligence.proposal(self.manifest)
        self.assertFalse(any(x['kind']=='link' and x['file_id']=='f-theme' for x in p['proposals']))

    def test_already_classified_not_reclassified(self):
        d=self._load();d['files'][-1]['category']='data';self._save(d)
        p=intelligence.proposal(self.manifest)
        self.assertNotIn('category@f-random',[x['id'] for x in p['proposals']])

    def test_bad_category_manifest_rejected(self):
        d=self._load();d['files'][-1]['category']='evil';self._save(d)
        self.assertTrue(capsule.validate(d))
        with self.assertRaisesRegex(intelligence.IntelligenceRejected,'invalid'):
            intelligence.proposal(self.manifest)

    def test_rollback_if_site_update_fails(self):
        p=intelligence.proposal(self.manifest)
        before=self.manifest.read_bytes()
        old_html=(self.root/'INDEX.html').read_bytes()
        replace=intelligence._safe_replace
        def fail_html(path,content):
            if Path(path).name=='INDEX.html':
                raise OSError('simulated disk error')
            return replace(path,content)
        with patch.object(intelligence,'_safe_replace',side_effect=fail_html):
            with self.assertRaisesRegex(OSError,'simulated'):
                intelligence.apply(self.manifest,p,['category@f-src'])
        self.assertEqual(before,self.manifest.read_bytes())
        self.assertEqual(old_html,(self.root/'INDEX.html').read_bytes())
        self.assertFalse((self.root/intelligence.OWN_LOCK).exists())

    def test_lock_blocks_apply(self):
        p=intelligence.proposal(self.manifest)
        (self.root/'.capsule-workflow.lock').write_text('1')
        with self.assertRaisesRegex(intelligence.IntelligenceRejected,'active'):
            intelligence.apply(self.manifest,p,['category@f-src'])
        self.assertFalse((self.root/intelligence.OWN_LOCK).exists())

    def test_cli_preview_and_apply(self):
        cmd=[sys.executable,str(Path(intelligence.__file__)), 'preview','--manifest',str(self.manifest),'--output',str(Path(self.tmp.name)/'plan.json')]
        r=subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        plan=Path(self.tmp.name)/'plan.json'
        r=subprocess.run([sys.executable,str(Path(intelligence.__file__)),'apply','--manifest',str(self.manifest),'--proposal',str(plan),'--select','category@f-theme','--yes'],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('category_count',r.stdout)

    def test_cli_confirmation_required(self):
        plan=Path(self.tmp.name)/'plan.json'
        plan.write_text(json.dumps(intelligence.proposal(self.manifest)))
        r=subprocess.run([sys.executable,str(Path(intelligence.__file__)),'apply','--manifest',str(self.manifest),'--proposal',str(plan),'--select','category@f-theme'],capture_output=True,text=True)
        self.assertEqual(r.returncode,2)
        self.assertNotIn('category',next(f for f in self._load()['files'] if f['id']=='f-theme'))

    def test_export_carries_classification_without_binary(self):
        intelligence.apply(self.manifest,intelligence.proposal(self.manifest),['category@f-theme'])
        contents,report=handoff.build_package(self.manifest)
        self.assertIn(b'"category": "theme"',contents['capsule.json'])
        self.assertFalse(report['contains_binaries'])

    def test_new_project_has_organizer(self):
        target=Path(self.tmp.name)/'Nested'
        new_project.create(target,'Nested')
        self.assertTrue((target/'tools/intelligence.py').is_file())
        self.assertEqual((Path(__file__).resolve().parents[1] / 'skill/project-capsule/SKILL.md').read_bytes(),
                         (target / 'ai/SKILL.md').read_bytes())

if __name__=='__main__': unittest.main()
