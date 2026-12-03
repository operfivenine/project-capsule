import importlib.util
import hashlib
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest import mock
import zipfile
import sys

HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/'tools'))
from importer import ImportRejected, preview, commit, validate_entry
from new_project import create
import capsule

class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.root=self.base/'My capsule'
        create(self.root,'Моя программа')
        self.manifest=self.root/'capsule.json'
        self.archive=self.base/'first-package.zip'

    def makezip(self, entries=None, name=None):
        archive=self.base/(name or 'first-package.zip')
        with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for k,v in (entries or {'code/readme.txt':'hello', 'assets/texture.bin':b'\x00\x01\x02'}).items():
                z.writestr(k,v)
        return archive

    def test_empty_project_and_portable_toolchain(self):
        self.assertTrue((self.root/'INDEX.html').is_file())
        self.assertTrue((self.root/'ai/SKILL.md').is_file())
        self.assertTrue((self.root/'tools/importer.py').is_file())
        self.assertTrue((self.root/'templates/catalog.html').is_file())
        self.assertEqual([],capsule.validate(json.loads(self.manifest.read_text())))
        with self.assertRaises(ValueError):
            create(self.root,'Overwriting is forbidden')

    def test_preview_has_no_side_effects(self):
        self.makezip()
        old=self.manifest.read_bytes()
        p=preview(self.archive,self.manifest)
        self.assertEqual(2,p['file_count'])
        self.assertEqual(8,p['uncompressed_bytes'])
        self.assertEqual(old,self.manifest.read_bytes())
        self.assertFalse((self.root/'imports').exists())
        self.assertFalse((self.root/'.capsule-import.lock').exists())

    def test_commit_and_link_integrity(self):
        self.makezip()
        old=json.loads(self.manifest.read_text())
        p=preview(self.archive,self.manifest)
        result=commit(p)
        data=json.loads(self.manifest.read_text())
        self.assertEqual([],capsule.validate(data))
        self.assertEqual(len(old['items'])+1,len(data['items']))
        self.assertEqual(len(old['files'])+2,len(data['files']))
        self.assertEqual(len(old['events'])+1,len(data['events']))
        item=data['items'][-1]
        self.assertEqual('hash_recorded',item['status']['integrity'])
        self.assertEqual('not_tested',item['status']['functional'])
        self.assertEqual('unreviewed',item['status']['review'])
        self.assertEqual('unknown',item['status']['channel'])
        f=data['files'][-2]
        self.assertEqual(hashlib.sha256(b'hello').hexdigest(),f['sha256'])
        self.assertEqual(b'hello',(self.root/f['path']).read_bytes())
        self.assertTrue((self.root/'INDEX.html').exists())
        enhanced=capsule.augment(data,self.root,self.root)
        self.assertTrue(enhanced['files'][-1]['available'])
        self.assertIn(enhanced['files'][-1]['url'],(self.root/'INDEX.html').read_text())
        self.assertNotIn(str(self.base),(self.root/'INDEX.html').read_text())
        self.assertFalse((self.root/'.capsule-import.lock').exists())
        self.assertFalse(list(self.root.glob('.capsule-stage-*')))
        self.assertIn('imports', [c['id'] for c in data['collections']])
        self.assertEqual(2,result['files_imported'])
        self.assertEqual(7,capsule.audit(data,self.root,True)['hash_matches'])

    def test_twice_same_zip_rejected(self):
        self.makezip()
        commit(preview(self.archive,self.manifest))
        with self.assertRaises(ImportRejected):
            preview(self.archive,self.manifest)

    def test_untrusted_title_escaped_in_generated_html(self):
        self.makezip()
        p=preview(self.archive,self.manifest,title='</script><script>alert(1)</script>')
        commit(p)
        html=(self.root/'INDEX.html').read_text(encoding='utf-8')
        self.assertNotIn('</script><script>alert(1)</script>',html)
        self.assertIn('\\u003c/script',html)

    def test_unicode_normalized_zip_name(self):
        decomposed='e\u0301.txt'
        self.makezip({decomposed:'unicode'})
        p=preview(self.archive,self.manifest)
        self.assertEqual('é.txt',p['entries'][0]['name'])
        commit(p)
        data=json.loads(self.manifest.read_text())
        self.assertEqual(b'unicode',(self.root/data['files'][-1]['path']).read_bytes())

    def test_second_zip_preserves_old(self):
        self.makezip()
        commit(preview(self.archive,self.manifest))
        second=self.makezip({'next/file.md':'hello next'},'second.zip')
        commit(preview(second,self.manifest,title='Second archive',collection='docs'))
        data=json.loads(self.manifest.read_text())
        self.assertEqual(3,len(data['items']))
        self.assertEqual(8,len(data['files']))
        self.assertEqual('docs',data['items'][-1]['collection'])
        self.assertEqual(8,capsule.audit(data,self.root,True)['hash_matches'])

    def test_changes_since_preview_refuse(self):
        self.makezip()
        p=preview(self.archive,self.manifest)
        self.makezip({'tampered.txt':'more data'})
        with self.assertRaises(ImportRejected):
            commit(p)
        self.assertFalse((self.root/'imports').exists())
        self.assertFalse((self.root/'.capsule-import.lock').exists())

    def test_manifest_changes_since_preview_refuse(self):
        self.makezip()
        p=preview(self.archive,self.manifest)
        data=json.loads(self.manifest.read_text())
        data['project']['description']='changed'
        self.manifest.write_text(json.dumps(data))
        with self.assertRaises(ImportRejected):
            commit(p)
        self.assertEqual('changed',json.loads(self.manifest.read_text())['project']['description'])

    def test_rollback_on_render_error(self):
        self.makezip()
        p=preview(self.archive,self.manifest)
        old_manifest=self.manifest.read_bytes()
        old_index=(self.root/'INDEX.html').read_bytes()
        with mock.patch.object(capsule,'page', side_effect=RuntimeError('render broken')):
            with self.assertRaises(RuntimeError):
                commit(p)
        self.assertEqual(old_manifest,self.manifest.read_bytes())
        self.assertEqual(old_index,(self.root/'INDEX.html').read_bytes())
        self.assertFalse((self.root/'imports'/Path(p['target_dir']).name).exists())
        self.assertFalse(list(self.root.glob('.capsule-stage-*')))

    def test_stale_lock_preserved(self):
        self.makezip()
        p=preview(self.archive,self.manifest)
        lock=self.root/'.capsule-import.lock'
        lock.write_text('owned by someone else')
        with self.assertRaises(ImportRejected):
            commit(p)
        self.assertEqual('owned by someone else',lock.read_text())

    def test_all_zip_slip_forms(self):
        for name in ('../escape', 'a/../../escape','/absolute','C:/bad.exe','\\path.txt','a\\b.txt',
                     'a//b.txt','./x', 'dir./x','CON', 'NUL.txt','a:stream','x?.exe','evil.txt ','x/..'):
            with self.subTest(name=name):
                with self.assertRaises(ImportRejected):
                    validate_entry(name)

    def test_reject_unsafe_zips(self):
        for entry in ('../evil.txt','C:/something','a\\b','CON.txt','x//y'):
            with self.subTest(entry=entry):
                if '\\' in entry:
                    # zipfile normalizes separators while writing on Windows.
                    self.makezip({'aXb': 'bad'})
                    self.archive.write_bytes(self.archive.read_bytes().replace(b'aXb', b'a\\b'))
                else:
                    self.makezip({entry: 'bad'})
                with self.assertRaises(ImportRejected):
                    preview(self.archive,self.manifest)
                self.assertFalse((self.base/'evil.txt').exists())

    def test_reject_duplicate_casefold_entries(self):
        self.makezip({'ABC.txt':'a','abc.txt':'b'})
        with self.assertRaises(ImportRejected):
            preview(self.archive,self.manifest)

    def test_reject_symlink(self):
        with zipfile.ZipFile(self.archive,'w') as z:
            link=zipfile.ZipInfo('shortcut')
            link.create_system=3
            link.external_attr=(stat.S_IFLNK|0o777)<<16
            z.writestr(link,'../../etc/passwd')
        with self.assertRaises(ImportRejected):
            preview(self.archive,self.manifest)

    def test_reject_zip_bomb_ratio(self):
        self.makezip({'zipbomb.txt':'x'*500_000})
        with self.assertRaises(ImportRejected):
            preview(self.archive,self.manifest)

    def test_keep_source_zip_opt_in(self):
        self.makezip()
        plan=preview(self.archive,self.manifest,keep_source=True)
        self.assertTrue(plan['keep_source'])
        result=commit(plan)
        data=json.loads(self.manifest.read_text())
        originals=[f for f in data['files'] if f['role']=='original_archive']
        self.assertEqual(1,len(originals))
        original=originals[0]
        self.assertEqual(self.archive.read_bytes(),(self.root/original['path']).read_bytes())
        self.assertEqual(hashlib.sha256(self.archive.read_bytes()).hexdigest(),original['sha256'])
        self.assertEqual(3,result['files_imported'])

    def test_no_source_archive_copy(self):
        self.makezip()
        commit(preview(self.archive,self.manifest))
        self.assertFalse(list(self.root.rglob('first-package.zip')))
        self.assertTrue(self.archive.exists())

    def test_rejected_output_outside_root(self):
        self.makezip()
        p=preview(self.archive,self.manifest)
        with self.assertRaises(ImportRejected):
            commit(p,self.base/'outside.html')

if __name__ == '__main__':
    unittest.main()
