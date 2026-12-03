#!/usr/bin/env python3
"""Project Capsule v0.9 — offline catalog builder and read-only file audit.

Uses only Python stdlib. This is NOT a transactional importer or runtime test suite.
All user-provided project files are left unchanged.
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'templates' / 'catalog.html'
CHANNELS = {'unknown', 'stable', 'beta', 'experimental', 'patch', 'archived'}
INTEGRITY = {'unknown', 'hash_recorded', 'hash_verified', 'mismatch', 'missing'}
FUNCTIONAL = {'not_tested', 'passed', 'failed', 'partial'}
REVIEW = {'unreviewed', 'accepted', 'rejected', 'changes_requested'}
FILE_CATEGORIES = {'source', 'release', 'theme', 'image', 'document', 'data', 'report', 'log', 'media', 'other'}


def safe_rel(path):
    """Accept local, POSIX-style archive paths only; no URLs or traversal."""
    if not isinstance(path, str) or not path or any(ch in path for ch in ('\x00', '\\', '\r', '\n')):
        return False
    if path.startswith(('/', '~')) or ':' in path or '?' in path or '#' in path:
        return False
    parts = PurePosixPath(path).parts
    return bool(parts) and not any(x in ('.', '..') for x in path.split('/'))


def locate(root, path):
    """Return the safe local target or None. Never follow symlinked path parts."""
    if not safe_rel(path):
        return None
    current = root
    for part in PurePosixPath(path).parts:
        current = current / part
        if current.is_symlink():
            return None
    try:
        resolved = current.resolve(strict=False)
        resolved.relative_to(root.resolve(strict=False))
    except (ValueError, OSError):
        return None
    return resolved


def validate(data):
    errors = []
    if not isinstance(data, dict):
        return ['registry must be an object']
    if data.get('schema_version') != '0.1':
        errors.append('schema_version must be 0.1 (backward compatible)')
    project = data.get('project')
    if not isinstance(project, dict) or not isinstance(project.get('name'), str) or not project['name']:
        errors.append('missing project.name')
    sequences = {}
    for name in ('collections', 'items', 'files', 'events'):
        value = data.get(name)
        if not isinstance(value, list):
            errors.append(name + ' must be a list')
            sequences[name] = []
        else:
            sequences[name] = value
    for name in ('collections', 'items', 'files'):
        seq = sequences[name]
        ids = []
        for i, value in enumerate(seq):
            if not isinstance(value, dict) or not isinstance(value.get('id'), str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]*', value['id']):
                errors.append(f'{name}[{i}] invalid id')
                continue
            ids.append(value['id'])
        if len(ids) != len(set(ids)):
            errors.append(f'{name}: duplicate IDs')
    collection_ids = {x['id'] for x in sequences['collections'] if isinstance(x, dict) and isinstance(x.get('id'), str)}
    file_ids = {x['id'] for x in sequences['files'] if isinstance(x, dict) and isinstance(x.get('id'), str)}
    item_ids = {x['id'] for x in sequences['items'] if isinstance(x, dict) and isinstance(x.get('id'), str)}
    for f in sequences['files']:
        if not isinstance(f, dict):
            continue
        if not safe_rel(f.get('path')):
            errors.append('unsafe file path: ' + repr(f.get('path')))
        if 'category' in f and (not isinstance(f['category'], str) or f['category'] not in FILE_CATEGORIES):
            errors.append('invalid file category: ' + str(f.get('id')))
        if 'category_evidence' in f and (not isinstance(f['category_evidence'], dict) or f['category_evidence'].get('kind') != 'user_confirmed_extension_rule'):
            errors.append('invalid file category evidence: ' + str(f.get('id')))
        h = f.get('sha256')
        if h is not None and (not isinstance(h, str) or re.fullmatch(r'[a-f0-9]{64}', h) is None):
            errors.append('invalid SHA-256: ' + str(f.get('id')))
        if f.get('presence') not in ('unknown', 'present', 'missing'):
            errors.append('invalid file presence: ' + str(f.get('id')))
        if 'size_bytes' in f and (not isinstance(f['size_bytes'], int) or isinstance(f['size_bytes'], bool) or f['size_bytes'] < 0):
            errors.append('invalid file size: ' + str(f.get('id')))
    event_ids = []
    for ev in sequences['events']:
        if not isinstance(ev, dict):
            errors.append('event must be an object')
            continue
        eid = ev.get('id')
        if not isinstance(eid, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]*', eid):
            errors.append('invalid event ID')
        else:
            event_ids.append(eid)
        for key in ('artifact_path', 'log_path'):
            if key in ev and not safe_rel(ev[key]):
                errors.append('unsafe event ' + key + ': ' + str(eid))
        if ev.get('item_id') and (not isinstance(ev['item_id'], str) or ev['item_id'] not in item_ids):
            errors.append('event references unknown item_id: ' + str(eid))
        source = ev.get('source', {})
        if not isinstance(source, dict):
            errors.append('invalid event source: ' + str(eid))
        elif ev.get('kind') in ('build', 'test', 'dependency') and source.get('kind') == 'workflow_cli':
            if ev.get('result') not in ('passed', 'failed', 'recorded'):
                errors.append('invalid workflow result: ' + str(eid))
            info = ev.get('details', {})
            if not isinstance(info, dict):
                errors.append('invalid workflow details: ' + str(eid))
            elif ev['kind'] in ('build', 'test') and (not isinstance(info.get('exit_code'), int) or isinstance(info.get('exit_code'), bool)):
                errors.append('missing workflow exit code: ' + str(eid))
    if len(event_ids) != len(set(event_ids)):
        errors.append('events: duplicate IDs')
    for it in sequences['items']:
        if not isinstance(it, dict):
            continue
        name = str(it.get('id', '?'))
        if not isinstance(it.get('collection'), str) or it['collection'] not in collection_ids:
            errors.append(name + ': unknown collection')
        if not isinstance(it.get('title'), str) or not it['title']:
            errors.append(name + ': missing title')
        fids = it.get('file_ids', [])
        if not isinstance(fids, list):
            errors.append(name + ': file_ids must be a list')
            fids = []
        for fid in fids:
            if not isinstance(fid, str) or fid not in file_ids:
                errors.append(name + ': missing file id ' + str(fid))
        if it.get('preview_file_id') and (not isinstance(it['preview_file_id'], str) or it['preview_file_id'] not in file_ids):
            errors.append(name + ': missing preview file')
        relations = it.get('relations', [])
        if not isinstance(relations, list):
            errors.append(name + ': relations must be a list')
            relations = []
        for relation in relations:
            target = relation.get('item_id') if isinstance(relation, dict) else None
            if not isinstance(target, str) or target not in item_ids:
                errors.append(name + ': unknown item relation')
        st = it.get('status', {})
        if not isinstance(st, dict):
            errors.append(name + ': invalid status object')
            continue
        for field, values in [('channel', CHANNELS), ('integrity', INTEGRITY), ('functional', FUNCTIONAL), ('review', REVIEW)]:
            if not isinstance(st.get(field), str) or st[field] not in values:
                errors.append(name + ': invalid ' + field)
    return errors


def href_to(resolved, output_parent):
    """Path from the generated HTML to an existing asset, NOT from the manifest."""
    relative = Path(os.path.relpath(resolved, output_parent)).as_posix()
    return quote(relative, safe='/')


def augment(data, root, output_parent=None):
    """Derive links from the actual filesystem, without modifying statuses or originals."""
    copy = json.loads(json.dumps(data, ensure_ascii=False))
    root = Path(root).resolve()
    output_parent = Path(output_parent or root).resolve()
    manifest_target = locate(root, 'capsule.json')
    copy['manifest_url'] = href_to(manifest_target, output_parent) if manifest_target and manifest_target.is_file() else None
    for f in copy['files']:
        target = locate(root, f['path'])
        f['available'] = bool(target and target.exists() and (target.is_file() or target.is_dir()))
        f['url'] = href_to(target, output_parent) if f['available'] else None
    for ev in copy.get('events', []):
        for key in ('artifact_path', 'log_path'):
            rel = ev.get(key)
            target = locate(root, rel) if rel else None
            ev[key.replace('_path', '_url')] = (href_to(target, output_parent)
                if target and target.is_file() else None)
    return copy


def esc(value):
    return html.escape(str(value or ''), quote=True)


def static_html(data):
    """Genuinely usable no-JavaScript fallback, including navigation and details."""
    project = data['project']
    coll = {c['id']: c['title'] for c in data['collections']}
    fs = {f['id']: f for f in data['files']}
    out = [f'<div class="eyebrow">PROJECT CAPSULE · РЕЖИМ СОВМЕСТИМОСТИ</div>',
           f'<h1>{esc(project["name"])}</h1>',
           '<p class="muted">Этот просмотрщик не выполняет JavaScript. Ниже доступен обычный HTML-каталог с работающими ссылками и раскрывающимися карточками. Для полного интерфейса откройте файл в обычном браузере.</p>',
           '<nav class="static-links" aria-label="Статическая навигация">']
    for c in data['collections']:
        if c['id'] in ('overview', 'files'):
            continue
        out.append(f'<a href="#static-{esc(c["id"])}">{esc(c["title"])}</a>')
    out.extend(['<a href="#static-events">Рабочие события</a>', '<a href="#static-files">Файлы</a>', '</nav>'])
    for c in data['collections']:
        if c['id'] in ('overview', 'files'):
            continue
        its = [i for i in data['items'] if i.get('collection') == c['id']]
        out.append(f'<section id="static-{esc(c["id"])}"><h2>{esc(c["title"])} · {len(its)}</h2>')
        for item in its:
            files = [fs.get(fid) for fid in item.get('file_ids', [])]
            out.append(f'<details><summary><b>{esc(item["title"])}</b> <span class="muted">{esc(item.get("version"))}</span></summary><p class="muted">{esc(item.get("description"))}</p><ul>')
            for f in filter(None, files):
                name = esc(f.get('display_name') or f['path'].split('/')[-1])
                if f.get('available') and f.get('url'):
                    out.append(f'<li><a href="{esc(f["url"])}">{name}</a> <span class="muted">· {esc(f.get("role"))}</span></li>')
                else:
                    out.append(f'<li>{name} <span class="muted">— нет в текущем пакете</span></li>')
            out.append('</ul></details>')
        out.append('</section>')
    out.append('<section id="static-events"><h2>События работы</h2><p class="muted">Записи из CLI, не автоматическая приёмка релиза.</p>')
    for ev in reversed(data['events']):
        outcome = ev.get('result', 'зарегистрировано')
        origin = ev.get('source', {}).get('verification', 'историческая запись')
        out.append('<details><summary><b>' + esc(ev.get('kind', 'event')) + '</b> · ' + esc(outcome) +
                   ' · ' + esc(ev.get('date')) + '</summary><p>' + esc(ev.get('description')) +
                   '</p><p class="muted">Источник: ' + esc(origin) + '</p>')
        for key in ('artifact', 'log'):
            url = ev.get(key + '_url')
            out.append('<p>' + ('<a href="' + esc(url) + '">' + ('Артефакт' if key == 'artifact' else 'Лог') + '</a>' if url else (esc(ev.get(key + '_path')) + ' (не вложен)' if ev.get(key + '_path') else '')) + '</p>')
        out.append('</details>')
    out.append('</section>')
    out.append('<section id="static-files"><h2>Все файлы — дерево архива</h2>')
    root = {'dirs': {}, 'files': []}

    def directory(parts):
        node = root
        for part in parts:
            node = node['dirs'].setdefault(part, {'dirs': {}, 'files': []})
        return node

    for path in data.get('archive_directories', []):
        directory(path.split('/'))
    for file in data['files']:
        directory(file['path'].split('/')[:-1])['files'].append(file)

    def render_tree(node):
        if node['files']:
            out.append('<ul>')
            for f in node['files']:
                name = esc(f['path'].rsplit('/', 1)[-1])
                if f.get('available') and f.get('url'):
                    out.append(f'<li><a href="{esc(f["url"])}">{name}</a></li>')
                else:
                    out.append(f'<li>{name} <span class="muted">— нет в текущем пакете</span></li>')
            out.append('</ul>')
        for name, child in sorted(node['dirs'].items(), key=lambda pair: pair[0].casefold()):
            out.append(f'<details class="directory"><summary>{esc(name)}</summary><div class="directory-children">')
            render_tree(child)
            out.append('</div></details>')

    render_tree(root)
    out.append('</section>')
    return '\n'.join(out)


def page(data):
    inline = (json.dumps(data, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
              .replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
              .replace('\u2028', '\\u2028').replace('\u2029', '\\u2029'))
    slots = {'TITLE': esc(data['project']['name']), 'STATIC': static_html(data), 'DATA': inline}
    return re.sub(r'@@(TITLE|STATIC|DATA)@@', lambda match: slots[match[1]],
                  TEMPLATE.read_text(encoding='utf-8'))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def audit(data, root, hash_files=False):
    """Read-only evidence report. Does NOT change recorded status in manifest."""
    rows = []
    for f in data['files']:
        p = locate(root, f['path'])
        exists = bool(p and p.exists() and (p.is_file() or p.is_dir()))
        is_directory = bool(exists and p.is_dir())
        row = {'id': f['id'], 'path': f['path'], 'exists': exists, 'kind': 'directory' if is_directory else 'file',
               'size_bytes': None, 'hash_result': 'not_applicable' if is_directory else 'not_checked'}
        if exists and not is_directory:
            try:
                row['size_bytes'] = p.stat().st_size
                if hash_files:
                    row['sha256_actual'] = sha256_file(p)
                    recorded = f.get('sha256')
                    row['hash_result'] = 'matched' if recorded == row['sha256_actual'] else ('mismatch' if recorded else 'no_recorded_hash')
            except OSError as exc:
                row['error'] = type(exc).__name__
                row['exists'] = False
                row['hash_result'] = 'unreadable'
        elif not exists:
            row['hash_result'] = 'not_available'
        rows.append(row)
    return {'project': data['project']['name'], 'files_total': len(rows), 'physically_available_files': sum(r['exists'] for r in rows),
            'hashes_checked': hash_files, 'hash_matches': sum(r['hash_result'] == 'matched' for r in rows),
            'hash_mismatches': sum(r['hash_result'] == 'mismatch' for r in rows), 'files': rows}



def sync_library(root):
    """Refresh the modern view after a successful registry edit; no imported code runs."""
    root = Path(root).resolve()
    if not (root / 'templates/library.html').is_file():
        return None
    import build_library
    return build_library.build(root)


def publish(root):
    root = Path(root).resolve()
    data = json.loads((root / 'capsule.json').read_text(encoding='utf-8'))
    errors = validate(data)
    if errors:
        raise ValueError('; '.join(errors))
    index = root / 'INDEX.html'
    if index.is_symlink():
        raise ValueError('Refusing symlinked catalog')
    temporary = index.with_name('.capsule-index.tmp')
    temporary.write_text(page(augment(data, root)), encoding='utf-8')
    os.replace(temporary, index)
    sync_library(root)
    return index


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='command', required=True)
    for command in ('validate', 'build', 'audit'):
        sp = sub.add_parser(command)
        sp.add_argument('manifest', help='capsule.json / compatible manifest')
        if command != 'validate':
            sp.add_argument('--root', help='Folder containing physical asset paths (default: manifest parent)')
        if command == 'build':
            sp.add_argument('--output', required=True, help='Location of generated INDEX.html')
        if command == 'audit':
            sp.add_argument('--hash', action='store_true', help='Read and hash available files; may take time for large archives')
            sp.add_argument('--output', help='Optional JSON audit report; defaults to standard output')
    args = ap.parse_args(argv)
    manifest = Path(args.manifest).resolve()
    data = json.loads(manifest.read_text(encoding='utf-8'))
    errors = validate(data)
    if errors:
        for err in errors:
            print('ERROR:', err, file=sys.stderr)
        return 2
    if args.command == 'validate':
        print(f'OK: {len(data["items"])} objects, {len(data["files"])} file records')
        return 0
    root = Path(args.root).resolve() if args.root else manifest.parent
    if args.command == 'audit':
        result = json.dumps(audit(data, root, args.hash), indent=2, ensure_ascii=False) + '\n'
        if args.output:
            Path(args.output).write_text(result, encoding='utf-8')
            print('Audit report:', args.output)
        else:
            print(result, end='')
        return 0
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    enhanced = augment(data, root, output.parent)
    contents = page(enhanced)
    temp = output.with_name(output.name + '.tmp')
    temp.write_text(contents, encoding='utf-8')
    os.replace(temp, output)
    sync_library(root)
    print(f'Built: {output} ({sum(f["available"] for f in enhanced["files"])}/{len(enhanced["files"])} local targets found)')
    return 0


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    sys.exit(main())
