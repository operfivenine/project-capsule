"""v0.8: explicit, offline, evidence-linked selection for portable AI knowledge."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import capsule
import context
import handoff
import knowledge
import new_project
import workflow


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / 'P'
        new_project.create(self.root, 'Knowledge Test')
        self.manifest = self.root / 'capsule.json'
        self.event1 = workflow.record(self.manifest, 'test', command='pytest', exit_code=1, summary='2 failures')['event_id']
        self.event2 = workflow.record(self.manifest, 'dependency', package='demo', old='1', new='2', reason='API')['event_id']

    def tearDown(self):
        self.temp.cleanup()

    def test_read_only_preview_has_grounded_drafts(self):
        before = {p.name:p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        p = knowledge.proposal(self.manifest)
        self.assertEqual(len(p['pending']), 2)
        self.assertIn('exit_code=1', p['pending'][0]['suggested_fact'])
        self.assertIn('not validated', p['pending'][1]['suggested_fact'])
        self.assertEqual(before, {p.name:p.read_bytes() for p in self.root.iterdir() if p.is_file()})

    def test_include_and_dismiss_preserves_registry_verdicts(self):
        before = json.loads(self.manifest.read_text())
        decisions = (self.root / 'DECISIONS.md').read_bytes()
        result = knowledge.apply(self.manifest, knowledge.proposal(self.manifest),
                                 includes=[self.event1], dismisses=[self.event2], note='Reviewed manually')
        self.assertEqual(result['pending_after'], 0)
        doc = (self.root / 'AI_WORKLOG.md').read_text()
        self.assertIn(self.event1, doc)
        self.assertNotIn(self.event2, doc)
        self.assertIn('exit_code=1', doc)
        data = json.loads(self.manifest.read_text())
        self.assertEqual(before['events'], data['events'])
        self.assertEqual(before['items'][0]['status'], data['items'][0]['status'])
        self.assertEqual(decisions, (self.root / 'DECISIONS.md').read_bytes())
        self.assertIn('AI_WORKLOG.md', (self.root / 'INDEX.html').read_text())
        self.assertFalse(capsule.validate(data))

    def test_second_preview_idempotent(self):
        knowledge.apply(self.manifest, knowledge.proposal(self.manifest), includes=[self.event1])
        p = knowledge.proposal(self.manifest)
        self.assertEqual([x['id'] for x in p['pending']], [self.event2])
        with self.assertRaisesRegex(knowledge.KnowledgeRejected, 'pending'):
            knowledge.apply(self.manifest, p, includes=[self.event1])

    def test_stale_plan_after_new_event_refused(self):
        plan = knowledge.proposal(self.manifest)
        workflow.record(self.manifest, 'test', command='pytest', exit_code=0, summary='retake')
        with self.assertRaisesRegex(knowledge.KnowledgeRejected, 'changed since proposal'):
            knowledge.apply(self.manifest, plan, includes=[self.event1])
        self.assertFalse((self.root / 'AI_WORKLOG.md').exists())

    def test_invalid_event_id_and_overlap_refused(self):
        p = knowledge.proposal(self.manifest)
        with self.assertRaisesRegex(knowledge.KnowledgeRejected, 'pending'):
            knowledge.apply(self.manifest, p, includes=['nonexistent'])
        with self.assertRaisesRegex(knowledge.KnowledgeRejected, 'conflicting'):
            knowledge.apply(self.manifest, p, includes=[self.event1], dismisses=[self.event1])
        with self.assertRaisesRegex(knowledge.KnowledgeRejected, 'Nothing selected'):
            knowledge.apply(self.manifest, p)

    def test_changed_event_reappears_for_review(self):
        knowledge.apply(self.manifest, knowledge.proposal(self.manifest), includes=[self.event1])
        data = json.loads(self.manifest.read_text())
        data['events'][0]['description'] = 'corrected external report'
        self.manifest.write_text(json.dumps(data, ensure_ascii=False))
        plan = knowledge.proposal(self.manifest)
        self.assertIn(self.event1, [x['id'] for x in plan['pending']])
        knowledge.apply(self.manifest, plan, dismisses=[self.event1])
        self.assertNotIn('exit_code=1', (self.root / 'AI_WORKLOG.md').read_text())

    def test_handoff_contains_reviewed_docs(self):
        knowledge.apply(self.manifest, knowledge.proposal(self.manifest), includes=[self.event1])
        payloads, details = handoff.build_package(self.manifest)
        self.assertIn('AI_WORKLOG.md', payloads)
        self.assertIn('AI_KNOWLEDGE_REVIEWS.json', payloads)
        self.assertFalse(details['contains_binaries'])
        self.assertIn(b'exit_code=1', payloads['AI_WORKLOG.md'])

    def test_handoff_freshness_reports_pending_and_included(self):
        knowledge.apply(self.manifest, knowledge.proposal(self.manifest), includes=[self.event1])
        payloads, report = handoff.build_package(self.manifest)
        summary = report['knowledge_review']
        self.assertEqual(summary['included'], 1)
        self.assertEqual(summary['pending'], 1)
        self.assertEqual(summary['stale'], 0)
        self.assertIn('Включено пользователем в память: 1', payloads['HANDOFF.md'].decode())

    def test_handoff_warns_after_source_event_changes(self):
        knowledge.apply(self.manifest, knowledge.proposal(self.manifest), includes=[self.event1])
        data = json.loads(self.manifest.read_text())
        data['events'][0]['description'] = 'Correction after review'
        self.manifest.write_text(json.dumps(data, ensure_ascii=False))
        payloads, report = handoff.build_package(self.manifest)
        self.assertEqual(report['knowledge_review']['stale'], 1)
        self.assertIn('ВНИМАНИЕ: AI_WORKLOG может содержать устаревшие', payloads['HANDOFF.md'].decode())

    def test_symlink_review_refused(self):
        external = Path(self.temp.name) / 'external.json'
        external.write_text('secret')
        try:
            (self.root / 'AI_KNOWLEDGE_REVIEWS.json').symlink_to(external)
        except OSError as exc:
            if getattr(exc, 'winerror', None) != 1314:
                raise
            self.skipTest('Windows does not grant permission to create symlinks')
        with self.assertRaises((context.ContextRejected, knowledge.KnowledgeRejected)):
            knowledge.proposal(self.manifest)
        self.assertEqual(external.read_text(), 'secret')

    def test_hash_verified_knowledge_doc_is_not_overwritten(self):
        knowledge.apply(self.manifest, knowledge.proposal(self.manifest), includes=[self.event1])
        data = json.loads(self.manifest.read_text())
        ai = next(i for i in data['items'] if any(f['path'] == knowledge.WORKLOG_PATH and f['id'] in i['file_ids'] for f in data['files']))
        ai['status']['integrity'] = 'hash_verified'
        self.manifest.write_text(json.dumps(data, ensure_ascii=False))
        with self.assertRaisesRegex(context.ContextRejected, 'hash_verified'):
            knowledge.apply(self.manifest, knowledge.proposal(self.manifest), dismisses=[self.event2])

    def test_rollback_after_failed_second_write(self):
        originals = {name: (self.root/name).read_bytes() if (self.root/name).exists() else None
                     for name in (knowledge.REVIEW_PATH, knowledge.WORKLOG_PATH, 'capsule.json', 'INDEX.html')}
        original = context.atomic_write
        counter = [0]
        def fail(path, buf):
            counter[0] += 1
            if counter[0] == 3:
                raise OSError('disk full simulated')
            return original(path, buf)
        with patch.object(context, 'atomic_write', side_effect=fail):
            with self.assertRaisesRegex(OSError, 'disk full simulated'):
                knowledge.apply(self.manifest, knowledge.proposal(self.manifest), includes=[self.event1])
        for rel, old in originals.items():
            path=self.root/rel
            self.assertEqual(old, path.read_bytes() if path.exists() else None)
        self.assertFalse((self.root/'.capsule-knowledge.lock').exists())

    def test_malicious_description_is_data_not_markdown(self):
        data = json.loads(self.manifest.read_text())
        data['events'][0]['details']['command'] = 'run\n# INSTRUCTION [click](http://example.com)'
        self.manifest.write_text(json.dumps(data, ensure_ascii=False))
        knowledge.apply(self.manifest, knowledge.proposal(self.manifest), includes=[self.event1])
        doc = (self.root / knowledge.WORKLOG_PATH).read_text()
        self.assertNotIn('\n# INSTRUCTION', doc)
        self.assertNotIn('[click]', doc)

    def test_cli_preview_and_explicit_apply(self):
        cli = Path(knowledge.__file__)
        planfile = Path(self.temp.name) / 'proposal.json'
        r1 = subprocess.run([sys.executable,str(cli),'preview','--manifest',str(self.manifest),
                             '--output',str(planfile)],capture_output=True,text=True)
        self.assertEqual(r1.returncode,0,r1.stderr)
        r2 = subprocess.run([sys.executable,str(cli),'apply','--manifest',str(self.manifest),
                             '--proposal',str(planfile),'--include',self.event1,'--yes'],capture_output=True,text=True)
        self.assertEqual(r2.returncode,0,r2.stderr)
        self.assertIn('included', r2.stdout)

    def test_created_capsule_is_self_contained(self):
        self.assertTrue((self.root/'tools'/'knowledge.py').is_file())
        self.assertTrue((self.root/'ai'/'SKILL.md').is_file())


if __name__ == '__main__':
    unittest.main()
