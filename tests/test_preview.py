import copy
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import capsule
import brief
import catalog_view
import build_library
import new_project
import importer
import check_context


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.scratch=tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.base=Path(self.scratch.name).resolve()
        self.root=new_project.create(self.base/'New capsule','Neutral utility')

    def data(self):
        return json.loads((self.root/'capsule.json').read_text(encoding='utf-8'))

    def test_new_project_has_no_application_specific_sections(self):
        self.assertTrue(brief.status(self.root)['current'])
        view=json.loads((self.root/'catalog-view.json').read_text(encoding='utf-8'))
        self.assertFalse(any(s['id'] in ['themes','projections'] for s in view['sections']))
        self.assertTrue((self.root/'ai/references/current-brief.md').is_file())
        self.assertTrue((self.root/'tools/build_library.py').is_file())
        self.assertNotIn('Unrelated Product', (self.root/'LIBRARY.html').read_text(encoding='utf-8'))
        self.assertEqual([],check_context.check(self.root))

    def test_import_updates_both_views_and_requires_brief_review(self):
        zip_path=self.base/'Example_0.2.zip'
        with zipfile.ZipFile(zip_path,'w') as archive:
            archive.writestr('src/example.py','print("hello")\n')
        before=self.data()
        result=importer.commit(importer.preview(zip_path,self.root/'capsule.json'))
        after=self.data()
        self.assertEqual(before['items'][0]['status'],after['items'][0]['status'])
        html=(self.root/'LIBRARY.html').read_text(encoding='utf-8')
        self.assertIn(result['item_id'],html)
        self.assertFalse(brief.status(self.root)['current'])
        self.assertIn('registry_or_brief_changed',html)
        brief.refresh(self.root)
        self.assertTrue(brief.status(self.root)['current'])
        self.assertEqual([],check_context.check(self.root))
        self.assertEqual(after['items'],self.data()['items'])
        self.assertEqual(after['events'],self.data()['events'])

    def test_manual_brief_edits_are_not_silently_overwritten(self):
        path=self.root/'PROJECT_STATE.md'
        path.write_text(path.read_text(encoding='utf-8')+'\nOperator note.\n',encoding='utf-8')
        old=path.read_bytes()
        with self.assertRaisesRegex(ValueError,'Manual brief edits'):
            brief.refresh(self.root)
        self.assertEqual(old,path.read_bytes())
        brief.refresh(self.root,adopt=True)
        self.assertEqual(old,(self.root/'ai/previous-brief/PROJECT_STATE.md').read_bytes())

    def test_ordinary_brief_failure_rolls_back(self):
        paths=['PROJECT_STATE.md','SOURCE_MAP.md','capsule.json','ai/BRIEF_REVIEW.json','INDEX.html','LIBRARY.html']
        old={p:(self.root/p).read_bytes() for p in paths}
        with mock.patch.object(capsule,'publish',side_effect=OSError('simulated publication failure')):
            with self.assertRaises(OSError):brief.refresh(self.root)
        self.assertEqual(old,{p:(self.root/p).read_bytes() for p in paths})
        self.assertFalse((self.root/'.capsule-context.lock').exists())

    def test_relocation_uses_only_relative_project_files(self):
        target=self.base/'Another location — copy'
        shutil.copytree(self.root,target)
        archived=self.base/'Original unavailable'
        self.assertTrue(self.root.resolve().is_relative_to(self.base))
        self.assertTrue(archived.resolve().is_relative_to(self.base))
        self.root.rename(archived)
        for args in [['tools/brief.py','check','--project','.'],['tools/check_context.py','--root','.'],['tools/build_library.py','--project','.']]:
            result=subprocess.run([sys.executable,'-X','utf8','-B',*args],cwd=target,capture_output=True,text=True,encoding='utf-8')
            self.assertEqual(0,result.returncode,result.stdout+result.stderr)
        data=json.loads((target/'capsule.json').read_text(encoding='utf-8'))
        self.assertTrue(all(f['available'] for f in capsule.augment(data,target)['files']))

    def test_changed_review_invalidates_brief_without_registry_edit(self):
        path=self.root/'ai/VERSION_SUMMARY.json'
        path.write_text('{"project":"Neutral utility"}',encoding='utf-8')
        self.assertFalse(brief.status(self.root)['current'])
        brief.refresh(self.root)
        self.assertTrue(brief.status(self.root)['current'])
        path.write_text('{"project":"Neutral utility","issues_en":["new issue"]}',encoding='utf-8')
        self.assertFalse(brief.status(self.root)['current'])

    def test_project_name_and_summary_cannot_break_script(self):
        data=self.data();data['project']['name']='</script><script>window.injected=true</script>'
        rendered=build_library.render(data,self.root)
        self.assertNotIn('<script>window.injected=true</script>',rendered)
        self.assertIn('\\u003c/script',rendered)

    def test_readable_versions_keep_gaps_and_numeric_order(self):
        files=[{'id':str(n),'path':p} for n,p in enumerate(['Game_Prototype_0.5.10.zip','Game_Prototype_0.5.2.zip'])]
        items=[{'id':'one','source':{'kind':'historical_archive'},'file_ids':['0','1']}]
        proposal=catalog_view.propose({'files':files,'items':items})['one']
        self.assertEqual(['0.5.2','0.5.10'],proposal['versions'])
        files[1]['path']='Different_Project_0.5.2.zip'
        self.assertEqual({},catalog_view.propose({'files':files,'items':items}))

    def test_english_and_russian_creation(self):
        other=new_project.create(self.base/'Русский проект','Пример',language='ru')
        self.assertIn('текущее состояние',(other/'PROJECT_STATE.md').read_text(encoding='utf-8'))
        self.assertEqual([],capsule.validate(json.loads((other/'capsule.json').read_text(encoding='utf-8'))))


class CoreNeutralTests(unittest.TestCase):
    def test_paths_reject_traversal_and_urls(self):
        for value in ['../bad','/absolute','C:/bad','https://bad','a/../b','a\\b','a#frag','']:
            self.assertFalse(capsule.safe_rel(value),value)

    def test_audit_does_not_promote_status(self):
        with tempfile.TemporaryDirectory() as td:
            root=new_project.create(Path(td)/'Archive','Audit example')
            data=json.loads((root/'capsule.json').read_text(encoding='utf-8'))
            before=copy.deepcopy(data)
            result=capsule.audit(data,root,True)
            self.assertEqual(5,result['hash_matches'])
            self.assertEqual(before,data)


if __name__=='__main__':unittest.main()
