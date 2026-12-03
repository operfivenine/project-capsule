#!/usr/bin/env python3
"""Project Capsule v0.9: deterministic file classification + cautious linking.

Preview is read-only. Apply requires explicit selection of exact proposal IDs and
confirmation. Never moves, deletes, renames, executes, or reads imported files.
Classification is an organizational label, NOT verified file content.
"""
from __future__ import annotations
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import uuid

import capsule

SCHEMA = 'project-capsule-intelligence-v1'
CATEGORIES = {
    'source', 'release', 'theme', 'image', 'document', 'data', 'report',
    'log', 'media', 'other',
}
EXT_CATEGORIES = {
    'source': {'.py','.pyi','.c','.cc','.cpp','.h','.hpp','.rs','.go','.java','.kt','.js','.jsx','.ts','.tsx','.sh','.bat','.ps1','.glsl','.vert','.frag','.shader','.css','.scss','.swift','.m','.mm','.cs'},
    'release': {'.zip','.7z','.rar','.tar','.gz','.xz','.bz2','.tgz','.dmg','.deb','.rpm','.exe','.msi','.apk','.whl','.appimage'},
    'theme': {'.theme','.preset'},
    'image': {'.png','.jpg','.jpeg','.webp','.gif','.avif','.bmp','.svg','.tif','.tiff'},
    'document': {'.md','.mdx','.rst','.txt','.pdf','.doc','.docx','.html','.htm','.odt'},
    'data': {'.json','.jsonl','.yaml','.yml','.toml','.ini','.csv','.tsv','.xml','.sqlite','.db'},
    'log': {'.log','.trace'},
    'media': {'.mp4','.mkv','.mov','.webm','.mp3','.ogg','.wav','.flac','.aac'},
}
STOPWORDS = {'project','capsule','build','version','release','archive','package',
             'setup','src','app','win','windows','linux','macos','mac','test','fix','new',
             'current','stable','beta','files','file','data','demo','the','and','for'}
LOCKS = ('.capsule-import.lock','.capsule-edit.lock','.capsule-context.lock',
         '.capsule-workflow.lock','.capsule-knowledge.lock')
OWN_LOCK = '.capsule-intelligence.lock'
MAX_PROPOSAL_BYTES = 8 * 1024 * 1024

class IntelligenceRejected(ValueError):
    pass

def _encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8')

def _digest(blob):
    return hashlib.sha256(blob).hexdigest()

def _read_manifest(manifest):
    manifest = Path(manifest).expanduser().absolute()
    if manifest.name != 'capsule.json' or manifest.is_symlink() or not manifest.is_file():
        raise IntelligenceRejected('Expected an existing, regular capsule.json')
    try:
        raw = manifest.read_bytes()
        data = json.loads(raw.decode('utf-8'))
    except (ValueError, UnicodeError, OSError) as e:
        raise IntelligenceRejected('Cannot read manifest') from e
    problems = capsule.validate(data)
    if problems:
        raise IntelligenceRejected('Manifest invalid: ' + '; '.join(problems[:5]))
    return manifest, raw, data

def _classify(path):
    """Classify by path/name only; never claim content verification."""
    name = PurePosixPath(path).name.casefold()
    ext = PurePosixPath(name).suffix
    if re.search(r'(?:sha256sums|checksums|validation|test[-_ ]?results|test[-_ ]?report|report|audit)', name):
        return 'report', 'filename indicates report or checksums', 'medium'
    for cat, exts in EXT_CATEGORIES.items():
        if ext in exts:
            return cat, 'file extension ' + ext, 'high'
    return 'other', 'unknown file extension; no content inspection', 'low'

def _tokens(text):
    text = re.sub(r'(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])', ' ', str(text).casefold())
    return set(x for x in re.findall(r'[^\W_]+', text, re.UNICODE)
               if len(x) >= 3 and x not in STOPWORDS)

def _link_candidates(data):
    """Only suggest a link when basename uniquely matches >=2 distinctive title tokens.
    Treat same-title multi-version matches as ambiguous unless version resolves it.
    """
    by_item = {i['id']: i for i in data['items']}
    already = {fid for it in data['items'] for fid in it.get('file_ids', [])}
    for f in sorted(data['files'], key=lambda z: z['id']):
        if f['id'] in already:
            continue
        basename = PurePosixPath(f['path']).name
        tokens = _tokens(basename)
        matches = []
        for it in data['items']:
            if it.get('collection') in ('ai', 'overview', 'files'):
                continue
            title = _tokens(it.get('title', ''))
            if len(title) < 2 or not title.issubset(tokens):
                continue
            ver = str(it.get('version', '')).strip()
            version_match = bool(ver and ver.replace('.', '_') in basename.replace('.', '_'))
            matches.append((it, version_match))
        if not matches:
            continue
        if len(matches) > 1:
            matches = [(it, match) for it, match in matches if match]
        if len(matches) != 1:
            continue
        it, match = matches[0]
        yield {'id':f'link@{f["id"]}@{it["id"]}', 'kind':'link', 'file_id':f['id'],
               'item_id':it['id'], 'target':it.get('title', it['id']),
               'reason':'unique basename/title token match' + (' + matching version' if match else ''),
               'confidence':'medium'}

def proposal(manifest):
    manifest, raw, data = _read_manifest(manifest)
    proposals = []
    for f in sorted(data['files'], key=lambda z: z['id']):
        if f.get('category'):
            continue
        category, reason, confidence = _classify(f['path'])
        proposals.append({'id':'category@'+f['id'], 'kind':'category',
            'file_id':f['id'], 'path':f['path'], 'category':category,
            'confidence':confidence, 'reason':reason})
    proposals.extend(_link_candidates(data))
    return {'schema':SCHEMA, 'project_id':data['project'].get('id'),
            'manifest_sha256':_digest(raw), 'proposals':proposals,
            'total_files':len(data['files']), 'already_classified':sum(bool(f.get('category')) for f in data['files']),
            'unlinked_files':sum(not any(f['id'] in i.get('file_ids',[]) for i in data['items']) for f in data['files'])}

def _safe_replace(path, content):
    fd, temp = tempfile.mkstemp(prefix='.capsule-organize-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            out.write(content)
            out.flush()
        os.replace(temp,path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def apply(manifest, plan, selected):
    manifest = Path(manifest).expanduser().absolute()
    root = manifest.parent
    selected = list(selected)
    if not selected or len(selected) != len(set(selected)) or any(not isinstance(x,str) for x in selected):
        raise IntelligenceRejected('Select one or more unique proposal IDs')
    if not isinstance(plan,dict) or plan.get('schema') != SCHEMA:
        raise IntelligenceRejected('Invalid intelligence proposal format')
    site = root / 'INDEX.html'
    if site.is_symlink():
        raise IntelligenceRejected('Refusing symlinked INDEX.html')
    if any((root/lock).exists() for lock in LOCKS):
        raise IntelligenceRejected('Another Capsule operation is active')
    try:
        fd = os.open(root/OWN_LOCK,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError as e:
        raise IntelligenceRejected('File organization already active') from e
    os.close(fd)
    old_manifest = None
    old_site = None
    manifest_written = False
    try:
        if any((root/lock).exists() for lock in LOCKS):
            raise IntelligenceRejected('Another Capsule operation started')
        manifest, old_manifest, data = _read_manifest(manifest)
        if plan.get('manifest_sha256') != _digest(old_manifest) or plan.get('project_id') != data['project'].get('id'):
            raise IntelligenceRejected('Manifest changed since preview; generate a new proposal')
        fresh = proposal(manifest)
        if fresh['proposals'] != plan.get('proposals'):
            raise IntelligenceRejected('Proposal no longer matches detected files')
        by_id = {p['id']:p for p in fresh['proposals']}
        if any(k not in by_id for k in selected):
            raise IntelligenceRejected('Unknown or outdated proposal ID selected')
        old_site = site.read_bytes() if site.is_file() else None
        revised = copy.deepcopy(data)
        file_by_id = {f['id']:f for f in revised['files']}
        item_by_id = {i['id']:i for i in revised['items']}
        applied = []
        for key in selected:
            p = by_id[key]
            if p['kind'] == 'category':
                f = file_by_id[p['file_id']]
                if f.get('category'):
                    raise IntelligenceRejected('File is already categorized')
                f['category'] = p['category']
                f['category_evidence'] = {'kind':'user_confirmed_extension_rule','reason':p['reason']}
            else:
                it = item_by_id[p['item_id']]
                if p['file_id'] not in it.get('file_ids',[]):
                    it.setdefault('file_ids',[]).append(p['file_id'])
            applied.append({'kind':p['kind'], 'file_id':p['file_id'],
                            'value':p.get('category',p.get('item_id')), 'proposal_id':key})
        revised['events'].append({'id':'organization-'+uuid.uuid4().hex[:20],
            'kind':'file_organization','date':datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'description':f'Пользователь подтвердил {len(applied)} предложений по организации файлов; содержимое файлов не изменялось.',
            'details':{'applied':applied},'source':{'kind':'user_confirmed_intelligence_preview',
                                                   'verification':'filename_extension_only'}})
        errs = capsule.validate(revised)
        if errs:
            raise IntelligenceRejected('Result invalid: '+'; '.join(errs[:5]))
        html_bytes = capsule.page(capsule.augment(revised,root,root)).encode('utf-8')
        manifest_bytes = (json.dumps(revised,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
        _safe_replace(manifest,manifest_bytes)
        manifest_written = True
        _safe_replace(site,html_bytes)
        capsule.sync_library(root)
        return {'applied':applied,'manifest':str(manifest),'catalog':str(site),
                'category_count':sum(x['kind']=='category' for x in applied),
                'link_count':sum(x['kind']=='link' for x in applied)}
    except Exception:
        if manifest_written:
            _safe_replace(manifest,old_manifest)
            if old_site is None:
                site.unlink(missing_ok=True)
            else:
                _safe_replace(site,old_site)
        raise
    finally:
        (root/OWN_LOCK).unlink(missing_ok=True)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    prev=sub.add_parser('preview',help='Read-only classification and link suggestions')
    prev.add_argument('--manifest',type=Path,required=True)
    prev.add_argument('--output',type=Path,help='Save proposal JSON outside project if desired')
    conf=sub.add_parser('apply',help='Apply explicitly selected suggestions')
    conf.add_argument('--manifest',type=Path,required=True)
    conf.add_argument('--proposal',type=Path,required=True)
    conf.add_argument('--select',action='append',default=[],metavar='PROPOSAL_ID')
    conf.add_argument('--yes',action='store_true',help='Required acknowledgment of changes')
    args=p.parse_args(argv)
    try:
        if args.command=='preview':
            out=proposal(args.manifest)
            if args.output:
                if args.output.is_symlink():
                    raise IntelligenceRejected('Unsafe proposal output path')
                args.output.write_bytes(_encoded(out))
                print('Proposal:',args.output)
            else:
                print(json.dumps(out,indent=2,ensure_ascii=False))
        else:
            if not args.yes:
                raise IntelligenceRejected('Explicit --yes required')
            if args.proposal.stat().st_size > MAX_PROPOSAL_BYTES:
                raise IntelligenceRejected('Proposal too large')
            obj=json.loads(args.proposal.read_text(encoding='utf-8'))
            print(json.dumps(apply(args.manifest,obj,args.select),indent=2,ensure_ascii=False))
        return 0
    except (IntelligenceRejected, OSError, ValueError, KeyError) as e:
        print('ERROR:',e,file=sys.stderr)
        return 2

if __name__=='__main__':
    sys.exit(main())
