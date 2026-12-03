#!/usr/bin/env python3
"""Project Capsule v0.7 -- synchronous, offline workflow-event logging.

Records build/test/dependency events without declaring releases accepted.
``run`` executes only an explicitly supplied local command (no shell), captures
its actual exit code and writes a local log; imported binaries are never run
implicitly. ``record`` is for externally performed operations and is labeled
as an agent/user declaration rather than a captured execution.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

import capsule

LIMIT = 4000
MAX_PATH = 700
LOCKS = ('.capsule-import.lock', '.capsule-edit.lock', '.capsule-context.lock', '.capsule-knowledge.lock', '.capsule-intelligence.lock')


class WorkflowRejected(ValueError):
    pass


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def _short(value: str, label: str, limit: int = LIMIT, required: bool = False) -> str:
    if not isinstance(value, str):
        raise WorkflowRejected(f'{label} must be text')
    value = value.strip()
    if (required and not value) or len(value) > limit or '\x00' in value:
        raise WorkflowRejected(f'Invalid {label} (maximum {limit} characters)')
    return value


def _path(root: Path, path: str | None, label: str) -> str | None:
    if not path:
        return None
    if not capsule.safe_rel(path) or len(path) > MAX_PATH or capsule.locate(root, path) is None:
        raise WorkflowRejected(f'Unsafe {label}: {path!r}; paths must be relative to Capsule root')
    return path


def _load(manifest: Path) -> dict:
    if manifest.name != 'capsule.json' or manifest.is_symlink():
        raise WorkflowRejected('Expected non-symlink capsule.json in project root')
    try:
        data = json.loads(manifest.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, ValueError) as exc:
        raise WorkflowRejected('Cannot read capsule.json') from exc
    errors = capsule.validate(data)
    if errors:
        raise WorkflowRejected('Invalid registry: ' + '; '.join(errors[:8]))
    return data


def _write(path: Path, content: bytes):
    fd, temp = tempfile.mkstemp(prefix='.capsule-workflow-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
            stream.flush()
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def _event_key(value):
    if value is None:
        return None
    return _short(value, 'event-key', 120, True)


def _new_event(kind, *, command='', exit_code=None, summary='', package='', old='', new='', reason='',
               artifact='', log='', item_id='', event_key=None, captured=False, duration_ms=None):
    if kind not in ('build', 'test', 'dependency'):
        raise WorkflowRejected('Expected build, test or dependency')
    item_id = _short(item_id, 'item ID', 128)
    summary = _short(summary, 'summary', 1000)
    event_key = _event_key(event_key)
    result = None
    details = {}
    if kind in ('build', 'test'):
        command = _short(command, 'command', 2000, True)
        if isinstance(exit_code, bool) or not isinstance(exit_code, int) or not -2147483648 <= exit_code <= 2147483647:
            raise WorkflowRejected('Build/test requires a recorded integer exit code')
        result = 'passed' if exit_code == 0 else 'failed'
        details = {'command': command, 'exit_code': exit_code, 'summary': summary}
        if duration_ms is not None:
            details['duration_ms'] = int(duration_ms)
        description = f'{"Сборка" if kind == "build" else "Тесты"}: {"успешно" if exit_code == 0 else "ошибка"} (код {exit_code}) · {summary or command}'
    else:
        package = _short(package, 'package', 200, True)
        old = _short(old, 'old version', 120, True)
        new = _short(new, 'new version', 120, True)
        reason = _short(reason, 'reason', 1000)
        if old == new:
            raise WorkflowRejected('Old and new dependency versions must differ')
        result = 'recorded'
        details = {'package': package, 'old_version': old, 'new_version': new, 'reason': reason}
        description = f'Зависимость {package}: {old} → {new}' + (f' · {reason}' if reason else '')
    entry = {
        'id': 'wf-' + (hashlib.sha256(event_key.encode()).hexdigest()[:24] if event_key else uuid.uuid4().hex[:24]),
        'kind': kind,
        'date': _now(),
        'description': description[:1200],
        'result': result,
        'details': details,
        'source': {'kind': 'workflow_cli', 'verification': 'tool_captured' if captured else 'declared_by_caller'},
    }
    if event_key:
        entry['event_key'] = event_key
    for key, value in [('item_id', item_id), ('artifact_path', artifact), ('log_path', log)]:
        if value:
            entry[key] = value
    return entry


def _canonical_identity(event):
    """Compare duplicate requests without their automatically generated date/id."""
    return {k: v for k, v in event.items() if k not in ('date', 'id')}


@contextmanager
def _transaction(manifest: Path):
    root = manifest.parent
    site = root / 'INDEX.html'
    if manifest.is_symlink() or site.is_symlink() or not root.is_dir():
        raise WorkflowRejected('Manifest/HTML target cannot be a symbolic link')
    for lk in LOCKS:
        if (root / lk).exists():
            raise WorkflowRejected('Another Capsule operation is active: ' + lk)
    lock = root / '.capsule-workflow.lock'
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise WorkflowRejected('Workflow update is already active (or stale lock exists)') from exc
    os.close(fd)
    try:
        for lk in LOCKS:
            if (root / lk).exists():
                raise WorkflowRejected('Another Capsule operation started: ' + lk)
        yield
    finally:
        lock.unlink(missing_ok=True)


def append_event(manifest: Path, event: dict) -> dict:
    """Synchronously append a validated event and rebuild INDEX.html; no status changes."""
    manifest = Path(manifest).expanduser().absolute()
    with _transaction(manifest):
        return _append_event(manifest, event)


def _append_event(manifest: Path, event: dict) -> dict:
    root = manifest.parent
    site = root / 'INDEX.html'
    changed = False
    try:
        data = _load(manifest)
        old_manifest = manifest.read_bytes()
        old_site = site.read_bytes() if site.is_file() else None
        if not isinstance(event, dict) or event.get('kind') not in ('build','test','dependency'):
            raise WorkflowRejected('Invalid workflow event')
        for key in ('artifact_path', 'log_path'):
            if key in event:
                _path(root, event[key], key)
        if event.get('item_id') and event['item_id'] not in {i['id'] for i in data['items']}:
            raise WorkflowRejected('Unknown item_id: ' + event['item_id'])
        previous = next((e for e in data['events'] if e.get('id') == event['id']), None)
        if previous:
            if _canonical_identity(previous) != _canonical_identity(event):
                raise WorkflowRejected('Duplicate event key with different data; use a new key')
            return {'event_id': event['id'], 'duplicate': True, 'catalog': str(site)}
        data['events'].append(event)
        if 'history' not in {c['id'] for c in data['collections']}:
            data['collections'].append({'id': 'history', 'title': 'История'})
        problems = capsule.validate(data)
        if problems:
            raise WorkflowRejected('Invalid resulting registry: ' + '; '.join(problems[:8]))
        rendered = capsule.page(capsule.augment(data, root, root)).encode('utf-8')
        new_json = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        _write(manifest, new_json)
        changed = True
        _write(site, rendered)
        capsule.sync_library(root)
        return {'event_id': event['id'], 'kind': event['kind'], 'result': event['result'], 'catalog': str(site),
                'events_total': len(data['events']), 'duplicate': False}
    except Exception:
        if changed:
            _write(manifest, old_manifest)
            if old_site is not None:
                _write(site, old_site)
            elif site.exists():
                site.unlink()
        raise


def record(manifest: Path, kind: str, *, command='', exit_code=None, summary='', package='', old='', new='', reason='',
           artifact=None, log=None, item_id='', event_key=None, captured=False, duration_ms=None):
    root = Path(manifest).expanduser().absolute().parent
    artifact = _path(root, artifact, 'artifact') or ''
    log = _path(root, log, 'log') or ''
    event = _new_event(kind, command=command, exit_code=exit_code, summary=summary,
                       package=package, old=old, new=new, reason=reason, artifact=artifact,
                       log=log, item_id=item_id, event_key=event_key, captured=captured,
                       duration_ms=duration_ms)
    return append_event(manifest, event)


def _command_text(argv):
    # Store reproducible tokenization without shell interpolation.
    import shlex
    return shlex.join(argv)


def run(manifest: Path, kind: str, argv: list[str], *, summary='', artifact=None, item_id='', event_key=None,
        cwd='', timeout=1800, log=None):
    if kind not in ('build', 'test'):
        raise WorkflowRejected('run supports only build or test')
    if not argv or (len(argv) == 1 and argv[0] == '--'):
        raise WorkflowRejected('run requires an explicit command after --')
    argv = argv[1:] if argv[0] == '--' else argv
    manifest = Path(manifest).expanduser().absolute()
    with _transaction(manifest):
        return _run_locked(manifest, kind, argv, summary, artifact, item_id, event_key,
                           cwd, timeout, log)


def _run_locked(manifest, kind, argv, summary, artifact, item_id, event_key, cwd, timeout, log):
    # locate() returns canonical paths; compare its result against the same root.
    # macOS /var and Windows runner temp folders can resolve through aliases.
    root = manifest.parent.resolve()
    state = _load(manifest)
    summary = _short(summary, 'summary', 1000)
    item_id = _short(item_id, 'item ID', 128)
    if item_id and item_id not in {item['id'] for item in state['items']}:
        raise WorkflowRejected('Unknown item_id: ' + item_id)
    artifact = _path(root, artifact, 'artifact')
    cwd = cwd or '.'
    wd = _path(root, cwd, 'cwd') if cwd != '.' else '.'
    working_dir = capsule.locate(root, wd) if wd != '.' else root
    if not working_dir or not working_dir.is_dir():
        raise WorkflowRejected('Working directory does not exist inside Capsule')
    if not isinstance(timeout, int) or not 1 <= timeout <= 36000:
        raise WorkflowRejected('Timeout must be an integer from 1 to 36000 seconds')
    command = _command_text(argv)
    if len(command) > 2000:
        raise WorkflowRejected('Command too long for event')
    # Hold the project lock from the replay check through event publication.
    if event_key:
        key = _event_key(event_key)
        eid = 'wf-' + hashlib.sha256(key.encode()).hexdigest()[:24]
        prior = next((ev for ev in state['events'] if ev.get('id') == eid), None)
        if prior:
            details = prior.get('details', {})
            matching_summary = (details.get('summary', '') == summary if 'summary' in details
                                else (not summary or summary in prior.get('description', '')))
            if (prior.get('kind') != kind or details.get('command') != command
                    or prior.get('source', {}).get('verification') != 'tool_captured'
                    or details.get('cwd', '.') != cwd
                    or not matching_summary or prior.get('item_id', '') != item_id
                    or (artifact or '') != prior.get('artifact_path', '')
                    or (log is not None and prior.get('log_path') != log)):
                raise WorkflowRejected('Event key already used for a different operation')
            return {'event_id': eid, 'kind': kind, 'result': prior['result'],
                    'catalog': str(root / 'INDEX.html'), 'duplicate': True,
                    'events_total': len(state['events']),
                    'exit_code': details['exit_code'], 'log_path': prior.get('log_path')}
    log = log or ('workflow_logs/' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:10] + '.log')
    log = _path(root, log, 'log')
    target = capsule.locate(root, log)
    if target is None or target.exists() or not target.parent.is_dir() and target.parent != root / 'workflow_logs':
        raise WorkflowRejected('Log path must be new and in an existing folder or workflow_logs/')
    if target.parent == root / 'workflow_logs':
        if target.parent.is_symlink():
            raise WorkflowRejected('workflow_logs/ may not be a symlink')
        target.parent.mkdir(exist_ok=True)
    start = time.monotonic()
    # Explicit CLI command only; never shell=True or implied execution from ZIP.
    with target.open('x', encoding='utf-8') as report:
        report.write('Project Capsule workflow capture\n')
        report.write('Command: ' + command + '\n')
        report.write('CWD: ' + cwd + '\n\n')
        report.flush()
        try:
            proc = subprocess.run(argv, cwd=working_dir, stdout=report, stderr=subprocess.STDOUT,
                                  timeout=timeout, shell=False, check=False)
            code = proc.returncode
        except FileNotFoundError as exc:
            code = 127
            report.write('\nCommand not found: ' + str(exc) + '\n')
        except PermissionError as exc:
            code = 126
            report.write('\nPermission denied: ' + str(exc) + '\n')
        except KeyboardInterrupt:
            code = 130
            report.write('\nCommand interrupted by user\n')
        except subprocess.TimeoutExpired as exc:
            code = 124
            report.write(f'\nCommand timed out after {timeout} seconds: {exc}\n')
        report.write('\nExit code: ' + str(code) + '\n')
    duration_ms = round((time.monotonic() - start) * 1000)
    event = _new_event(kind, command=command, exit_code=code, summary=summary, artifact=artifact,
                       log=log, item_id=item_id, event_key=event_key, captured=True, duration_ms=duration_ms)
    if cwd != '.':
        event['details']['cwd'] = cwd
    result = _append_event(manifest, event)
    result['exit_code'] = code
    result['log_path'] = log
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest='action', required=True)
    for action in ('record', 'run'):
        p = cmds.add_parser(action)
        p.add_argument('kind', choices=('build', 'test', 'dependency') if action == 'record' else ('build', 'test'))
        p.add_argument('--manifest', type=Path, required=True)
        p.add_argument('--summary', default='')
        p.add_argument('--artifact')
        p.add_argument('--item', default='')
        p.add_argument('--event-key')
        if action == 'record':
            p.add_argument('--command', default='')
            p.add_argument('--exit-code', type=int)
            p.add_argument('--log')
            p.add_argument('--package', default='')
            p.add_argument('--old', default='')
            p.add_argument('--new', default='')
            p.add_argument('--reason', default='')
        else:
            p.add_argument('--cwd', default='.')
            p.add_argument('--timeout', type=int, default=1800)
            p.add_argument('--log')
    raw = list(sys.argv[1:] if argv is None else argv)
    command_args = None
    if raw and raw[0] == 'run' and '--' in raw:
        idx = raw.index('--')
        command_args, raw = raw[idx + 1:], raw[:idx]
    opt = parser.parse_args(raw)
    try:
        if opt.action == 'record':
            result = record(opt.manifest, opt.kind, command=opt.command, exit_code=opt.exit_code,
                            summary=opt.summary, package=opt.package, old=opt.old, new=opt.new,
                            reason=opt.reason, artifact=opt.artifact, log=opt.log,
                            item_id=opt.item, event_key=opt.event_key)
        else:
            if not command_args:
                raise WorkflowRejected('Separate the command using -- (e.g., -- python -m unittest)')
            result = run(opt.manifest, opt.kind, command_args, summary=opt.summary, artifact=opt.artifact,
                         item_id=opt.item, event_key=opt.event_key, cwd=opt.cwd,
                         timeout=opt.timeout, log=opt.log)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get('exit_code', 0) == 0 else result['exit_code'] if 1 <= result['exit_code'] <= 125 else 1
    except (WorkflowRejected, OSError, ValueError) as exc:
        print('WORKFLOW ERROR:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    sys.exit(main())
