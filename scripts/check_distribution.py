"""Check the public distribution for private paths, missing local links and source syntax."""
from pathlib import Path
import ast
import json
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
EXCLUDED={'__pycache__','.git','.venv','build','dist'}


def public_files(root=ROOT):
    root=Path(root)
    for path in sorted(root.rglob('*')):
        rel=path.relative_to(root)
        if not path.is_file() or any(p in EXCLUDED for p in rel.parts):continue
        if len(rel.parts)>2 and rel.parts[:2]==('examples','Lumen-Desk') and rel.parts[2] in ('tools','templates'):continue
        if rel.parts[:2]==('examples','Lumen-Desk') and path.name.startswith(('OPEN_LIBRARY.','START_CAPSULE.')):continue
        if path.suffix=='.pyc' or path.name.endswith('.tmp'):continue
        yield path


def check(root=ROOT):
    root=Path(root).resolve();errors=[];count=0
    forbidden=re.compile(r'(?:[A-Za-z]:[\\/]+Users[\\/]+[^\s<>]+|/' + r'Users/[^\s<>]+|github_pat_[A-Za-z0-9_]{20,}|ghp_[A-Za-z0-9]{30,})')
    for path in public_files(root):
        count+=1
        if path.is_symlink():errors.append('Symlink in public files: '+str(path));continue
        if path.suffix.lower() not in ('.md','.py','.html','.json','.txt','.yml','.yaml','.sh','.bat','.svg') and path.name not in ('.gitignore','.gitattributes','LICENSE','VERSION'):continue
        text=path.read_text(encoding='utf-8-sig')
        if forbidden.search(text):errors.append('Private path or credential-like text: '+str(path.relative_to(root)))
        if path.suffix=='.py':
            try:ast.parse(text,filename=str(path.relative_to(root)))
            except SyntaxError as exc:errors.append(str(exc))
        if path.suffix=='.md':
            # Code examples may contain placeholder paths; Markdown links must resolve.
            text=re.sub(r'```[\s\S]*?```','',text)
            for link in re.findall(r'!?\[[^\]]*\]\(([^)]+)\)',text):
                target=link.split('#')[0].strip('<>')
                if not target or re.match(r'[a-z]+:',target):continue
                if not (path.parent/target).is_file():errors.append(str(path.relative_to(root))+': missing link '+target)
    skill=root/'skill/project-capsule'
    for path in (skill/'references').glob('*.md'):
        if path.name not in (skill/'SKILL.md').read_text(encoding='utf-8') and path.name!='current-brief.md':
            errors.append('Undiscoverable Skill reference: '+path.name)
    if not (root/'LICENSE').read_text(encoding='utf-8').startswith('MIT License'):
        errors.append('Expected MIT license')
    return errors,count


if __name__=='__main__':
    errors,count=check()
    for error in errors:print('ERROR:',error)
    if not errors:print('OK:',count,'public files; no private paths, broken local Markdown links or Python syntax errors found')
    raise SystemExit(bool(errors))
