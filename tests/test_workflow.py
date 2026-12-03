"""v0.7 end-to-end workflow events and explicit command capture."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / 'tools'))
import capsule
from new_project import create
import workflow
from handoff import build_package


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'project'
        create(self.root, 'Event-driven project')
        self.manifest = self.root / 'capsule.json'
        self.before_status = self.state()['items'][0]['status'].copy()

    def state(self):
        return json.loads(self.manifest.read_text(encoding='utf-8'))

    def test_dependency_and_declared_test_record_in_catalog(self):
        # The first operation is intentionally only a declaration from caller.
        dep = workflow.record(self.manifest, 'dependency', package='requests', old='2.31', new='2.32',
                              reason='Fix security issue', event_key='requests-upgrade')
        (self.root / 'test-report.txt').write_text('4 passed', encoding='utf-8')
        test = workflow.record(self.manifest, 'test', command='python -m unittest discover', exit_code=0,
                               summary='4 passed', log='test-report.txt')
        self.assertFalse(dep['duplicate'])
        self.assertNotEqual(dep['event_id'], test['event_id'])
        self.assertEqual(2, len(self.state()['events']))
        self.assertEqual('declared_by_caller', self.state()['events'][1]['source']['verification'])
        self.assertEqual(self.before_status, self.state()['items'][0]['status'])
        page = (self.root / 'INDEX.html').read_text(encoding='utf-8')
        self.assertIn('requests', page)
        self.assertIn('test-report.txt', page)
        self.assertIn('Отчёт/лог', page)
        self.assertIn('Код завершения получен CLI', page)  # script supports captured records
        self.assertIn('static-events', page)
        self.assertEqual([], capsule.validate(self.state()))

    def test_run_capture_failing_and_successful(self):
        ok = workflow.run(self.manifest, 'test', [sys.executable, '-c', 'print("PASS")'], summary='smoke')
        self.assertEqual(0, ok['exit_code'])
        self.assertIn('PASS', (self.root / ok['log_path']).read_text())
        error = workflow.run(self.manifest, 'build', [sys.executable, '-c', 'import sys; print("BAD"); sys.exit(7)'], summary='broken')
        self.assertEqual(7, error['exit_code'])
        self.assertIn('BAD', (self.root / error['log_path']).read_text())
        events = self.state()['events']
        self.assertEqual(['passed', 'failed'], [x['result'] for x in events])
        self.assertTrue(all(e['source']['verification'] == 'tool_captured' for e in events))
        self.assertEqual(self.before_status, self.state()['items'][0]['status'])
        self.assertTrue((self.root / 'INDEX.html').exists())
        self.assertIn('workflow-failed', (self.root / 'INDEX.html').read_text())

    def test_run_through_project_directory_alias(self):
        alias = self.root.parent / 'project-alias'
        try:
            alias.symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest('Directory symlinks are unavailable')
        result = workflow.run(alias / 'capsule.json', 'test',
                              [sys.executable, '-c', 'print("alias works")'])
        self.assertEqual(0, result['exit_code'])
        self.assertIn('alias works', (self.root / result['log_path']).read_text())

    def test_idempotent_key_and_conflict(self):
        a = workflow.record(self.manifest, 'dependency', package='one', old='1', new='2', event_key='upgrade-1')
        b = workflow.record(self.manifest, 'dependency', package='one', old='1', new='2', event_key='upgrade-1')
        self.assertEqual(a['event_id'], b['event_id'])
        self.assertTrue(b['duplicate'])
        self.assertEqual(1, len(self.state()['events']))
        with self.assertRaises(workflow.WorkflowRejected):
            workflow.record(self.manifest, 'dependency', package='one', old='1', new='3', event_key='upgrade-1')
        self.assertEqual(1, len(self.state()['events']))

    def test_reject_unsafe_log_and_missing_item(self):
        for p in ('../escape.log', '/tmp/escape.log', 'http://site/log', 'foo\\bar'):
            with self.subTest(p=p), self.assertRaises(workflow.WorkflowRejected):
                workflow.record(self.manifest, 'test', command='echo hello', exit_code=1, log=p)
        with self.assertRaises(workflow.WorkflowRejected):
            workflow.record(self.manifest, 'test', command='echo hello', exit_code=0, item_id='not-existent')
        self.assertFalse(self.state()['events'])
        self.assertFalse((self.root / '.capsule-workflow.lock').exists())

    def test_failure_during_site_build_restores_registry(self):
        original = self.manifest.read_bytes()
        site = (self.root / 'INDEX.html').read_bytes()
        with mock.patch.object(workflow.capsule, 'page', side_effect=RuntimeError('render failed')):
            with self.assertRaises(RuntimeError):
                workflow.record(self.manifest, 'dependency', package='abc', old='1', new='2')
        self.assertEqual(original, self.manifest.read_bytes())
        self.assertEqual(site, (self.root / 'INDEX.html').read_bytes())
        self.assertFalse((self.root / '.capsule-workflow.lock').exists())

    def test_lock_prevents_conflicting_record(self):
        lock = self.root / '.capsule-import.lock'
        lock.write_text('x')
        with self.assertRaises(workflow.WorkflowRejected):
            workflow.record(self.manifest, 'dependency', package='abc', old='1', new='2')
        lock.unlink()

    def test_handoff_tells_other_model_about_failed_test(self):
        workflow.record(self.manifest, 'test', command='pytest', exit_code=1, summary='2 failed')
        bundle, report = build_package(self.manifest)
        summary = bundle['HANDOFF.md'].decode('utf-8')
        self.assertIn('test · failed', summary)
        self.assertIn('2 failed', summary)
        self.assertEqual('failed', json.loads(bundle['capsule.json'])['events'][-1]['result'])

    def test_external_cli_run_returns_failure_code_and_records_event(self):
        process = subprocess.run([sys.executable, str(HERE / 'tools/workflow.py'), 'run', 'test',
                                  '--manifest', str(self.manifest), '--', sys.executable, '-c', 'import sys;sys.exit(5)'],
                                 capture_output=True, text=True)
        self.assertEqual(5, process.returncode, process.stderr)
        self.assertEqual(1, len(self.state()['events']))
        self.assertEqual(5, self.state()['events'][0]['details']['exit_code'])

    def test_run_event_key_does_not_execute_twice(self):
        code='from pathlib import Path; p=Path("counter.txt"); p.write_text(p.read_text()+"x" if p.exists() else "x")'
        argv=[sys.executable,'-c',code]
        first=workflow.run(self.manifest,'test',argv,event_key='once-run')
        again=workflow.run(self.manifest,'test',argv,event_key='once-run')
        self.assertFalse(first['duplicate'])
        self.assertTrue(again['duplicate'])
        self.assertEqual('x',(self.root/'counter.txt').read_text())
        self.assertEqual(1,len(self.state()['events']))

    def test_workflow_present_in_new_project_and_nested_portability(self):
        self.assertTrue((self.root/'tools/workflow.py').is_file())
        nested=self.root/'new capsule'
        sys.path.insert(0,str(self.root/'tools'))
        import importlib.util
        spec=importlib.util.spec_from_file_location('portable_new_project',self.root/'tools/new_project.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        mod.create(nested,'Nested')
        self.assertTrue((nested/'tools/workflow.py').is_file())
        self.assertEqual([],capsule.validate(json.loads((nested/'capsule.json').read_text())))

    def test_run_event_key_does_not_execute_twice(self):
        command = [sys.executable, '-c',
                   'from pathlib import Path; p=Path("counter.txt"); p.write_text(p.read_text()+"X" if p.exists() else "X")']
        first = workflow.run(self.manifest, 'test', command, event_key='single-execution', summary='counter')
        second = workflow.run(self.manifest, 'test', command, event_key='single-execution', summary='counter')
        self.assertFalse(first['duplicate'])
        self.assertTrue(second['duplicate'])
        self.assertEqual('X', (self.root / 'counter.txt').read_text())
        self.assertEqual(first['log_path'], second['log_path'])
        self.assertEqual(1, len(self.state()['events']))
        with self.assertRaises(workflow.WorkflowRejected):
            workflow.run(self.manifest, 'test', command, event_key='single-execution', summary='changed')
        self.assertEqual('X', (self.root / 'counter.txt').read_text())

    def test_missing_executable_still_recorded_as_failure(self):
        out = workflow.run(self.manifest, 'test', ['__no_such_executable_projectcapsule__'])
        self.assertEqual(127, out['exit_code'])
        self.assertEqual('failed', self.state()['events'][-1]['result'])

    def test_html_escapes_workflow_notes(self):
        value = '</script><img src=x onerror=alert(1)>'
        workflow.record(self.manifest, 'dependency', package=value, old='1', new='2')
        page = (self.root / 'INDEX.html').read_text(encoding='utf-8')
        self.assertNotIn(value, page)
        self.assertIn('\\u003c/script', page)


if __name__ == '__main__':
    unittest.main()
