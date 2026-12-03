"""Create a portable Capsule project without overwriting existing files."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import sys
import capsule
import brief
import catalog_view

BASE = Path(__file__).resolve().parents[1]


def create(destination, name, language='en'):
    destination = Path(destination).expanduser().resolve()
    name = name.strip()
    if not name or len(name) > 120 or any(ord(c) < 32 for c in name):
        raise ValueError('Project name must contain 1–120 printable characters')
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise ValueError('Choose a new or completely empty folder; existing files are never overwritten')
    destination.mkdir(parents=True, exist_ok=True)
    for folder in ('tools', 'templates', 'ai', 'assets'):
        (destination / folder).mkdir()
    for path in (BASE / 'tools').glob('*.py'):
        shutil.copy2(path, destination / 'tools' / path.name)
    for path in (BASE / 'templates').glob('*.html'):
        shutil.copy2(path, destination / 'templates' / path.name)
    for name_asset in ('capsule.png', 'capsule.ico'):
        if (BASE / 'assets' / name_asset).is_file():
            shutil.copy2(BASE / 'assets' / name_asset, destination / 'assets' / name_asset)
    skill = next((p for p in (BASE / 'skill/project-capsule', BASE / 'ai', BASE.parent) if (p / 'SKILL.md').is_file()), None)
    if skill is None:
        raise ValueError('Missing Project Capsule Skill in this distribution')
    shutil.copy2(skill / 'SKILL.md', destination / 'ai/SKILL.md')
    if (skill / 'references').is_dir():
        shutil.copytree(skill / 'references', destination / 'ai/references')
    for launcher in ('START_CAPSULE.bat', 'START_CAPSULE.sh', 'OPEN_LIBRARY.bat', 'OPEN_LIBRARY.sh'):
        if (BASE / launcher).is_file():
            shutil.copy2(BASE / launcher, destination / launcher)
    if (BASE / 'requirements-desktop.txt').is_file():
        shutil.copy2(BASE / 'requirements-desktop.txt', destination / 'requirements-capsule-desktop.txt')
    if (BASE / 'LICENSE').is_file():
        shutil.copy2(BASE / 'LICENSE', destination / 'ai/PROJECT_CAPSULE_LICENSE.txt')
    version_file = next((p for p in (BASE / 'VERSION', BASE / 'ai/PROJECT_CAPSULE_VERSION') if p.is_file()), None)
    if version_file:
        shutil.copy2(version_file, destination / 'ai/PROJECT_CAPSULE_VERSION')
    data = {'schema_version': '0.1', 'project': {'id': 'project-' + hashlib.sha256(name.encode()).hexdigest()[:12], 'name': name, 'language': language, 'description': 'A portable archive of application files and reviewed project context.'}, 'collections': [{'id': 'overview', 'title': 'Overview'}, {'id': 'builds', 'title': 'Builds'}, {'id': 'docs', 'title': 'Documentation'}, {'id': 'library', 'title': 'Archive and library'}, {'id': 'history', 'title': 'History'}, {'id': 'imports', 'title': 'Imported archives'}, {'id': 'files', 'title': 'All files'}, {'id': 'ai', 'title': 'For AI'}], 'items': [], 'files': [], 'events': []}
    (destination / 'DECISIONS.md').write_text('# Decisions\n\nNo decisions have been recorded. Add dated decisions explicitly agreed with the user.\n', encoding='utf-8')
    (destination / 'README_FIRST.md').write_text('# ' + name.replace('`', "'") + '\n\nOpen [LIBRARY.html](LIBRARY.html) in a browser. The classic view is [INDEX.html](INDEX.html).\n\nFor continuation, read [PROJECT_STATE.md](PROJECT_STATE.md), [SOURCE_MAP.md](SOURCE_MAP.md), then [the Skill](ai/SKILL.md).\n\nAfter an authorized update: reconcile project.brief in capsule.json, preview `python tools/brief.py preview`, then run `python tools/brief.py refresh --yes` and `python tools/check_context.py`. External tools and dependencies can be installed separately. Optional native viewing: `python -m pip install -r requirements-capsule-desktop.txt`, then `python tools/library_window.py`.\n', encoding='utf-8')
    # Keep the five longstanding bootstrap identities for schema/tool compatibility.
    paths = [('ai/SKILL.md', 'AI instructions'), ('PROJECT_STATE.md', 'Current state'), ('DECISIONS.md', 'Decisions'), ('SOURCE_MAP.md', 'Source map'), ('README_FIRST.md', 'Entry point')]
    for index, (rel, role) in enumerate(paths, 1):
        data['files'].append({'id': 'bootstrap-doc-' + str(index), 'path': rel, 'display_name': Path(rel).name, 'role': role, 'presence': 'present', 'source': {'kind': 'generated_bootstrap'}})
    data['items'].append({'id': 'bootstrap-ai-bundle', 'type': 'documentation', 'title': 'Portable project context', 'collection': 'ai', 'description': 'Instructions, current state, decisions and source navigation.', 'file_ids': [f['id'] for f in data['files']], 'status': {'channel': 'unknown', 'integrity': 'hash_recorded', 'functional': 'not_tested', 'review': 'unreviewed'}, 'source': {'kind': 'generated_bootstrap'}})
    # Generate the initial factual brief after registry identities exist.
    payloads = brief.documents(data, destination)
    for rel, content in payloads.items():
        (destination / rel).write_bytes(content)
    for f in data['files']:
        path = destination / f['path']; f['sha256'] = capsule.sha256_file(path); f['size_bytes'] = path.stat().st_size
    (destination / 'capsule.json').write_bytes(brief.encoded(data))
    (destination / 'catalog-view.json').write_text(json.dumps({'version': 1, 'sections': catalog_view.default_sections(data)}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    brief.refresh(destination)
    return destination


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--name', required=True)
    parser.add_argument('--language', choices=['en', 'ru'], default='en')
    args = parser.parse_args()
    try:
        print('CREATED:', create(args.destination, args.name, args.language))
    except (ValueError, OSError) as exc:
        print('ERROR:', exc, file=sys.stderr); raise SystemExit(2)
