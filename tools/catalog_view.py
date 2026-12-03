"""Read presentation settings and propose readable historical labels without changing registry facts."""
import argparse
import json
from pathlib import Path
import re


def propose(data):
    files = {f['id']: f for f in data.get('files', [])}
    result = {}
    for item in data.get('items', []):
        if item.get('source', {}).get('kind') != 'historical_archive':
            continue
        families = {}
        evidence = []
        for fid in item.get('file_ids', []):
            f = files.get(fid, {})
            name = f.get('path', '').rsplit('/', 1)[-1]
            # Version must start immediately after a family delimiter. Ignore dates and SDK numbers elsewhere.
            m = re.match(r'(.+?)[_-]v?(\d+(?:\.\d+)+)(?=[_.-]|$)', name, re.I)
            if not m:
                continue
            family = re.sub(r'[_-]+', ' ', m[1]).strip()
            families.setdefault(family, set()).add(m[2])
            evidence.append({'file_id': fid, 'path': f['path'], 'family': family, 'version': m[2]})
        if len(families) != 1:
            continue  # Mixed/unknown families need a human or AI review, never a guessed umbrella title.
        family, versions = next(iter(families.items()))
        versions = sorted(versions, key=lambda v: tuple(map(int, v.split('.'))))
        version_label = versions[0] if len(versions) == 1 else versions[0] + '–' + versions[-1]
        result[item['id']] = {
            'title': family + ' · ' + version_label,
            'version_label': version_label,
            'versions': versions,
            'date_label': item.get('release_date', ''),
            'basis': 'Версии извлечены из имён прикреплённых файлов; диапазон не означает наличие всех промежуточных версий.',
            'evidence': evidence,
        }
    return result



def default_sections(data):
    sections = [
        {'id':'overview','title':'Обзор проекта','title_en':'Project overview','icon':'home'},
        {'id':'all','title':'Все материалы','title_en':'All materials','icon':'grid','description':'Дерево папок и прямые ссылки','description_en':'Folder tree and direct links'},
        {'id':'builds','title':'Сборки и версии','title_en':'Builds and versions','icon':'build','collections':['builds'],'description':'Версии и патчи','description_en':'Versions and patches'},
        {'id':'docs','title':'Документация','title_en':'Documentation','icon':'docs','collections':['docs'],'description':'Руководства и SDK','description_en':'Guides and SDK'},
        {'id':'library','title':'Архив и библиотека','title_en':'Archive and library','icon':'archive','collections':['library','imports'],'description':'Материалы и редакции','description_en':'Materials and editions'},
    ]
    standard = {'overview','all','builds','docs','library','imports','history','files','ai','favorites'}
    for col in data.get('collections', []):
        if col['id'] not in standard:
            section = {'id':col['id'],'title':col['title'],'title_en':col.get('title_en',col['title']),'icon':'theme','collections':[col['id']]}
            if any(it.get('preview_file_id') for it in data.get('items', []) if it['collection']==col['id']):
                section['layout']='gallery'
            sections.append(section)
    sections += [{'id':'favorites','title':'Избранное','title_en':'Favorites','icon':'star'},{'id':'ai','title':'Для ИИ','title_en':'For AI','icon':'ai','description':'Навигация по знаниям для LLM','description_en':'Knowledge navigation for LLMs'}]
    return sections


def load(root, data):
    path = root / 'catalog-view.json'
    config = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if not isinstance(config, dict):
        raise ValueError('catalog-view.json must contain an object')
    if config.get('version', 1) != 1:
        raise ValueError('Unsupported catalog-view version')
    sections = config.get('sections', default_sections(data))
    config['sections'] = sections
    config.setdefault('overview_sections', [s['id'] for s in sections if s['id'] not in ['overview','favorites']])
    ids = set()
    for section in sections:
        sid = section.get('id', '')
        if not re.fullmatch(r'[a-z][a-z0-9_-]*', sid) or sid in ids or sid in ('settings', 'detail'):
            raise ValueError('Invalid or duplicate section id: ' + sid)
        ids.add(sid)
        if not isinstance(section.get('title'), str):
            raise ValueError('Section title must be a string')
        if any(not isinstance(section.get(k, []), list) or not all(isinstance(v, str) for v in section.get(k, [])) for k in ('collections', 'extensions', 'paths')):
            raise ValueError('Section filters must be string lists')
    known = {i['id'] for i in data.get('items', [])}
    if set(config.get('cards', {})) - known:
        raise ValueError('Presentation references unknown item IDs')
    for s in default_sections(data):
        if s['id'] not in ids and s['id'] not in ('overview','all','builds','docs','library','favorites','ai'):
            sections.append(s)
    return config


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.manifest.read_text(encoding='utf-8'))
    args.output.write_text(json.dumps({'cards': propose(data)}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Wrote presentation proposal; registry unchanged')
