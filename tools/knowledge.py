#!/usr/bin/env python3
"""Project Capsule v0.8 — explicit offline review of recorded workflow events.

Preview produces a deterministic, read-only proposal (optionally saved as JSON).
Apply REQUIRES explicit event IDs and a matching proposal from the same unchanged
manifest and review ledger. Only user-selected event facts enter AI_WORKLOG.md.
A dismissed event remains in capsule.json and can be reconsidered after its
source changes. No acceptance/status promotion or DECISIONS.md modification.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

import capsule
import context

REVIEW_PATH = 'AI_KNOWLEDGE_REVIEWS.json'
WORKLOG_PATH = 'AI_WORKLOG.md'
MAX_PROPOSAL = 4 * 1024 * 1024
LOCKS = ('.capsule-import.lock', '.capsule-edit.lock', '.capsule-context.lock', '.capsule-workflow.lock', '.capsule-intelligence.lock')
KINDS = {'build', 'test', 'dependency'}


class KnowledgeRejected(ValueError):
    pass


def _bytes(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')


def _sha(buf):
    return hashlib.sha256(buf).hexdigest()


def _markdown(value, limit=250):
    """Single-line literal-like representation, NOT executable Markdown directives."""
    result = context.safe_text(value, limit)
    for symbol in ('\\', '[', ']', '*', '_', '#', '!', '(', ')'):
        result = result.replace(symbol, ' ')
    return ' '.join(result.split())


def _load(manifest: Path):
    if manifest.name != 'capsule.json' or manifest.is_symlink():
        raise KnowledgeRejected('Expected a real capsule.json file')
    raw, data = context._load(manifest)
    return raw, data


def _reviewed(root: Path):
    p = capsule.locate(root, REVIEW_PATH)
    if p is None:
        raise KnowledgeRejected('Unsafe review ledger path')
    raw = context.read_bytes(p)
    if raw is None:
        return None, {'schema': 'project-capsule-knowledge-v1', 'reviewed': {}}
    try:
        data = json.loads(raw)
    except (UnicodeError, ValueError) as exc:
        raise KnowledgeRejected('Invalid knowledge review ledger') from exc
    if (not isinstance(data, dict) or data.get('schema') != 'project-capsule-knowledge-v1'
            or not isinstance(data.get('reviewed'), dict)):
        raise KnowledgeRejected('Unexpected knowledge review ledger schema')
    for eid, info in data['reviewed'].items():
        if not isinstance(eid, str) or not isinstance(info, dict) or info.get('decision') not in ('include', 'dismiss'):
            raise KnowledgeRejected('Invalid reviewed event entry')
        if not isinstance(info.get('event_sha256'), str) or len(info['event_sha256']) != 64:
            raise KnowledgeRejected('Invalid reviewed event hash')
        if not isinstance(info.get('note'), str) or len(info['note']) > 500:
            raise KnowledgeRejected('Invalid reviewed event note')
    return raw, data


def fingerprint(event):
    return _sha(_bytes(event))


def _draft(event):
    kind = event['kind']
    info = event.get('details') or {}
    if not isinstance(info, dict):
        info = {}
    origin = (event.get('source') or {}).get('verification', 'unknown')
    prefix = 'CLI captured exit code' if origin == 'tool_captured' else 'Caller-declared; unverified'
    if kind in ('build', 'test'):
        code = info.get('exit_code')
        cmd = _markdown(info.get('command', '(не указана)'), 240)
        return (f'{kind.upper()}: {prefix}; exit_code={code}; command={cmd}; '
                f'result={_markdown(event.get("result"), 40)}')
    return ('DEPENDENCY: Caller-declared; not validated against installed packages; '
            f'{_markdown(info.get("package", "?"), 80)}: '
            f'{_markdown(info.get("old_version", "?"), 80)} → '
            f'{_markdown(info.get("new_version", "?"), 80)}; '
            f'reason={_markdown(info.get("reason", "not supplied"), 170)}')


def proposal(manifest: Path):
    manifest = Path(manifest).expanduser().absolute()
    root = manifest.parent
    raw, data = _load(manifest)
    old_review, review_data = _reviewed(root)
    entries = []
    resolved = 0
    for event in data['events']:
        if event.get('kind') not in KINDS:
            continue
        eid = event['id']
        digest = fingerprint(event)
        existing = review_data['reviewed'].get(eid)
        if existing and existing['event_sha256'] == digest:
            resolved += 1
            continue
        entries.append({
            'id': eid, 'kind': event['kind'], 'date': event.get('date', ''),
            'result': event.get('result', 'unknown'),
            'verification': (event.get('source') or {}).get('verification', 'unknown'),
            'event_sha256': digest, 'suggested_fact': _draft(event),
        })
    return {
        'schema': 'project-capsule-knowledge-proposal-v1',
        'manifest_sha256': _sha(raw),
        'review_ledger_sha256': _sha(old_review) if old_review is not None else None,
        'project': data['project']['name'],
        'pending': entries,
        'reviewed_current': resolved,
        'instructions': ('Select event IDs with --include or --dismiss after reading the source events. '
                         'Inclusion is documentation, NOT proof of a successful release or adoption of a decision.'),
    }


def worklog(events, reviews, old):
    """List only explicitly included, unchanged event facts; never infer approvals."""
    lines = [
        '## Рассмотренные факты рабочего процесса', '',
        '> Включение события означает согласие сохранить **запись о событии** в AI-памяти. '
        'Это не приёмка релиза, проверка зависимости или утверждение архитектурного решения.', '',
    ]
    count = 0
    for ev in events:
        row = reviews.get(ev['id'])
        if not row or row['decision'] != 'include' or row['event_sha256'] != fingerprint(ev):
            continue
        count += 1
        lines.extend([
            f'### {_markdown(ev.get("date") or "Дата не указана", 65)} · {_markdown(ev["kind"], 50)}',
            f'- Event ID: `{ev["id"]}`',
            f'- Источник: {_markdown((ev.get("source") or {}).get("verification", "unknown"), 60)}',
            '- Факт из реестра: ' + _draft(ev),
            '- Примечание при рассмотрении: ' + (_markdown(row.get('note'), 450) or 'не указано'),
        ])
        for key in ('artifact_path', 'log_path'):
            if ev.get(key):
                lines.append(f'- {key}: `{_markdown(ev[key], 270)}` (путь в исходной Capsule)')
        lines.append('')
    if not count:
        lines.append('- Пока нет подтверждённых для включения событий.')
    lines += ['', f'Всего включённых актуальных событий: {count}. Остальные события остаются в `capsule.json`.', '']
    return context.managed(old, '\n'.join(lines), 'AI WORKLOG — факты событий после ручного отбора')


def _register(data, payloads):
    # Uses the existing v0.7 registration logic; no changes to verdicts.
    context._sync_records(data, payloads)
    context._ensure_no_verified(data, set(payloads))
    problems = capsule.validate(data)
    if problems:
        raise KnowledgeRejected('Resulting registry invalid: ' + '; '.join(problems[:6]))


def apply(manifest: Path, plan: dict, includes=(), dismisses=(), note=''):
    """Apply an explicit subset of unchanged, pending proposal event IDs."""
    manifest = Path(manifest).expanduser().absolute()
    root = manifest.parent
    includes = list(includes)
    dismisses = list(dismisses)
    if not includes and not dismisses:
        raise KnowledgeRejected('Nothing selected; specify --include or --dismiss')
    if len(includes) != len(set(includes)) or len(dismisses) != len(set(dismisses)) or set(includes) & set(dismisses):
        raise KnowledgeRejected('Duplicate or conflicting event IDs')
    if not isinstance(note, str) or len(note) > 500 or '\x00' in note:
        raise KnowledgeRejected('Note must be plain text under 500 characters')
    if not isinstance(plan, dict) or plan.get('schema') != 'project-capsule-knowledge-proposal-v1':
        raise KnowledgeRejected('Invalid proposal format')
    locks = list(LOCKS)
    for filename in (*locks, '.capsule-knowledge.lock'):
        if (root / filename).exists():
            raise KnowledgeRejected('Another operation is running: ' + filename)
    guard = root / '.capsule-knowledge.lock'
    try:
        fd = os.open(guard, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise KnowledgeRejected('Knowledge review already in progress') from exc
    os.close(fd)
    touched = []
    originals = {}
    try:
        if any((root / lk).exists() for lk in locks):
            raise KnowledgeRejected('Another operation started while taking lock')
        fresh = proposal(manifest)
        if fresh != plan:
            raise KnowledgeRejected('Registry/review changed since proposal; create a fresh preview')
        pending = {entry['id'] for entry in plan['pending']}
        chosen = set(includes) | set(dismisses)
        if not chosen <= pending:
            raise KnowledgeRejected('Selected IDs must be pending events from proposal')
        raw, data = _load(manifest)
        old_review, ledger = _reviewed(root)
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        for eid in includes + dismisses:
            event = next(e for e in data['events'] if e['id'] == eid)
            ledger['reviewed'][eid] = {
                'event_sha256': fingerprint(event),
                'decision': 'include' if eid in includes else 'dismiss',
                'reviewed_at': now,
                'note': context.safe_text(note, 500),
            }
        review_payload = _bytes(ledger)
        current_worklog = context.read_bytes(root / WORKLOG_PATH)
        new_worklog = worklog(data['events'], ledger['reviewed'], current_worklog)
        payloads = {REVIEW_PATH: review_payload, WORKLOG_PATH: new_worklog}
        context._ensure_no_verified(data, set(payloads))
        updated = copy.deepcopy(data)
        _register(updated, payloads)
        manifest_payload = (json.dumps(updated, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        site = root / 'INDEX.html'
        for rel in (*payloads, 'capsule.json', 'INDEX.html'):
            target = capsule.locate(root, rel)
            if target is None or target.is_symlink():
                raise KnowledgeRejected('Unsafe output path ' + rel)
            originals[rel] = context.read_bytes(target) if rel != 'INDEX.html' else (
                site.read_bytes() if site.exists() and site.is_file() else None)
        if originals['capsule.json'] != raw or originals[REVIEW_PATH] != old_review:
            raise KnowledgeRejected('Concurrent change detected; preview again')
        if originals['INDEX.html'] is not None and len(originals['INDEX.html']) > 8 * 1024 * 1024:
            raise KnowledgeRejected('Existing HTML is unexpectedly large')
        for rel, payload in (*payloads.items(), ('capsule.json', manifest_payload)):
            path = root / rel
            if originals[rel] != payload:
                context.atomic_write(path, payload)
                touched.append(rel)
        site_payload = capsule.page(capsule.augment(updated, root, root)).encode('utf-8')
        if originals['INDEX.html'] != site_payload:
            context.atomic_write(site, site_payload)
            touched.append('INDEX.html')
        capsule.sync_library(root)
        return {'included': includes, 'dismissed': dismisses, 'updated': touched,
                'pending_after': len(proposal(manifest)['pending']),
                'decisions_modified': False, 'statuses_modified': False}
    except Exception:
        for rel in reversed(touched):
            path = root / rel
            old = originals[rel]
            if old is None:
                path.unlink(missing_ok=True)
            else:
                context.atomic_write(path, old)
        raise
    finally:
        guard.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation', required=True)
    view = sub.add_parser('preview', help='Read-only event proposals; optionally save plan JSON')
    view.add_argument('--manifest', type=Path, required=True)
    view.add_argument('--output', type=Path, help='Write a portable, explicit proposal JSON (does not modify Capsule)')
    view.add_argument('--format', choices=('text', 'json'), default='text')
    apply_cmd = sub.add_parser('apply', help='Include/dismiss explicitly selected proposal entries')
    apply_cmd.add_argument('--manifest', type=Path, required=True)
    apply_cmd.add_argument('--proposal', type=Path, required=True)
    apply_cmd.add_argument('--include', action='append', default=[], metavar='EVENT_ID')
    apply_cmd.add_argument('--dismiss', action='append', default=[], metavar='EVENT_ID')
    apply_cmd.add_argument('--note', default='')
    apply_cmd.add_argument('--yes', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.operation == 'preview':
            plan = proposal(args.manifest)
            if args.output:
                target = args.output.expanduser().absolute()
                if target.is_symlink() or target.exists():
                    raise KnowledgeRejected('Proposal output must be a new non-symlink file')
                target.write_bytes(_bytes(plan))
            if args.format == 'json':
                print(json.dumps(plan, ensure_ascii=False, indent=2))
            else:
                print('Pending:', len(plan['pending']), 'reviewed:', plan['reviewed_current'])
                for row in plan['pending']:
                    print(f'  {row["id"]} [{row["kind"]} / {row["verification"]}] {row["suggested_fact"]}')
                if args.output:
                    print('Saved proposal:', args.output)
        else:
            if not args.yes:
                raise KnowledgeRejected('Use --yes only after inspecting proposal and selected events')
            target = args.proposal.expanduser().absolute()
            if target.is_symlink() or not target.is_file() or target.stat().st_size > MAX_PROPOSAL:
                raise KnowledgeRejected('Invalid proposal file')
            plan = json.loads(target.read_text(encoding='utf-8'))
            result = apply(args.manifest, plan, args.include, args.dismiss, args.note)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (KnowledgeRejected, context.ContextRejected, OSError, ValueError) as exc:
        print('KNOWLEDGE REJECTED:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    sys.exit(main())
