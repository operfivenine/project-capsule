"""Build a standalone offline library from a Capsule registry."""
from pathlib import Path
import argparse
import json
import os
import re
import tempfile
import capsule
import catalog_view


def render(data, root):
    root = Path(root).resolve()
    errors = capsule.validate(data)
    if errors:
        raise ValueError('; '.join(errors))
    data = capsule.augment(data, root)
    data['catalog_view'] = catalog_view.load(root, data)
    summary = capsule.locate(root, 'ai/VERSION_SUMMARY.json')
    data['version_summary'] = json.loads(summary.read_text(encoding='utf-8')) if summary and summary.is_file() else None
    import brief
    data['brief_status'] = brief.status(root)
    inline = json.dumps(data, ensure_ascii=True, separators=(',', ':')).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    template = root / 'templates/library.html'
    if not template.is_file():
        template = Path(__file__).resolve().parents[1] / 'templates/library.html'
    slots = {'TITLE': capsule.esc(data['project']['name']), 'STATIC': capsule.static_html(data), 'DATA': inline}
    return re.sub(r'@@(TITLE|STATIC|DATA)@@', lambda m: slots[m[1]], template.read_text(encoding='utf-8'))


def build(root=None):
    root = Path(root or Path(__file__).resolve().parents[1]).resolve()
    path = root / 'LIBRARY.html'
    if path.is_symlink():
        raise ValueError('Refusing symlinked library')
    data = json.loads((root / 'capsule.json').read_text(encoding='utf-8'))
    contents = render(data, root)
    fd, temp = tempfile.mkstemp(prefix='.capsule-library-', dir=root)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
            stream.write(contents)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    return path


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    print('Built:', build(args.project))
