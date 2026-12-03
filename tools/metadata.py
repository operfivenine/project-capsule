#!/usr/bin/env python3
"""Project Capsule v0.5 — preview-first metadata editor (Python stdlib).

Edits ONLY manifest metadata and regenerated INDEX.html. Source files are never
moved/renamed or executed. SHA verification and functional acceptance are separate.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import uuid

import capsule


class EditRejected(ValueError):
    pass


TEXT_FIELDS = ('title', 'description', 'version', 'platform', 'type', 'series_id', 'release_date')
STATUS_FIELDS = ('channel', 'integrity', 'functional', 'review')
STATUS_ALLOWED = {'channel': capsule.CHANNELS, 'integrity': capsule.INTEGRITY,
                  'functional': capsule.FUNCTIONAL, 'review': capsule.REVIEW}
PROMOTIONS = {'channel': {'stable'}, 'integrity': {'hash_verified'},
              'functional': {'passed'}, 'review': {'accepted'}}
IMG_EXT = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.avif'}


def _read(manifest: Path) -> dict:
    if not manifest.is_file() or manifest.is_symlink():
        raise EditRejected('Project manifest is missing or a symbolic link')
    try:
        data = json.loads(manifest.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise EditRejected(f'Cannot load manifest: {exc}') from exc
    errors = capsule.validate(data)
    if errors:
        raise EditRejected('Manifest invalid: ' + '; '.join(errors[:8]))
    return data


def _digest(p: Path) -> str:
    return capsule.sha256_file(p)


def _safe_text(key: str, value: object) -> str:
    if not isinstance(value, str) or len(value) > (12000 if key == 'description' else 240):
        raise EditRejected(f'Invalid {key}: expected short text')
    if any(ord(ch) < 32 and ch not in ('\n', '\t') for ch in value):
        raise EditRejected(f'Invalid {key}: control characters forbidden')
    if key in ('title', 'type') and not value.strip():
        raise EditRejected(f'{key} cannot be empty')
    if key == 'series_id' and value and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]*', value):
        raise EditRejected('series_id must be ASCII identifier without spaces')
    if key == 'release_date' and value:
        try:
            if dt.date.fromisoformat(value).isoformat() != value:
                raise ValueError('non-canonical date')
        except ValueError as exc:
            raise EditRejected('release_date must be YYYY-MM-DD') from exc
    return value.strip() if key != 'description' else value.strip()


def _ids(value: object, possible: set[str], label: str) -> list[str]:
    if not isinstance(value, list) or len(value) > 20000:
        raise EditRejected(f'{label} must be a list')
    if any(not isinstance(x, str) for x in value) or len(set(value)) != len(value) or any(x not in possible for x in value):
        raise EditRejected(f'{label}: unknown or repeated IDs')
    return value


def _verify_all_files(item: dict, by_file: dict, root: Path) -> None:
    fids = item.get('file_ids', [])
    if not fids:
        raise EditRejected('hash_verified needs at least one linked file')
    for fid in fids:
        file = by_file[fid]
        path = capsule.locate(root, file['path'])
        if not path or not path.is_file() or not file.get('sha256'):
            raise EditRejected(f'hash_verified requires present file and recorded hash: {fid}')
        if _digest(path) != file['sha256']:
            raise EditRejected(f'Cannot mark hash_verified: hash mismatch for {fid}')


def preview(manifest: Path, item_id: str, changes: dict, evidence: str = '', root: Path | None = None) -> dict:
    """Read-only preview of a complete metadata update. Changes use an explicit whitelist."""
    manifest = Path(manifest).expanduser().resolve()
    root = Path(root).resolve() if root else manifest.parent
    if root != manifest.parent:
        raise EditRejected('Metadata edit requires the registry in project root')
    data = _read(manifest)
    match = next((it for it in data['items'] if it['id'] == item_id), None)
    if match is None:
        raise EditRejected('Unknown item ID: ' + item_id)
    allowed = set(TEXT_FIELDS) | {'collection', 'tags', 'file_ids', 'preview_file_id', 'supersedes', 'status'}
    if not isinstance(changes, dict) or not changes or set(changes) - allowed:
        raise EditRejected('Empty or unsupported changes: ' + str(set(changes) - allowed if isinstance(changes, dict) else changes))
    proposed = copy.deepcopy(match)
    collection_ids = {c['id'] for c in data['collections']}
    file_map = {f['id']: f for f in data['files']}
    item_ids = {i['id'] for i in data['items']}
    for key in TEXT_FIELDS:
        if key in changes:
            value = _safe_text(key, changes[key])
            if key in ('series_id', 'release_date') and not value:
                proposed.pop(key, None)
            else:
                proposed[key] = value
    if 'collection' in changes:
        if changes['collection'] not in collection_ids:
            raise EditRejected('Unknown collection')
        proposed['collection'] = changes['collection']
    if 'tags' in changes:
        tags = changes['tags']
        if not isinstance(tags, list) or len(tags) > 40 or any(not isinstance(t, str) for t in tags):
            raise EditRejected('tags must contain up to 40 strings')
        tags = [_safe_text('tag', t) for t in tags]
        if any(not tag or len(tag) > 60 for tag in tags) or len({t.casefold() for t in tags}) != len(tags):
            raise EditRejected('Empty/duplicate/oversized tags')
        proposed['tags'] = tags
    if 'file_ids' in changes:
        proposed['file_ids'] = _ids(changes['file_ids'], set(file_map), 'file_ids')
    if 'preview_file_id' in changes:
        fid = changes['preview_file_id']
        if not fid:
            proposed.pop('preview_file_id', None)
        else:
            if fid not in file_map or fid not in proposed.get('file_ids', []):
                raise EditRejected('Preview must be a file linked to this item')
            if Path(file_map[fid]['path']).suffix.lower() not in IMG_EXT:
                raise EditRejected('Preview must be an image file (PNG/JPG/WebP/GIF/AVIF)')
            proposed['preview_file_id'] = fid
    if proposed.get('preview_file_id') and proposed['preview_file_id'] not in proposed.get('file_ids', []):
        proposed.pop('preview_file_id', None)
    if 'supersedes' in changes:
        old_id = changes['supersedes']
        links = [r for r in proposed.get('relations', []) if r.get('type') != 'supersedes']
        if old_id:
            if old_id == item_id or old_id not in item_ids:
                raise EditRejected('supersedes must reference a different existing item')
            old = next(i for i in data['items'] if i['id'] == old_id)
            if old.get('type') != proposed.get('type'):
                raise EditRejected('superseded item must have the same type')
            # A previous release cannot also point (directly or transitively) to this one.
            seen = set()
            current = old_id
            while current:
                if current == item_id:
                    raise EditRejected('supersedes relationship would create a cycle')
                if current in seen:
                    raise EditRejected('existing supersedes relationship contains a cycle')
                seen.add(current)
                prev = next((i for i in data['items'] if i['id'] == current), None)
                current = next((r['item_id'] for r in prev.get('relations', []) if r.get('type') == 'supersedes'), '') if prev else ''
            links.append({'type': 'supersedes', 'item_id': old_id})
        if links:
            proposed['relations'] = links
        else:
            proposed.pop('relations', None)
    changes_status = changes.get('status', {})
    if not isinstance(changes_status, dict) or set(changes_status) - set(STATUS_FIELDS):
        raise EditRejected('Unknown status dimension')
    status = proposed.setdefault('status', {})
    for key, val in changes_status.items():
        if val not in STATUS_ALLOWED[key]:
            raise EditRejected(f'Invalid status {key}: {val}')
        status[key] = val
    delta = {}
    for key in set(match) | set(proposed):
        if match.get(key) != proposed.get(key):
            delta[key] = {'old': match.get(key), 'new': proposed.get(key)}
    if not delta:
        raise EditRejected('No changes to save')
    promoted = [k for k in STATUS_FIELDS if changes_status.get(k) in PROMOTIONS[k]
                and match.get('status', {}).get(k) != changes_status[k]]
    if promoted:
        if not isinstance(evidence, str) or len(evidence.strip()) < 12 or len(evidence) > 2000:
            raise EditRejected('Promoting status requires evidence note (min 12 characters)')
        if 'integrity' in promoted:
            _verify_all_files(proposed, file_map, root)
    else:
        if not isinstance(evidence, str) or len(evidence) > 2000:
            raise EditRejected('Invalid evidence note')
    clone = copy.deepcopy(data)
    clone['items'][next(n for n, v in enumerate(data['items']) if v['id'] == item_id)] = proposed
    errors = capsule.validate(clone)
    if errors:
        raise EditRejected('Proposed manifest invalid: ' + '; '.join(errors[:8]))
    return {'manifest': str(manifest), 'root': str(root), 'manifest_sha256': _digest(manifest),
            'item_id': item_id, 'changes': changes, 'evidence': evidence.strip(),
            'changed_fields': sorted(delta), 'diff': delta, 'requires_evidence': promoted}


def _atomic_replace(path: Path, payload: bytes) -> None:
    fd, temp = tempfile.mkstemp(prefix='.capsule-metadata-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(payload)
            out.flush()
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def commit(plan: dict) -> dict:
    """Revalidate against stale edits, append journal event, rebuild HTML, rollback on errors."""
    manifest, root = Path(plan['manifest']).resolve(), Path(plan['root']).resolve()
    site = root / 'INDEX.html'
    if manifest.parent != root or site.is_symlink():
        raise EditRejected('Unexpected registry or HTML path')
    old_data = manifest.read_bytes()
    old_site = site.read_bytes() if site.is_file() else None
    lock = root / '.capsule-import.lock'  # respect the existing ZIP import transaction lock
    edit_lock = root / '.capsule-edit.lock'
    if lock.exists():
        raise EditRejected('ZIP import currently active: finish it before editing metadata')
    if any((root / x).exists() for x in ('.capsule-context.lock', '.capsule-workflow.lock', '.capsule-knowledge.lock', '.capsule-intelligence.lock')):
        raise EditRejected('AI-context update is active; finish it before editing metadata')
    try:
        fd = os.open(edit_lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise EditRejected('Metadata operation in progress (or stale lock exists)') from exc
    os.close(fd)
    updated_manifest = False
    try:
        if any((root / x).exists() for x in ('.capsule-context.lock', '.capsule-workflow.lock', '.capsule-knowledge.lock', '.capsule-intelligence.lock')):
            raise EditRejected('Concurrent AI-context update detected')
        if lock.exists() or _digest(manifest) != plan['manifest_sha256']:
            raise EditRejected('Registry changed since preview. Preview again.')
        new_plan = preview(manifest, plan['item_id'], plan['changes'], plan['evidence'], root)
        if new_plan['diff'] != plan['diff']:
            raise EditRejected('Item changed since preview. Preview again.')
        data = _read(manifest)
        idx = next(i for i, item in enumerate(data['items']) if item['id'] == plan['item_id'])
        original = data['items'][idx]
        revised = copy.deepcopy(original)
        for key, change in new_plan['diff'].items():
            if key in ('status', 'relations', 'tags', 'file_ids') or change['new'] is not None:
                revised[key] = change['new']
            else:
                revised.pop(key, None)
        data['items'][idx] = revised
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
        evt_id = 'metadata-' + uuid.uuid4().hex[:20]
        event = {'id': evt_id, 'kind': 'metadata_update', 'date': now,
                 'description': f'Изменены метаданные «{revised["title"]}»: {", ".join(new_plan["changed_fields"])}.',
                 'item_id': revised['id'],
                 'changes': new_plan['diff'],
                 'source': {'kind': 'user_confirmed_metadata_edit'}}
        if new_plan['evidence']:
            event['evidence'] = new_plan['evidence']
        data['events'].append(event)
        errors = capsule.validate(data)
        if errors:
            raise EditRejected('Invalid resulting manifest: ' + '; '.join(errors[:8]))
        page_data = capsule.augment(data, root, root)
        html_bytes = capsule.page(page_data).encode('utf-8')
        manifest_bytes = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        _atomic_replace(manifest, manifest_bytes)
        updated_manifest = True
        _atomic_replace(site, html_bytes)
        capsule.sync_library(root)
        return {'item_id': revised['id'], 'event_id': evt_id, 'fields': new_plan['changed_fields'],
                'manifest': str(manifest), 'catalog': str(site)}
    except Exception:
        if updated_manifest:
            _atomic_replace(manifest, old_data)
            if old_site is None:
                site.unlink(missing_ok=True)
            else:
                _atomic_replace(site, old_site)
        raise
    finally:
        edit_lock.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['preview', 'update'])
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--item', required=True, help='Existing item ID')
    parser.add_argument('--title')
    parser.add_argument('--description')
    parser.add_argument('--version')
    parser.add_argument('--platform')
    parser.add_argument('--type')
    parser.add_argument('--collection')
    parser.add_argument('--series-id')
    parser.add_argument('--release-date')
    parser.add_argument('--tags', help='Comma-separated tags (empty = remove all)')
    parser.add_argument('--file-ids', help='Comma-separated existing file IDs (empty = detach all)')
    parser.add_argument('--preview-file-id')
    parser.add_argument('--supersedes', help='Existing earlier-version item ID')
    for key in STATUS_FIELDS:
        parser.add_argument('--' + key)
    parser.add_argument('--evidence', default='', help='Required when promoting status to stable/verified/passed/accepted')
    parser.add_argument('--yes', action='store_true', help='Confirm writing metadata + HTML')
    args = parser.parse_args(argv)
    changes = {}
    for key in TEXT_FIELDS + ('collection', 'preview_file_id', 'supersedes'):
        val = getattr(args, key)
        if val is not None:
            changes[key] = val
    if args.tags is not None:
        changes['tags'] = [x.strip() for x in args.tags.split(',') if x.strip()]
    if args.file_ids is not None:
        changes['file_ids'] = [x.strip() for x in args.file_ids.split(',') if x.strip()]
    statuses = {key: getattr(args, key) for key in STATUS_FIELDS if getattr(args, key) is not None}
    if statuses:
        changes['status'] = statuses
    try:
        plan = preview(args.manifest, args.item, changes, args.evidence)
        print(json.dumps({'item_id': plan['item_id'], 'diff': plan['diff'],
                          'requires_evidence': plan['requires_evidence']}, ensure_ascii=False, indent=2))
        if args.command == 'preview':
            return 0
        if not args.yes:
            print('No changes made. Re-run with --yes to confirm.', file=sys.stderr)
            return 3
        print('UPDATED:', json.dumps(commit(plan), ensure_ascii=False))
        return 0
    except (EditRejected, OSError, ValueError) as exc:
        print('EDIT REJECTED:', str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    sys.exit(main())
