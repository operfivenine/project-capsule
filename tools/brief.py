"""Maintain two concise, registry-backed entry documents without promoting release status."""
from pathlib import Path
import argparse
import copy
import difflib
import hashlib
import json
import os
import tempfile
import capsule

MARKER = '<!-- PROJECT_CAPSULE_BRIEF_V1 -->'
DOCS = ('PROJECT_STATE.md', 'SOURCE_MAP.md')
CERT = 'ai/BRIEF_REVIEW.json'


def encoded(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def fingerprint(data):
    data = copy.deepcopy(data)
    for f in data['files']:
        if f['path'] in DOCS:
            for k in ('sha256', 'size_bytes'):
                f.pop(k, None)
    return hashlib.sha256(encoded(data)).hexdigest()


def status(root):
    root = Path(root).resolve()
    try:
        state = json.loads((root / 'capsule.json').read_text(encoding='utf-8'))
        cert_path = capsule.locate(root, CERT)
        cert = json.loads(cert_path.read_text(encoding='utf-8')) if cert_path else {}
        current = cert.get('registry_fingerprint') == fingerprint(state)
        context_sources = {}
        for name in ('ai/WORKING_SOURCE.json', 'ai/VERSION_SUMMARY.json'):
            path = capsule.locate(root, name)
            if path and path.is_file():
                context_sources[name] = capsule.sha256_file(path)
        current = current and cert.get('context_sources', {}) == context_sources
        for name in DOCS:
            path = capsule.locate(root, name)
            current = current and bool(path and path.is_file() and capsule.sha256_file(path) == cert.get('documents', {}).get(name))
        return {'current': bool(current), 'reason': '' if current else 'registry_or_brief_changed'}
    except (OSError, ValueError, TypeError, KeyError):
        return {'current': False, 'reason': 'brief_not_reviewed'}


def clean(value):
    return str(value or '').replace('\r', ' ').replace('\n', ' ').replace('<', '&lt;').replace('>', '&gt;')[:1000]


def documents(data, root):
    project = data['project']
    notes = project.get('brief', {})
    ru = project.get('language') == 'ru'
    source_files = [f for f in data['files'] if f.get('category') == 'source']
    title = clean(project['name'])
    stage = clean(notes.get('stage')) or ('Не указан; не выводится из имён файлов.' if ru else 'Not specified; not inferred from filenames.')
    baseline = clean(project.get('baseline')) or ('Не выбрана.' if ru else 'Not selected.')
    next_step = clean(notes.get('next_step')) or ('Определить следующую задачу с пользователем.' if ru else 'Agree the next task with the user.')
    issues = notes.get('known_issues', [])
    if not isinstance(issues, list):
        raise ValueError('project.brief.known_issues must be a list')
    issue_lines = '\n'.join('- ' + clean(v) for v in issues) or ('- Сведения не заданы; это не подтверждает отсутствие проблем.' if ru else '- Not specified; this does not establish that there are no issues.')
    environment = clean(notes.get('environment')) or ('Окружение проекта ещё не описано. Инструменты и зависимости устанавливаются отдельно.' if ru else 'Project environment is not described yet. Install tools and dependencies separately.')
    if ru:
        state = f'''# {title} — текущее состояние
{MARKER}

## Версия и этап
- База по явным метаданным: {baseline}
- Этап: {stage}
- Зарегистрировано объектов: {len(data['items'])}; файлов: {len(data['files'])}.

## Известные ограничения
{issue_lines}

## Окружение и следующий шаг
{environment}

{next_step}

Рабочая база: [SOURCE_MAP.md](SOURCE_MAP.md). Исторические подтверждения, если сохранены: [ai/VERSION_SUMMARY.json](ai/VERSION_SUMMARY.json).
Наличие файлов и хешей не означает успешный запуск или приёмку. Все статусы остаются отдельными фактами.
'''
        source = f'''# {title} — карта исходников
{MARKER}

## Рабочая база
'''
    else:
        state = f'''# {title} — current state
{MARKER}

## Version and stage
- Explicitly selected baseline: {baseline}
- Stage: {stage}
- Registered records: {len(data['items'])}; files: {len(data['files'])}.

## Known limitations
{issue_lines}

## Environment and next step
{environment}

{next_step}

Working source: [SOURCE_MAP.md](SOURCE_MAP.md). Historical evidence, when saved: [ai/VERSION_SUMMARY.json](ai/VERSION_SUMMARY.json).
File presence and hashes do not establish execution or acceptance. Status dimensions remain independent.
'''
        source = f'''# {title} — source map
{MARKER}

## Working source
'''
    # Do not advertise absent optional reports as working links.
    if not (root / 'ai/VERSION_SUMMARY.json').is_file():
        state = state.replace('[ai/VERSION_SUMMARY.json](ai/VERSION_SUMMARY.json)', '`ai/VERSION_SUMMARY.json`')
    working = capsule.locate(root, 'ai/WORKING_SOURCE.json')
    if working and working.is_file():
        source += ('Выбранная карта: ' if ru else 'Selected map: ') + '[ai/WORKING_SOURCE.json](ai/WORKING_SOURCE.json).\n'
        source += ('Используйте logical_path → path по карте, сохраняя порядок слоёв.\n' if ru else 'Resolve logical_path → path using the map and its explicit layer order.\n')
    else:
        source += ('Рабочая база явно не выбрана. ' if ru else 'A working baseline has not been explicitly selected. ')
        source += (f'Зарегистрировано исходных файлов: {len(source_files)}. Не выбирайте последнюю версию по имени автоматически.\n' if ru else f'Registered source files: {len(source_files)}. Do not select a latest release from filenames automatically.\n')
    source += '\n' + ('## Указатели\n' if ru else '## Pointers\n')
    for f in source_files[:12]:
        source += f'- `{clean(f["id"])}` · `{clean(f["path"])}`\n'
    source += '\n' + ('Полный реестр: [capsule.json](capsule.json). Текущий этап: [PROJECT_STATE.md](PROJECT_STATE.md). Зависимости и инструменты можно получить отдельно; уникальные исходники должны оставаться в капсуле. Свежая сборка этой процедурой не выполняется.\n' if ru else 'Full registry: [capsule.json](capsule.json). Current stage: [PROJECT_STATE.md](PROJECT_STATE.md). Dependencies and tools can be obtained separately; unique sources must remain in the capsule. This procedure does not build the application.\n')
    return dict(zip(DOCS, (state.encode('utf-8'), source.encode('utf-8'))))


def atomic(path, content):
    if path.is_symlink():
        raise ValueError('Refusing symlink: ' + str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.capsule-brief-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def preview(root, adopt=False):
    root = Path(root).resolve()
    data = json.loads((root / 'capsule.json').read_text(encoding='utf-8'))
    errors = capsule.validate(data)
    if errors:
        raise ValueError('; '.join(errors))
    result = documents(data, root)
    cert_path = capsule.locate(root, CERT)
    cert = json.loads(cert_path.read_text(encoding='utf-8')) if cert_path and cert_path.is_file() else {}
    for name in DOCS:
        path = root / name
        if path.is_symlink():
            raise ValueError('Refusing symlinked brief')
        if path.exists() and MARKER not in path.read_text(encoding='utf-8') and not adopt:
            raise ValueError('Unmanaged document: ' + name + '; reconcile manually or explicitly use --adopt')
        recorded = cert.get('documents', {}).get(name)
        if path.is_file() and recorded and capsule.sha256_file(path) != recorded and not adopt:
            raise ValueError('Manual brief edits detected in ' + name + '; preserve/reconcile them before --adopt')
    return data, result


def refresh(root, adopt=False, publish=True):
    root = Path(root).resolve()
    lock = root / '.capsule-context.lock'
    for name in ('.capsule-import.lock', '.capsule-edit.lock', '.capsule-workflow.lock', '.capsule-knowledge.lock', '.capsule-intelligence.lock'):
        if (root / name).exists():
            raise ValueError('Another Capsule update is active: ' + name)
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    originals = {}
    touched = []
    try:
        data, result = preview(root, adopt)
        for name in (*DOCS, 'capsule.json', CERT, 'INDEX.html', 'LIBRARY.html'):
            path = root / name
            if path.is_symlink():
                raise ValueError('Refusing symlinked context target')
            originals[name] = path.read_bytes() if path.is_file() else None
        if adopt:
            for name in DOCS:
                path = root / name
                if path.exists():
                    rel = 'ai/previous-brief/' + name
                    if (root / rel).exists():
                        raise ValueError('Previous brief already exists; preserve/review it first')
                    originals[rel] = None
            for name in DOCS:
                if originals[name] is not None:
                    rel = 'ai/previous-brief/' + name
                    atomic(root / rel, originals[name]); touched.append(rel)
        for name, content in result.items():
            atomic(root / name, content); touched.append(name)
            record = next((f for f in data['files'] if f['path'] == name), None)
            if record:
                record['sha256'] = hashlib.sha256(content).hexdigest()
                record['size_bytes'] = len(content)
        atomic(root / 'capsule.json', encoded(data)); touched.append('capsule.json')
        atomic(root / CERT, encoded({'version': 1, 'registry_fingerprint': fingerprint(data), 'documents': {n: hashlib.sha256(c).hexdigest() for n, c in result.items()}, 'context_sources': {name: capsule.sha256_file(root / name) for name in ('ai/WORKING_SOURCE.json', 'ai/VERSION_SUMMARY.json') if capsule.locate(root, name) and (root / name).is_file()}})); touched.append(CERT)
        if publish:
            touched += ['INDEX.html', 'LIBRARY.html']
            capsule.publish(root)
        return status(root)
    except Exception:
        for name in reversed(list(dict.fromkeys(touched))):
            path = root / name
            if originals.get(name) is not None:
                atomic(path, originals[name])
            elif path.exists():
                path.unlink()
        raise
    finally:
        lock.unlink(missing_ok=True)


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['preview', 'refresh', 'check'])
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--yes', action='store_true')
    parser.add_argument('--adopt', action='store_true', help='Explicitly preserve and replace unmanaged brief files')
    args = parser.parse_args()
    if args.command == 'check':
        result = status(args.project); print(json.dumps(result)); raise SystemExit(0 if result['current'] else 2)
    if args.command == 'preview':
        _, docs = preview(args.project, args.adopt)
        for n, payload in docs.items():
            old = (args.project / n).read_text(encoding='utf-8') if (args.project / n).exists() else ''
            print(''.join(difflib.unified_diff(old.splitlines(True), payload.decode('utf-8').splitlines(True), fromfile=n, tofile=n)))
    elif not args.yes:
        parser.error('refresh requires --yes after reviewing the facts')
    else:
        print(json.dumps(refresh(args.project, args.adopt)))
