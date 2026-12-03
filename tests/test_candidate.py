import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import capsule
import importer
import new_project
import workflow


class CandidateRegressions(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = new_project.create(Path(scratch.name) / 'Project', 'Candidate')
        self.manifest = self.root / 'capsule.json'

    def test_import_and_workflow_respect_organization_lock(self):
        archive = self.root.parent / 'test.zip'
        with zipfile.ZipFile(archive, 'w') as zf:
            zf.writestr('readme.txt', 'test')
        plan = importer.preview(archive, self.manifest)
        lock = self.root / '.capsule-intelligence.lock'
        lock.touch()
        before = self.manifest.read_bytes()
        with self.assertRaises(importer.ImportRejected):
            importer.commit(plan)
        self.assertEqual(before, self.manifest.read_bytes())
        with self.assertRaises(workflow.WorkflowRejected):
            workflow.record(self.manifest, 'test', command='test', exit_code=0)
        self.assertTrue(lock.exists())

    def test_inflight_run_rejects_concurrent_replay_before_launch(self):
        argv = [sys.executable, '-c', 'print(1)']
        calls = []
        def execute(*args, **kwargs):
            calls.append(args)
            if len(calls) == 1:
                with self.assertRaises(workflow.WorkflowRejected):
                    workflow.run(self.manifest, 'test', argv, event_key='shared')
            return subprocess.CompletedProcess(argv, 0)
        with patch('workflow.subprocess.run', side_effect=execute):
            workflow.run(self.manifest, 'test', argv, event_key='shared')
            replay = workflow.run(self.manifest, 'test', argv, event_key='shared')
        self.assertTrue(replay['duplicate'])
        self.assertEqual(1, len(calls))

    def test_title_and_description_keep_template_markers_literal(self):
        data = json.loads(self.manifest.read_bytes())
        data['project']['name'] = '@@STATIC@@'
        data['items'][0]['description'] = '@@DATA@@ </script><script>alert(1)</script>'
        page = capsule.page(capsule.augment(data, self.root))
        self.assertIn('<title>@@STATIC@@', page)
        self.assertIn('@@DATA@@ &lt;/script&gt;', page)
        self.assertNotIn('<script>alert(1)</script>', page)

    def test_invalid_manifest_returns_diagnostics(self):
        data = json.loads(self.manifest.read_bytes())
        data['files'][0]['id'] = []
        data['files'][0]['category'] = {}
        data['items'][0]['status']['channel'] = []
        data['events'].append({'id': 'bad-source', 'kind': 'test', 'source': None})
        self.assertGreaterEqual(len(capsule.validate(data)), 4)

    def test_zip_nul_is_rejected_before_truncation(self):
        archive = self.root.parent / 'test.zip'
        with zipfile.ZipFile(archive, 'w') as zf:
            zf.writestr('badXname.txt', 'test')
        archive.write_bytes(archive.read_bytes().replace(b'badXname.txt', b'bad\x00name.txt'))
        with self.assertRaises(importer.ImportRejected):
            importer.preview(archive, self.manifest)
    def test_handoff_cannot_overwrite_registered_archive(self):
        import handoff
        archive = self.root.parent / 'test.zip'
        with zipfile.ZipFile(archive, 'w') as zf:
            zf.writestr('readme.txt', 'test')
        importer.commit(importer.preview(archive, self.manifest, keep_source=True))
        data = json.loads(self.manifest.read_bytes())
        path = self.root / next(f['path'] for f in data['files'] if f['role'] == 'original_archive')
        before = path.read_bytes()
        with self.assertRaises(handoff.ExportRejected):
            handoff.export(self.manifest, path, overwrite=True)
        self.assertEqual(before, path.read_bytes())
