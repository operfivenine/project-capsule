"""v0.7: verified, user-confirmed, offline synchronization of AI knowledge index."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import capsule
import context
import new_project
import handoff


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'Capsule'
        new_project.create(self.root, 'Тестируемый проект')
        self.manifest = self.root / 'capsule.json'

    def tearDown(self):
        self.tmp.cleanup()

    def test_preview_is_read_only(self):
        snapshot = {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        plan = context.preview(self.manifest)
        self.assertTrue(plan['changed_docs'])
        self.assertEqual(snapshot, {p.name: p.read_bytes() for p in self.root.iterdir() if p.is_file()})
        self.assertFalse((self.root / 'AI_CONTEXT_REVIEW.md').exists())

    def test_confirmed_apply_keeps_human_notes_and_decisions(self):
        notes = '\n## Human note\nThe user approved only test scenario.\n'
        doc = self.root / 'PROJECT_STATE.md'
        doc.write_text(doc.read_text(encoding='utf-8') + notes, encoding='utf-8')
        decision = self.root / 'DECISIONS.md'
        old = decision.read_bytes()
        info = context.apply(context.preview(self.manifest))
        self.assertIn('PROJECT_STATE.md', info['updated_files'])
        self.assertIn(notes, doc.read_text(encoding='utf-8'))
        self.assertIn(context.BEGIN, doc.read_text(encoding='utf-8'))
        self.assertEqual(old, decision.read_bytes())
        self.assertIn('AI_CONTEXT_REVIEW.md', (self.root / 'INDEX.html').read_text(encoding='utf-8'))

    def test_second_preview_is_idempotent(self):
        context.apply(context.preview(self.manifest))
        again = context.preview(self.manifest)
        self.assertFalse(again['changed_docs'])
        self.assertFalse(again['manifest_changed'])
        self.assertEqual(again['changes'], 0)

    def test_manifest_sha_matches_document_bytes(self):
        context.apply(context.preview(self.manifest))
        data = json.loads(self.manifest.read_text(encoding='utf-8'))
        for rel in context.TARGETS:
            file = next(x for x in data['files'] if x['path'] == rel)
            self.assertEqual(file['sha256'], capsule.sha256_file(self.root / rel))
            self.assertEqual(file['size_bytes'], (self.root / rel).stat().st_size)
            self.assertEqual(file['presence'], 'present')
        self.assertFalse(capsule.validate(data))

    def test_manual_edits_outside_markers_survive_later_updates(self):
        context.apply(context.preview(self.manifest))
        p = self.root / 'SOURCE_MAP.md'
        p.write_text('Personal architecture notes\n\n' + p.read_text(encoding='utf-8'), encoding='utf-8')
        context.apply(context.preview(self.manifest))
        self.assertTrue(p.read_text(encoding='utf-8').startswith('Personal architecture notes'))

    def test_refuse_changed_manifest_since_preview(self):
        plan = context.preview(self.manifest)
        self.manifest.write_bytes(self.manifest.read_bytes() + b' ')
        with self.assertRaisesRegex(context.ContextRejected, 'Registry changed'):
            context.apply(plan)
        self.assertFalse((self.root / 'AI_CONTEXT_REVIEW.md').exists())

    def test_refuse_changed_document_since_preview(self):
        plan = context.preview(self.manifest)
        doc = self.root / 'SOURCE_MAP.md'
        doc.write_text('Changed after plan', encoding='utf-8')
        with self.assertRaisesRegex(context.ContextRejected, 'Document changed'):
            context.apply(plan)
        self.assertEqual(doc.read_text(), 'Changed after plan')

    def test_no_acceptance_promotions(self):
        before = json.loads(self.manifest.read_text(encoding='utf-8'))
        context.apply(context.preview(self.manifest))
        after = json.loads(self.manifest.read_text(encoding='utf-8'))
        for item in before['items']:
            renewed = next(i for i in after['items'] if i['id'] == item['id'])
            self.assertEqual(item['status'], renewed['status'])
        self.assertEqual(before['events'], after['events'])

    def test_invalid_managed_markers_rejected(self):
        p = self.root / 'PROJECT_STATE.md'
        p.write_text('xx\n' + context.BEGIN, encoding='utf-8')
        with self.assertRaisesRegex(context.ContextRejected, 'Unbalanced'):
            context.preview(self.manifest)

    def test_reject_symlink_target(self):
        p = self.root / 'PROJECT_STATE.md'
        external = self.root.parent / 'other.md'
        external.write_text('External', encoding='utf-8')
        p.unlink()
        try:
            p.symlink_to(external)
        except OSError as exc:
            if getattr(exc, 'winerror', None) != 1314:
                raise
            self.skipTest('Windows does not grant permission to create symlinks')
        with self.assertRaises(context.ContextRejected):
            context.preview(self.manifest)
        self.assertEqual(external.read_text(), 'External')

    def test_blocks_previously_verified_document(self):
        data = json.loads(self.manifest.read_text(encoding='utf-8'))
        ai = next(i for i in data['items'] if i['id'] == 'bootstrap-ai-bundle')
        ai['status']['integrity'] = 'hash_verified'
        self.manifest.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        with self.assertRaisesRegex(context.ContextRejected, 'hash_verified'):
            context.preview(self.manifest)

    def test_rolls_back_partial_write(self):
        plan = context.preview(self.manifest)
        before = {name: (self.root / name).read_bytes() if (self.root / name).exists() else None
                  for name in (*context.TARGETS, 'capsule.json', 'INDEX.html')}
        original = context.atomic_write
        attempts = [0]
        def fail_middle(path, payload):
            attempts[0] += 1
            if attempts[0] == 2:
                raise OSError('simulated write failure')
            return original(path, payload)
        with patch.object(context, 'atomic_write', side_effect=fail_middle):
            with self.assertRaisesRegex(OSError, 'simulated write failure'):
                context.apply(plan)
        for name, prior in before.items():
            f = self.root / name
            self.assertEqual(prior, f.read_bytes() if f.exists() else None)
        self.assertFalse((self.root / '.capsule-context.lock').exists())

    def test_ai_handoff_includes_review_after_sync(self):
        context.apply(context.preview(self.manifest))
        payloads, report = handoff.build_package(self.manifest)
        self.assertIn('AI_CONTEXT_REVIEW.md', payloads)
        self.assertIn('PROJECT_STATE.md', payloads)
        self.assertIn('DECISIONS.md', payloads)
        self.assertFalse(report['contains_binaries'])

    def test_cannot_start_when_import_locked(self):
        plan = context.preview(self.manifest)
        (self.root / '.capsule-import.lock').write_text('busy')
        with self.assertRaisesRegex(context.ContextRejected, 'Another project update'):
            context.apply(plan)

    def test_generic_manifest_without_ai_collection(self):
        data = json.loads(self.manifest.read_text(encoding='utf-8'))
        data['collections'] = [c for c in data['collections'] if c['id'] != 'ai']
        data['items'] = []
        data['files'] = []
        self.manifest.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        context.apply(context.preview(self.manifest))
        updated = json.loads(self.manifest.read_text(encoding='utf-8'))
        self.assertIn('ai', [c['id'] for c in updated['collections']])
        self.assertTrue(any(i['collection'] == 'ai' for i in updated['items']))
        self.assertEqual(3, len(updated['files']))


if __name__ == '__main__':
    unittest.main()
