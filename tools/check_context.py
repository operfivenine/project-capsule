"""Check the portable current brief and selected source references; never execute project code."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import re
import capsule


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(root):
    root = Path(root).resolve()
    errors = []
    if not (root / 'ai/WORKING_SOURCE.json').is_file():
        import brief
        return [] if brief.status(root)['current'] else ['Current brief requires reconciliation: run tools/brief.py preview, then refresh --yes after review']
    if (root / 'ai/BRIEF_REVIEW.json').is_file():
        import brief
        if not brief.status(root)['current']:
            errors.append('Current brief requires reconciliation')
    try:
        working = json.loads((root / 'ai/WORKING_SOURCE.json').read_text(encoding='utf-8'))
        review = json.loads((root / 'ai/VERSION_SUMMARY.json').read_text(encoding='utf-8'))
        registry = json.loads((root / 'capsule.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        return ['Cannot read context sources: ' + str(exc)]
    facts = {k: working[k] for k in ('version', 'build', 'platform')}
    if any(review.get(k) != v for k, v in facts.items()):
        errors.append('Working source and version review disagree on version/build/platform')
    expected = dict(facts, working_source_sha256=digest(root / 'ai/WORKING_SOURCE.json'), version_summary_sha256=digest(root / 'ai/VERSION_SUMMARY.json'))
    for name in (() if (root / 'ai/BRIEF_REVIEW.json').is_file() else ('PROJECT_STATE.md', 'SOURCE_MAP.md')):
        path = root / name
        try:
            text = path.read_text(encoding='utf-8')
            match = re.search(r'<!-- CAPSULE_CURRENT_CONTEXT (\{[^\n]*\}) -->', text)
            if not match or json.loads(match[1]) != expected:
                errors.append(name + ': brief not reconciled with current context sources')
            for link in re.findall(r'\]\(([^)]+)\)', text):
                target = link.split('#')[0]
                if '://' not in target and target and not (root / target).is_file():
                    errors.append(name + ': missing local link ' + target)
        except (OSError, ValueError) as exc:
            errors.append(name + ': ' + str(exc))
    files = {f['id']: f for f in registry['files']}
    seen = set()
    for entry in working.get('files', []) + working.get('build_references', []):
        logical = entry.get('logical_path', '')
        if not capsule.safe_rel(logical):
            errors.append('Unsafe logical source path: ' + str(logical)); continue
        rel = PurePosixPath(entry['path'])
        located = capsule.locate(root, entry['path'])
        if located is None:
            errors.append('Unsafe source path: ' + str(entry['path'])); continue
        target = located.resolve()
        if rel.is_absolute() or '..' in rel.parts or not target.is_relative_to(root):
            errors.append('Non-portable source path: ' + str(rel)); continue
        record = files.get(entry['file_id'])
        if not record or record['path'] != entry['path'] or record.get('sha256') != entry['sha256']:
            errors.append('Source map and registry disagree: ' + logical)
        if not target.is_file() or digest(target) != entry['sha256']:
            errors.append('Missing or changed source: ' + logical)
        if entry in working.get('files', []):
            if logical in seen:
                errors.append('Ambiguous effective source path: ' + logical)
            seen.add(logical)
    for name in ('PROJECT_STATE.md', 'SOURCE_MAP.md', 'ai/WORKING_SOURCE.json', 'ai/VERSION_SUMMARY.json'):
        record = next((f for f in files.values() if f['path'] == name), None)
        if not record or record.get('sha256') != digest(root / name):
            errors.append('Document hash not synchronized: ' + name)
    return errors


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    errors = check(args.root)
    for error in errors:
        print('ERROR:', error)
    if not errors:
        print('OK: current brief, selected source paths and recorded hashes agree; no application code executed')
    raise SystemExit(bool(errors))
