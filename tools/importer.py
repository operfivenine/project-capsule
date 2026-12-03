#!/usr/bin/env python3
"""Project Capsule v0.3 — safe, opt-in, local ZIP import.

Preview never extracts. Commit stages files, preserves old items, and regenerates the
standalone HTML catalog. No imported executable, script, or HTML is executed.
Only Python 3.10+ stdlib is required.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
import tempfile
import unicodedata
import zipfile

import capsule

MAX_ENTRIES = 4000
MAX_FILE_BYTES = 2 * 1024**3
MAX_TOTAL_BYTES = 6 * 1024**3
MAX_RATIO = 250
CHUNK = 1024 * 1024
WINDOWS_BAD = re.compile(r'[<>:"|?*\x00-\x1f]')
DEVICE = re.compile(r'^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?$', re.I)


class ImportRejected(ValueError):
    """An untrusted archive or a conflicting project state cannot be imported."""


def validate_entry(name: str) -> str:
    """ZIP entry path without backslash, traversal, Windows aliases or ambiguous parts."""
    if not isinstance(name, str) or not name:
        raise ImportRejected('Empty ZIP member name')
    name = unicodedata.normalize('NFC', name)
    path = name[:-1] if name.endswith('/') else name
    if not path or len(path) > 900 or '\\' in path or path.startswith(('/', '~')):
        raise ImportRejected(f'Unsafe ZIP path: {name!r}')
    parts = path.split('/')
    if len(parts) > 24 or any(p in ('', '.', '..') or p[-1] in (' ', '.') or
                            WINDOWS_BAD.search(p) or DEVICE.match(p) or len(p) > 220 for p in parts):
        raise ImportRejected(f'Unsafe ZIP path: {name!r}')
    if re.match(r'^[A-Za-z]:', path) or not capsule.safe_rel(path):
        raise ImportRejected(f'Unsafe ZIP path: {name!r}')
    return path


def slugify(name: str) -> str:
    stem = unicodedata.normalize('NFC', name)
    stem = re.sub(r'[^\w\-]+', '-', stem, flags=re.UNICODE).strip('-_')[:52]
    return stem or 'package'


def _hash(path: Path) -> str:
    return capsule.sha256_file(path)


def _load_manifest(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ImportRejected(f'Cannot load manifest: {exc}') from exc
    errs = capsule.validate(data)
    if errs:
        raise ImportRejected('Invalid manifest: ' + '; '.join(errs[:8]))
    return data


def _members(zf: zipfile.ZipFile) -> tuple[list[dict], int]:
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        raise ImportRejected(f'Too many entries: {len(infos)} (limit {MAX_ENTRIES})')
    entries, total = [], 0
    seen, dirpaths, filepaths = set(), set(), set()
    for info in infos:
        name = validate_entry(info.orig_filename)
        key = name.casefold()
        if key in seen:
            raise ImportRejected(f'Case-insensitive duplicate ZIP entry: {name}')
        seen.add(key)
        mode = info.external_attr >> 16
        filetype = stat.S_IFMT(mode)
        if filetype not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise ImportRejected(f'Symlinks / special entries are forbidden: {name}')
        if info.flag_bits & 1:
            raise ImportRejected(f'Encrypted ZIP entry is unsupported: {name}')
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ImportRejected(f'Unsupported compression type for: {name}')
        if info.is_dir() or filetype == stat.S_IFDIR:
            if info.file_size != 0:
                raise ImportRejected(f'Invalid directory entry: {name}')
            dirpaths.add(key)
            continue
        if info.file_size > MAX_FILE_BYTES:
            raise ImportRejected(f'File too large: {name}')
        if info.file_size > 0 and info.compress_size == 0:
            raise ImportRejected(f'Suspicious zero compressed size: {name}')
        if info.compress_size and info.file_size > MAX_RATIO * max(1, info.compress_size):
            raise ImportRejected(f'Unusually high compression ratio: {name}')
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise ImportRejected('Uncompressed archive exceeds configured safety limit')
        filepaths.add(key)
        entries.append({'name': name, 'bytes': info.file_size, 'compressed_bytes': info.compress_size,
                        'crc32': f'{info.CRC:08x}'})
    for path in filepaths:
        parts = path.split('/')
        if path in dirpaths or any('/'.join(parts[:i]) in filepaths for i in range(1, len(parts))):
            raise ImportRejected(f'Conflicting file/directory entries: {path}')
    if not entries:
        raise ImportRejected('Archive has no regular files')
    return entries, total


def preview(archive: Path, manifest: Path, root: Path | None = None, title: str | None = None,
            collection: str = 'imports', keep_source: bool = False) -> dict:
    """Inspect without extraction. Fingerprint archive and manifest to prevent stale commits."""
    archive, manifest = Path(archive).resolve(), Path(manifest).resolve()
    root = Path(root).resolve() if root else manifest.parent.resolve()
    if not archive.is_file() or not zipfile.is_zipfile(archive):
        raise ImportRejected('Not an accessible ZIP archive')
    if not manifest.is_file():
        raise ImportRejected('Manifest does not exist')
    if not (root == manifest.parent or root in manifest.parents):
        raise ImportRejected('Manifest must be inside project root')
    data = _load_manifest(manifest)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]*', collection):
        raise ImportRejected('Invalid collection ID')
    if collection != 'imports' and collection not in {x['id'] for x in data['collections']}:
        raise ImportRejected(f'Unknown collection: {collection}')
    digest = _hash(archive)
    target_dir = f'imports/{slugify(archive.stem)}-{digest[:12]}'
    for d in ['imports', target_dir]:
        if (root / d).is_symlink():
            raise ImportRejected('Import directory is a symbolic link')
    with zipfile.ZipFile(archive, 'r') as zf:
        entries, total = _members(zf)
    source_name = '__capsule_original_' + digest[:12] + '.zip'
    if keep_source and any(e['name'].casefold() == source_name.casefold() for e in entries):
        raise ImportRejected('Archive name conflicts with optional stored ZIP filename')
    archive_reimport = any(x.get('source', {}).get('archive_sha256') == digest
                           and x.get('source', {}).get('kind') == 'zip_import' for x in data['items'])
    if archive_reimport:
        raise ImportRejected('This exact ZIP was already registered in the manifest')
    if (root / target_dir).exists():
        raise ImportRejected(f'Destination is already occupied: {target_dir}')
    title = title.strip() if title else archive.stem
    if not title or len(title) > 160 or any(ord(c) < 32 for c in title):
        raise ImportRejected('Invalid package title')
    return {'archive': str(archive), 'manifest': str(manifest), 'root': str(root),
            'title': title, 'collection': collection, 'target_dir': target_dir,
            'archive_name': archive.name, 'archive_sha256': digest, 'keep_source': bool(keep_source), 'source_name': source_name,
            'manifest_sha256': _hash(manifest), 'file_count': len(entries), 'uncompressed_bytes': total,
            'entries': entries, 'warnings': ['Files will be stored under ' + target_dir,
                                            'No executable will be launched and no release status will be approved.',
                                            'Source ZIP is copied (additional storage required).' if keep_source else 'Source ZIP is not copied (avoids a duplicate of its contents).']}


def _write_atomic(path: Path, contents: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.capsule-write-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(contents)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _extract_into(plan: dict, payload: Path) -> list[dict]:
    # Do not trust names/sizes from the earlier preview; match live metadata too.
    output = []
    with zipfile.ZipFile(plan['archive'], 'r') as zf:
        entries, total = _members(zf)
        if entries != plan['entries'] or total != plan['uncompressed_bytes']:
            raise ImportRejected('ZIP changed since preview')
        info_by_normalized = {validate_entry(i.orig_filename): i for i in zf.infolist() if not i.is_dir()}
        for e in entries:
            name = e['name']
            dest = payload.joinpath(*PurePosixPath(name).parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() or dest.is_symlink():
                raise ImportRejected('Duplicate output path: ' + name)
            sha = hashlib.sha256()
            read_bytes = 0
            with zf.open(info_by_normalized[name], 'r') as src, dest.open('xb') as dst:
                while block := src.read(CHUNK):
                    read_bytes += len(block)
                    if read_bytes > e['bytes'] or read_bytes > MAX_FILE_BYTES:
                        raise ImportRejected('ZIP uncompressed size does not match preview: ' + name)
                    dst.write(block)
                    sha.update(block)
            if read_bytes != e['bytes']:
                raise ImportRejected('ZIP entry length mismatch: ' + name)
            output.append({'name': name, 'sha256': sha.hexdigest(), 'size_bytes': read_bytes})
    if plan.get('keep_source'):
        original_dest = payload / plan['source_name']
        if original_dest.exists():
            raise ImportRejected('Original ZIP copy destination conflicts with an archive entry')
        shutil.copyfile(plan['archive'], original_dest)
        if _hash(original_dest) != plan['archive_sha256']:
            raise ImportRejected('Source ZIP copy failed hash verification')
        output.append({'name': plan['source_name'], 'sha256': plan['archive_sha256'],
                       'size_bytes': original_dest.stat().st_size, 'original_archive': True})
    return output


def _add_records(plan: dict, data: dict, extracted: list[dict]) -> dict:
    fresh = copy.deepcopy(data)
    coll = plan['collection']
    if coll == 'imports' and not any(c['id'] == coll for c in fresh['collections']):
        fresh['collections'].append({'id': 'imports', 'title': 'Импортированные архивы'})
    token = plan['archive_sha256'][:16]
    item_id = 'import-' + token
    if any(it['id'] == item_id for it in fresh['items']):
        raise ImportRejected('Import ID conflict')
    file_ids = []
    existing_ids = {f['id'] for f in fresh['files']}
    for rec in extracted:
        path = plan['target_dir'] + '/' + rec['name']
        fid = 'file-imp-' + hashlib.sha256(path.encode('utf-8')).hexdigest()[:20]
        if fid in existing_ids:
            raise ImportRejected('File ID conflict for ' + path)
        file_ids.append(fid)
        fresh['files'].append({'id': fid, 'path': path, 'role': 'original_archive' if rec.get('original_archive') else 'imported',
                               'display_name': rec['name'].rsplit('/', 1)[-1], 'presence': 'present',
                               'sha256': rec['sha256'], 'size_bytes': rec['size_bytes'],
                               'source': {'kind': 'zip_import', 'archive_name': plan['archive_name'],
                                          'archive_sha256': plan['archive_sha256'],
                                          'entry_path': '(source ZIP)' if rec.get('original_archive') else rec['name']}})
    fresh['items'].append({'id': item_id, 'type': 'package', 'title': plan['title'],
                           'collection': coll, 'description': f'Импорт ZIP: {len(file_ids)} файловых записей. Метаданные сохранены; функциональное тестирование не проводилось.',
                           'file_ids': file_ids,
                           'status': {'channel': 'unknown', 'integrity': 'hash_recorded',
                                      'functional': 'not_tested', 'review': 'unreviewed'},
                           'source': {'kind': 'zip_import', 'archive_name': plan['archive_name'],
                                      'archive_sha256': plan['archive_sha256']}})
    fresh['events'].append({'id': 'event-import-' + token, 'kind': 'import',
                            'description': f'Импортирован ZIP {plan["archive_name"]} ({len(file_ids)} файлов, без проверки запуска)',
                            'date': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
                            'source': {'kind': 'zip_import', 'archive_sha256': plan['archive_sha256']}})
    errs = capsule.validate(fresh)
    if errs:
        raise ImportRejected('Generated registry failed validation: ' + '; '.join(errs[:6]))
    return fresh


def commit(plan: dict, site: Path | None = None) -> dict:
    """Commit a previously previewed ZIP; rollback on ordinary exceptions.

    OS crash / power loss across multiple file replacements is NOT atomic.
    """
    root, manifest, archive = Path(plan['root']).resolve(), Path(plan['manifest']).resolve(), Path(plan['archive']).resolve()
    site = Path(site).resolve() if site else root / 'INDEX.html'
    if site == manifest or not site.is_relative_to(root) or not site.suffix.lower() == '.html':
        raise ImportRejected('HTML output must be a separate .html file within the project root')
    if site.is_symlink() or manifest.is_symlink():
        raise ImportRejected('Cannot replace symbolic links')
    if any((root / x).exists() for x in ('.capsule-context.lock', '.capsule-edit.lock', '.capsule-workflow.lock', '.capsule-knowledge.lock', '.capsule-intelligence.lock')):
        raise ImportRejected('AI-context update is active; finish it before importing')
    lock = root / '.capsule-import.lock'
    fd = None
    stage = None
    dest = root / plan['target_dir']
    moved = False
    touched = False
    lock_owned = False
    try:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            lock_owned = True
        except FileExistsError as exc:
            raise ImportRejected('Another import is running (or stale lock exists)') from exc
        if any((root / x).exists() for x in ('.capsule-context.lock', '.capsule-edit.lock', '.capsule-workflow.lock', '.capsule-knowledge.lock', '.capsule-intelligence.lock')):
            raise ImportRejected('Concurrent AI-context update detected')
        os.write(fd, b'Project Capsule ZIP import in progress\n')
        os.close(fd)
        fd = None
        if _hash(archive) != plan['archive_sha256'] or _hash(manifest) != plan['manifest_sha256']:
            raise ImportRejected('Archive or project registry changed since preview. Preview again.')
        previous_manifest = manifest.read_bytes()
        previous_site = site.read_bytes() if site.is_file() else None
        data = _load_manifest(manifest)
        if dest.exists() or dest.is_symlink():
            raise ImportRejected('Destination already exists')
        if (root / 'imports').is_symlink():
            raise ImportRejected('Import directory is a symlink')
        stage = Path(tempfile.mkdtemp(prefix='.capsule-stage-', dir=root))
        payload = stage / 'payload'
        payload.mkdir()
        extracted = _extract_into(plan, payload)
        updated = _add_records(plan, data, extracted)
        # Do not allow destination or parent to be swapped for symlinks.
        (root / 'imports').mkdir(exist_ok=True)
        if (root / 'imports').is_symlink() or dest.exists():
            raise ImportRejected('Import target was modified by another process')
        os.replace(payload, dest)
        moved = True
        # Generate the page only after physical assets are present so links are honest.
        enhanced = capsule.augment(updated, root, site.parent)
        html_bytes = capsule.page(enhanced).encode('utf-8')
        manifest_bytes = (json.dumps(updated, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        _write_atomic(manifest, manifest_bytes)
        touched = True
        _write_atomic(site, html_bytes)
        capsule.sync_library(root)
        return {'item_id': 'import-' + plan['archive_sha256'][:16], 'files_imported': len(extracted),
                'bytes_imported': sum(f['size_bytes'] for f in extracted),
                'destination': str(dest), 'catalog': str(site), 'manifest': str(manifest)}
    except Exception:
        if touched:
            _write_atomic(manifest, previous_manifest)
        if moved and dest.exists():
            shutil.rmtree(dest)
        if touched:
            if previous_site is not None:
                _write_atomic(site, previous_site)
            elif site.exists():
                site.unlink()
        raise
    finally:
        if fd is not None:
            os.close(fd)
        if stage is not None:
            shutil.rmtree(stage, ignore_errors=True)
        if lock_owned:
            lock.unlink(missing_ok=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['preview', 'import'])
    parser.add_argument('archive', type=Path)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--title')
    parser.add_argument('--collection', default='imports')
    parser.add_argument('--site', type=Path, help='HTML file to update (default ROOT/INDEX.html)')
    parser.add_argument('--json', action='store_true', help='Print preview JSON')
    parser.add_argument('--yes', action='store_true', help='Explicitly authorize modifying project files')
    parser.add_argument('--keep-source', action='store_true', help='Keep an additional copy of the original ZIP')
    args = parser.parse_args(argv)
    try:
        plan = preview(args.archive, args.manifest, args.root, args.title, args.collection, args.keep_source)
        if args.json or args.command == 'preview':
            print(json.dumps(plan, ensure_ascii=False, indent=2))
        else:
            print(f'Import: {plan["archive_name"]} · {plan["file_count"]} files · {plan["uncompressed_bytes"]} bytes')
        if args.command == 'preview':
            return 0
        if not args.yes:
            print('No changes made. Run with --yes to confirm import.', file=sys.stderr)
            return 3
        result = commit(plan, args.site)
        print('IMPORTED:', json.dumps(result, ensure_ascii=False))
        return 0
    except (ImportRejected, OSError, zipfile.BadZipFile, RuntimeError) as exc:
        print('IMPORT REJECTED:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    sys.exit(main())
