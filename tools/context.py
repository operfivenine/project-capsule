#!/usr/bin/env python3
"""Project Capsule v0.7: explicit, offline AI-context update proposals.

Preview never writes. Confirmed apply edits ONLY dedicated managed Markdown regions,
tracks their file hashes in the registry, and rebuilds INDEX.html. DECISIONS.md
is always human-authored, never rewritten. No LLM or network is required.
"""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import capsule

BEGIN = '<!-- PROJECT_CAPSULE_GENERATED_V1:BEGIN -->'
END = '<!-- PROJECT_CAPSULE_GENERATED_V1:END -->'
TARGETS = ('PROJECT_STATE.md', 'SOURCE_MAP.md', 'AI_CONTEXT_REVIEW.md')
MAX_DOCUMENT = 3 * 1024 * 1024
MAX_GENERATED = 96 * 1024


class ContextRejected(ValueError):
    pass


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def read_bytes(path: Path) -> bytes | None:
    if path.is_symlink():
        raise ContextRejected('Symlink document is forbidden: ' + str(path))
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_size > MAX_DOCUMENT:
        raise ContextRejected('Context document must be a regular file up to 3 MiB: ' + str(path))
    return path.read_bytes()


def safe_text(value, limit=180):
    """Data from project artifacts is not interpreted as Markdown instructions."""
    value = re.sub(r'[\x00-\x1f\x7f`<>|]', ' ', str(value or ''))
    return re.sub(r'\s+', ' ', value).strip()[:limit]


def inline(value, limit=160):
    return '`' + safe_text(value, limit) + '`'


def managed(original: bytes | None, body: str, title: str):
    """Preserve all unmanaged bytes verbatim when file exists."""
    if original is None:
        prefix = f'# {title}\n\n'.encode()
    else:
        prefix = original
    try:
        raw = prefix.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise ContextRejected(f'Context document must be UTF-8: {title}') from exc
    start_count, end_count = raw.count(BEGIN), raw.count(END)
    if start_count != end_count or start_count > 1:
        raise ContextRejected(f'Unbalanced or duplicate managed markers in {title}')
    if start_count and raw.index(BEGIN) > raw.index(END):
        raise ContextRejected(f'Reversed managed markers in {title}')
    section = BEGIN + '\n' + body.rstrip() + '\n' + END
    if start_count:
        start = raw.index(BEGIN)
        stop = raw.index(END) + len(END)
        new = raw[:start] + section + raw[stop:]
    else:
        new = raw + ('' if raw.endswith('\n\n') else '\n' if raw.endswith('\n') else '\n\n') + section + '\n'
    content = new.encode('utf-8')
    if len(content) > MAX_DOCUMENT:
        raise ContextRejected('Generated document exceeds size limit: ' + title)
    return content


def current_state(data):
    project = data['project']
    items = data['items']
    files = data['files']
    out = [
        '## Автоматический указатель (данные реестра; не протокол испытаний)',
        '',
        '> Этот блок обновляется Project Capsule только после подтверждения. '
        'Статусы ниже — зарегистрированные заявления, не новые результаты проверок.',
        '',
        f'- Проект: {safe_text(project.get("name"))}',
        f'- Описание: {safe_text(project.get("description"), 320) or "не указано"}',
        f'- База по метаданным: {safe_text(project.get("baseline")) or "не указана"}',
        f'- API по метаданным: {safe_text(project.get("api")) or "не указан"}',
        f'- Записей: {len(items)}; файлов: {len(files)}; событий: {len(data["events"])}.',
        '', '### Зарегистрированные статусы',
    ]
    for key in ('channel', 'integrity', 'functional', 'review'):
        counts = Counter(str(i.get('status', {}).get(key, 'unknown')) for i in items)
        values = ', '.join(f'{safe_text(k)}={v}' for k, v in sorted(counts.items()))
        out.append(f'- {key}: {values or "нет объектов"}')
    out.extend(['', '### Объекты проекта (первые 30 в порядке реестра)'])
    for item in items[:30]:
        out.append('- ' + inline(item['id']) + ' · ' + safe_text(item['title']) +
                   ' · версия: ' + safe_text(item.get('version') or 'не указана') +
                   ' · платформа: ' + safe_text(item.get('platform') or 'не указана') +
                   ' · channel=' + safe_text(item.get('status', {}).get('channel', 'unknown')))
    if len(items) > 30:
        out.append(f'- ... ещё {len(items)-30} объектов (полный список: `capsule.json`).')
    out.extend(['', '### Последние зарегистрированные события (до 12)'])
    for event in data['events'][-12:]:
        out.append('- ' + safe_text(event.get('date'), 40) + ' · ' +
                   safe_text(event.get('description') or event.get('kind'), 230))
    if not data['events']:
        out.append('- История пока пуста.')
    out.extend(['', 'Важное: актуальная рабочая база, результаты тестов и принятые решения '
                'подтверждаются человеком отдельно, в ручных разделах документа и `DECISIONS.md`.', ''])
    return '\n'.join(out)


def source_map(data):
    out = ['## Автоматический указатель объектов и файлов', '',
           'Это **навигация по реестру**, не утверждение о содержимом или наличии файлов.', '']
    collections = {c['id']: c['title'] for c in data['collections']}
    for col_id, col_title in collections.items():
        entries = [i for i in data['items'] if i['collection'] == col_id]
        if entries:
            out.append(f'- {safe_text(col_title)}: {len(entries)} объектов')
    out.extend(['', '### Пути в реестре (до 100)'])
    for f in data['files'][:100]:
        out.append('- ' + inline(f['path'], 260) + ' · id=' + inline(f['id']) +
                   ' · роль: ' + safe_text(f.get('role') or 'не указана', 65))
    if len(data['files']) > 100:
        out.append(f'- ... ещё {len(data["files"])-100} записей — см. `capsule.json`.')
    out.extend(['', 'При необходимости прочитайте нужные исходники отдельно. '
                'Не делайте выводов об архитектуре только из названий файлов.', ''])
    return '\n'.join(out)


def review_notes(data):
    events = data['events'][-12:]
    out = [
        '## Предложения для проверки человеком', '',
        '**Это не список принятых решений.** Генератор не изменяет `DECISIONS.md`, '
        'не проводит тесты и не объявляет версии стабильными.', '',
        '### События, заслуживающие просмотра',
    ]
    if not events:
        out.append('- Зарегистрированных событий пока нет.')
    for e in events:
        kind = safe_text(e.get('kind') or 'unknown', 60)
        summary = safe_text(e.get('description') or '', 240)
        out.append('- [ ] ' + safe_text(e.get('date') or 'дата не указана', 40) +
                   ' · ' + kind + ' · ' + summary)
    out.extend(['', '### Вопросы качества данных'])
    pending = [x for x in data['items'] if x['status'].get('review') in ('unreviewed', 'changes_requested')]
    unknown = [x for x in data['items'] if x['status'].get('functional') == 'not_tested']
    out.append(f'- Без итоговой приёмки по реестру: {len(pending)} объектов.')
    out.append(f'- Без зарегистрированного функционального теста: {len(unknown)} объектов.')
    out.extend(['', 'Если событие означает архитектурное решение, зафиксируйте его '
                '**вручную** в `DECISIONS.md` с датой и основанием. '
                'Отсутствие записи в этом списке не доказывает отсутствие проблем.', ''])
    return '\n'.join(out)


def _load(manifest: Path):
    if manifest.name != 'capsule.json' or manifest.is_symlink():
        raise ContextRejected('Expected non-symlink capsule.json in root')
    try:
        raw = manifest.read_bytes()
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContextRejected('Cannot read registry JSON') from exc
    errors = capsule.validate(data)
    if errors:
        raise ContextRejected('Registry invalid: ' + '; '.join(errors[:6]))
    return raw, data


def _sync_records(data, updates):
    """Link generated documents to the AI collection without changing old verdicts."""
    files_by_path = {f['path']: f for f in data['files']}
    if 'ai' not in {c['id'] for c in data['collections']}:
        data['collections'].append({'id': 'ai', 'title': 'Для ИИ'})
    ai_item = next((i for i in data['items'] if i['collection'] == 'ai' and i['type'] == 'documentation'), None)
    if ai_item is None:
        iid = 'capsule-ai-context'
        if iid in {i['id'] for i in data['items']}:
            raise ContextRejected('Reserved item id is occupied; edit conflict manually')
        ai_item = {'id': iid, 'title': 'Контекст проекта для ИИ', 'type': 'documentation',
                   'collection': 'ai', 'description': 'Состояние, карта файлов и список на рассмотрение',
                   'file_ids': [], 'status': {'channel': 'unknown', 'integrity': 'hash_recorded',
                                             'functional': 'not_tested', 'review': 'unreviewed'}}
        data['items'].append(ai_item)
    current_ids = {f['id'] for f in data['files']}
    for rel, payload in updates.items():
        record = files_by_path.get(rel)
        if record is None:
            fid = 'capsule-context-' + rel.rsplit('.', 1)[0].lower().replace('_', '-')
            if fid in current_ids:
                raise ContextRejected('Reserved file id is occupied; edit conflict manually')
            record = {'id': fid, 'path': rel, 'role': 'AI context',
                      'display_name': rel, 'presence': 'present',
                      'source': {'kind': 'generated_context'}}
            data['files'].append(record)
            current_ids.add(fid)
        record['size_bytes'] = len(payload)
        record['sha256'] = digest(payload)
        record['presence'] = 'present'
        if record['id'] not in ai_item['file_ids']:
            ai_item['file_ids'].append(record['id'])


def _ensure_no_verified(data, paths):
    for item in data['items']:
        if item.get('status', {}).get('integrity') == 'hash_verified':
            file_map = {f['id']: f['path'] for f in data['files']}
            if any(file_map.get(fid) in paths for fid in item.get('file_ids', [])):
                raise ContextRejected('Cannot rewrite a document in an item marked hash_verified: ' + item['id'])


def preview(manifest: Path):
    manifest = Path(manifest).expanduser().resolve()
    root = manifest.parent
    raw, data = _load(manifest)
    _ensure_no_verified(data, set(TARGETS))
    # Normalize document registrations before rendering counts and source paths.
    # Otherwise first apply would change its own count and require a second update.
    modified = copy.deepcopy(data)
    _sync_records(modified, {rel: b'' for rel in TARGETS})
    originals = {}
    sections = {'PROJECT_STATE.md': current_state(modified), 'SOURCE_MAP.md': source_map(modified),
                'AI_CONTEXT_REVIEW.md': review_notes(modified)}
    proposed = {}
    changes = {}
    for rel, text in sections.items():
        path = capsule.locate(root, rel)
        if path is None:
            raise ContextRejected('Unsafe context path: ' + rel)
        old = read_bytes(path)
        originals[rel] = digest(old) if old is not None else None
        new = managed(old, text, rel)
        if len(new) > MAX_GENERATED and old is None:
            raise ContextRejected('Generated document is unexpectedly large: ' + rel)
        proposed[rel] = new
        if old != new:
            old_lines = old.decode('utf-8').splitlines(keepends=True) if old else []
            new_lines = new.decode('utf-8').splitlines(keepends=True)
            changes[rel] = ''.join(difflib.unified_diff(old_lines, new_lines, fromfile='before/' + rel,
                                                        tofile='after/' + rel, n=3))
    _sync_records(modified, proposed)
    errors = capsule.validate(modified)
    if errors:
        raise ContextRejected('Proposed context would invalidate manifest: ' + '; '.join(errors[:6]))
    manifest_bytes = (json.dumps(modified, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    # Only these paths are modified, no cleanup or deletion.
    return {'manifest': str(manifest), 'root': str(root), 'base_sha256': digest(raw),
            'document_sha256': originals, 'documents': proposed, 'changed_docs': changes,
            'next_manifest': manifest_bytes, 'manifest_changed': manifest_bytes != raw,
            'pending_events': len(data['events'][-12:]), 'registered_files': len(data['files']),
            'changes': len(changes) + int(manifest_bytes != raw),
            'proposed_paths': sorted(changes) + (['capsule.json', 'INDEX.html'] if changes or manifest_bytes != raw else [])}


def atomic_write(path: Path, content: bytes):
    """Atomic per-file, not power-loss atomic across the whole group."""
    fd, name = tempfile.mkstemp(prefix='.capsule-context-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def apply(plan: dict):
    root, manifest = Path(plan['root']).resolve(), Path(plan['manifest']).resolve()
    if manifest != root / 'capsule.json':
        raise ContextRejected('Context update must use capsule.json in project root')
    for rel in (*TARGETS, 'INDEX.html'):
        p = capsule.locate(root, rel)
        if p is None or p.is_symlink():
            raise ContextRejected('Unsafe target: ' + rel)
    for lock in ('.capsule-import.lock', '.capsule-edit.lock', '.capsule-workflow.lock', '.capsule-knowledge.lock', '.capsule-intelligence.lock'):
        if (root / lock).exists():
            raise ContextRejected('Another project update is in progress')
    guard = root / '.capsule-context.lock'
    try:
        fd = os.open(guard, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise ContextRejected('Context update is already running (or lock was abandoned)') from exc
    os.close(fd)
    originals = {}
    touched = []
    try:
        if any((root / lock).exists() for lock in ('.capsule-import.lock', '.capsule-edit.lock', '.capsule-workflow.lock', '.capsule-knowledge.lock', '.capsule-intelligence.lock')):
            raise ContextRejected('Concurrent editor/import started')
        if digest(manifest.read_bytes()) != plan['base_sha256']:
            raise ContextRejected('Registry changed since preview. Preview again.')
        for rel, before_hash in plan['document_sha256'].items():
            prev = read_bytes(root / rel)
            if (digest(prev) if prev is not None else None) != before_hash:
                raise ContextRejected('Document changed since preview: ' + rel)
        # Rebuild plan to guard against mutated/untrusted plan objects.
        fresh = preview(manifest)
        if (fresh['next_manifest'] != plan['next_manifest'] or
                fresh['documents'] != plan['documents']):
            raise ContextRejected('Proposal changed since preview')
        targets = dict(plan['documents'])
        targets['capsule.json'] = plan['next_manifest']
        site = root / 'INDEX.html'
        old_site = read_bytes(site)  # check for symlinks, type and reasonable size
        if old_site is not None and len(old_site) > MAX_DOCUMENT:
            raise ContextRejected('Generated site too big to replace safely')
        originals['INDEX.html'] = old_site
        data = json.loads(plan['next_manifest'])
        # Site is rendered AFTER writing docs so file availability in links is accurate.
        for rel in TARGETS:
            path = root / rel
            old = read_bytes(path)
            originals[rel] = old
            if old != targets[rel]:
                atomic_write(path, targets[rel]); touched.append(rel)
        old_manifest = manifest.read_bytes()
        originals['capsule.json'] = old_manifest
        if old_manifest != targets['capsule.json']:
            atomic_write(manifest, targets['capsule.json']); touched.append('capsule.json')
        site_bytes = capsule.page(capsule.augment(data, root, root)).encode('utf-8')
        if old_site != site_bytes:
            atomic_write(site, site_bytes); touched.append('INDEX.html')
        capsule.sync_library(root)
        return {'updated_files': touched, 'project': data['project']['name'],
                'context_files': list(TARGETS), 'no_decisions_modified': True}
    except Exception:
        # Roll back files we actually touched. Ordinary process errors only.
        for rel in reversed(touched):
            old = originals.get(rel)
            p = root / rel
            if old is None:
                p.unlink(missing_ok=True)
            else:
                atomic_write(p, old)
        raise
    finally:
        guard.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('preview', 'apply'))
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--format', choices=('diff', 'json'), default='diff')
    parser.add_argument('--yes', action='store_true')
    args = parser.parse_args(argv)
    try:
        plan = preview(args.manifest)
        if args.command == 'preview':
            if args.format == 'json':
                info = {k: v for k, v in plan.items() if k not in ('documents', 'next_manifest')}
                print(json.dumps(info, ensure_ascii=False, indent=2))
            else:
                print(f'{len(plan["changed_docs"])} документов с изменениями; registry изменится: {plan["manifest_changed"]}')
                print('\n'.join(plan['changed_docs'].values()) or 'Нет изменений в текстовых разделах.')
        else:
            if not args.yes:
                raise ContextRejected('Apply requires --yes after preview')
            print(json.dumps(apply(plan), ensure_ascii=False, indent=2))
        return 0
    except (ContextRejected, OSError, ValueError) as exc:
        print('CONTEXT REJECTED:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    sys.exit(main())
