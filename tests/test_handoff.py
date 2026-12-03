"""v0.4 AI handoff: offline safety, reproducibility and backward compatibility."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from new_project import create
from handoff import ExportRejected, build_package, export, main


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.project=self.base/'my capsule'
        create(self.project,'Мой проект')
        self.manifest=self.project/'capsule.json'
        self.output=self.base/'handoff.zip'

    def test_new_project_contains_exporter(self):
        self.assertTrue((self.project/'tools/handoff.py').is_file())
        self.assertEqual((ROOT/'skill'/'project-capsule'/'SKILL.md').read_bytes(),
                         (self.project/'ai'/'SKILL.md').read_bytes())

    def test_preview_does_not_write_anything(self):
        before={p.relative_to(self.project):p.read_bytes() for p in self.project.rglob('*') if p.is_file()}
        members, summary=build_package(self.manifest)
        self.assertEqual(len(members),summary['bundle_members'])
        self.assertFalse(summary['contains_binaries'])
        self.assertEqual(5,summary['physically_available'])
        self.assertFalse(self.output.exists())
        self.assertEqual(before,{p.relative_to(self.project):p.read_bytes() for p in self.project.rglob('*') if p.is_file()})

    def test_normal_export_contains_correct_docs_and_hashes(self):
        original=self.manifest.read_bytes()
        result=export(self.manifest,self.output)
        self.assertTrue(self.output.exists())
        self.assertLess(result['zip_bytes'],30000)
        with zipfile.ZipFile(self.output) as z:
            names=z.namelist()
            self.assertEqual(sorted(names),names)
            self.assertIn('PROJECT_STATE.md',names)
            self.assertIn('SKILL.md',names)
            self.assertIn('HANDOFF.md',names)
            self.assertIn('EXPORT_REPORT.json',names)
            self.assertIn('PRESENCE_REPORT.json',names)
            self.assertNotIn('INDEX.html',names)
            self.assertFalse(any(x.endswith('.exe') for x in names))
            self.assertEqual(original,z.read('capsule.json'))
            self.assertEqual((self.project/'ai/SKILL.md').read_bytes(),z.read('SKILL.md'))
            report=json.loads(z.read('EXPORT_REPORT.json'))
            for m in report['members']:
                self.assertEqual(hashlib.sha256(z.read(m['name'])).hexdigest(),m['sha256'])
            self.assertFalse(report['full_file_hash_audit_performed'])
            self.assertIn('не доказательство',z.read('HANDOFF.md').decode('utf-8'))
            self.assertEqual(z.getinfo('HANDOFF.md').date_time,(2020,1,1,0,0,0))
        self.assertEqual(original,self.manifest.read_bytes())

    def test_deterministic_byte_for_byte(self):
        another=self.base/'same.zip'
        export(self.manifest,self.output)
        export(self.manifest,another)
        self.assertEqual(self.output.read_bytes(),another.read_bytes())

    def test_explicit_text_source_only(self):
        (self.project/'src').mkdir()
        (self.project/'src'/'main.py').write_bytes(b'print("Hello")\n')
        members,report=build_package(self.manifest,['src/main.py'])
        self.assertEqual(b'print("Hello")\n',members['selected_sources/src/main.py'])
        self.assertEqual(['src/main.py'],[v['path'] for v in report['selected_sources']])
        self.assertNotIn('selected_sources/src/main.py',build_package(self.manifest)[0])

    def test_explicit_rejections(self):
        (self.project/'src').mkdir()
        (self.project/'src'/'x.bin').write_bytes(b'\x00\x02')
        (self.project/'src'/'bad.py').write_bytes(b'\xff\xfe')
        (self.project/'src'/'large.py').write_text('x'* (2*1024*1024+1))
        (self.project/'src'/'good.py').write_text('hi')
        for path in ['../secret.py', '/etc/passwd', 'src/x.bin','src/bad.py','src/large.py',
                     '.env','../.aws/credentials','src/missing.py', 'src/../../x.py','src\\x.py']:
            with self.subTest(path=path):
                with self.assertRaises(ExportRejected):
                    build_package(self.manifest,[path])

    def test_symlink_outside_rejected(self):
        (self.project/'src').mkdir()
        other=self.base/'outside.py'
        other.write_text('secret')
        try:
            (self.project/'src'/'outside.py').symlink_to(other)
        except OSError:
            self.skipTest('symlinks not available in this environment')
        with self.assertRaises(ExportRejected):
            build_package(self.manifest,['src/outside.py'])

    def test_missing_docs_are_reported_not_fabricated(self):
        (self.project/'SOURCE_MAP.md').unlink()
        members,_=build_package(self.manifest)
        self.assertNotIn('SOURCE_MAP.md',members)
        report=json.loads(members['EXPORT_REPORT.json'])
        self.assertIn('SOURCE_MAP.md',report['missing_docs'])

    def test_generic_skill_fallback(self):
        (self.project/'ai/SKILL.md').unlink()
        members,_=build_package(self.manifest)
        self.assertIn(b'name: project-capsule',members['SKILL.md'])
        report=json.loads(members['EXPORT_REPORT.json'])
        self.assertIn('generic skill fallback',next(x['origin'] for x in report['members'] if x['name']=='SKILL.md'))

    def test_no_overwrite_without_explicit_flag(self):
        self.output.write_bytes(b'my old zip')
        with self.assertRaises(ExportRejected):
            export(self.manifest,self.output)
        self.assertEqual(b'my old zip',self.output.read_bytes())
        export(self.manifest,self.output,overwrite=True)
        self.assertNotEqual(b'my old zip',self.output.read_bytes())

    def test_export_failure_does_not_modify_existing(self):
        self.output.write_bytes(b'original')
        with mock.patch('zipfile.ZipFile.writestr', side_effect=OSError('simulated disk failure')):
            with self.assertRaises(OSError):
                export(self.manifest,self.output,overwrite=True)
        self.assertEqual(b'original',self.output.read_bytes())
        self.assertEqual([],list(self.base.glob('.capsule-ai-*')))

    def test_cli_requires_consent(self):
        self.assertEqual(2,main(['export','--manifest',str(self.manifest),'--output',str(self.output)]))
        self.assertFalse(self.output.exists())
        self.assertEqual(0,main(['export','--manifest',str(self.manifest),'--output',str(self.output),'--yes']))
        self.assertTrue(self.output.exists())

    def test_report_contains_no_absolute_paths(self):
        members,_=build_package(self.manifest)
        for name, content in members.items():
            self.assertNotIn(str(self.base).encode(),content,name)

    def test_missing_archive_targets_are_not_claimed_available(self):
        data=json.loads(self.manifest.read_text())
        data['files'].append({'id':'missing-source','path':'unknown/foobar.zip','role':'archive','presence':'unknown'})
        self.manifest.write_text(json.dumps(data,ensure_ascii=False))
        members,preview=build_package(self.manifest)
        self.assertEqual(1,preview['physically_unavailable'])
        report=json.loads(members['PRESENCE_REPORT.json'])
        self.assertFalse(report['entries'][-1]['available'])
        self.assertEqual('unknown',report['entries'][-1]['recorded_presence'])

if __name__=='__main__':
    unittest.main()

class NestedPortableCreateTests(unittest.TestCase):
    def test_portable_project_can_create_another_project(self):
        # Running a self-contained Capsule must not require the outer distribution tree.
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            first=create(root/'one', 'First')
            tool_script=first/'tools'/'new_project.py'
            import subprocess
            result=subprocess.run([sys.executable,str(tool_script),str(root/'two'),'--name','Second'],
                                  cwd=root, capture_output=True,text=True,timeout=20)
            self.assertEqual(0,result.returncode,result.stderr)
            self.assertTrue((root/'two/ai/SKILL.md').is_file())
            self.assertTrue((root/'two/tools/handoff.py').is_file())
