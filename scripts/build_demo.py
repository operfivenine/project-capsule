"""Generate the neutral, fictional Lumen Desk demonstration capsule."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import new_project
import brief
import capsule


def build_demo(destination=None):
    destination = Path(destination or ROOT / 'examples/Lumen-Desk').resolve()
    if destination.exists() and any(destination.iterdir()) and not (destination / '.project-capsule-demo').is_file():
        raise ValueError('Refusing to overwrite a non-demo directory')
    scratch = ROOT / 'build'
    scratch.mkdir(exist_ok=True)
    assert scratch.resolve().is_relative_to(ROOT.resolve())
    with tempfile.TemporaryDirectory(prefix='demo-', dir=scratch) as temporary:
        project = new_project.create(Path(temporary) / 'Lumen-Desk', 'Lumen Desk')
        data = json.loads((project / 'capsule.json').read_text(encoding='utf-8'))
        data['project'].update(description='A small demonstration archive for a fictional note-formatting utility.', baseline='Lumen Desk 0.2.0 · demonstration', brief={'stage':'Demonstration archive; no external product release is claimed.','environment':'Python 3.10+ and its standard library for the sample utility. Capsule desktop viewing optionally uses PySide6.','known_issues':['Sample release records have not been accepted or functionally verified. They demonstrate independent status fields.'],'next_step':'Browse builds and presets, inspect the selected source map, or preview a ZIP import.'})
        data['collections'].append({'id':'presets','title':'Presets','title_en':'Presets'})
        status = {'channel':'unknown','integrity':'hash_recorded','functional':'not_tested','review':'unreviewed'}
        def material(rel, contents, category):
            path = project / rel; path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(contents, str):contents=contents.encode('utf-8')
            path.write_bytes(contents)
            fid='demo-'+hashlib.sha256(rel.encode()).hexdigest()[:16]
            data['files'].append({'id':fid,'path':rel,'display_name':path.name,'category':category,'role':'Demonstration material','presence':'present','size_bytes':len(contents),'sha256':hashlib.sha256(contents).hexdigest(),'source':{'kind':'demonstration'}})
            return fid
        def item(iid,title,collection,fids,description,**more):
            record={'id':iid,'type':'documentation','title':title,'collection':collection,'description':description,'file_ids':fids,'status':dict(status),'source':{'kind':'demonstration'}};record.update(more);data['items'].append(record)
        code='''"""Fictional demo utility: format one note title. No external dependencies."""
def format_title(text):
    return ' '.join(text.strip().split())

if __name__ == '__main__':
    print(format_title('  Hello   capsule  '))
'''
        source_id=material('src/lumen_notes.py',code,'source')
        for version,day in [('0.1.0','2026-01-10'),('0.2.0','2026-02-14')]:
            rel='releases/Lumen_Desk_'+version+'.zip';path=project/rel;path.parent.mkdir(exist_ok=True)
            with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
                info=zipfile.ZipInfo('src/lumen_notes.py',date_time=(2026,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,code+'\n# Demonstration version '+version+'\n')
            fid=material(rel,path.read_bytes(),'release')
            item('lumen-'+version,'Lumen Desk · '+version,'builds',[fid],'A fictional source snapshot. The date is an archive label; successful execution is not claimed.',type='release',version=version,release_date=day,platform='Python / source',series_id='lumen-desk')
        guide=material('docs/USER_GUIDE.md','# Lumen Desk demo\n\nThis fictional utility normalizes whitespace in a note title. All project data is synthetic. No installer, external service, or personal archive is included.\n','document')
        item('guide','Lumen Desk · guide','docs',[guide],'A short guide for the fictional sample utility.')
        for name,color,bg in [('Daylight','#dfbc7d','#20242f'),('Midnight','#9b9be0','#181824')]:
            preview=material('presets/'+name.lower()+'.svg',f'<svg xmlns="http://www.w3.org/2000/svg" width="720" height="405" viewBox="0 0 720 405"><rect width="720" height="405" fill="{bg}"/><rect x="160" y="65" width="400" height="275" rx="25" fill="none" stroke="{color}" stroke-width="3"/><path d="M205 140H510M205 190H460M205 240H490" stroke="{color}" stroke-width="12" stroke-linecap="round"/><circle cx="510" cy="285" r="18" fill="{color}"/></svg>','image')
            preset=material('presets/'+name.lower()+'.json',json.dumps({'name':name,'accent':color,'background':bg},indent=2)+'\n','data')
            item('preset-'+name.lower(),name,'presets',[preset,preview],'A synthetic appearance preset demonstrating the configurable gallery layout.',type='preset',version='1.0',preview_file_id=preview)
        source_file=next(f for f in data['files'] if f['id']==source_id)
        working={'recorded_at':'2026-12-03','project':'Lumen Desk','version':'0.2.0','build':2,'platform':'Python / source','files':[{'logical_path':'lumen_notes.py','file_id':source_id,'path':source_file['path'],'sha256':source_file['sha256'],'layer':'selected-demo-source'}],'build_references':[],'verification':'Synthetic demonstration. No runtime test or external release is claimed.'}
        working_id=material('ai/WORKING_SOURCE.json',json.dumps(working,indent=2)+'\n','data')
        review={'project':'Lumen Desk','version':'0.2.0','build':2,'platform':'Python / source','item_id':'demo-review','verdict_en':'Demonstration only. Files and a selected source map are present; functional verification and user acceptance are not claimed.','verdict_ru':'Только демонстрация. Файлы и выбранная карта исходников сохранены; функциональная проверка и приёмка не заявляются.','confirmed_en':['The example data was generated locally and contains no personal project files.'],'confirmed_ru':['Пример создан из синтетических данных и не содержит файлов личных проектов.'],'issues_en':['No real-world release or test coverage is represented.'],'issues_ru':['Реальный релиз и покрытие испытаниями не заявляются.'],'scope_en':'Synthetic example; no conversation history was imported.','scope_ru':'Синтетический пример; история диалогов не импортировалась.'}
        review_id=material('ai/VERSION_SUMMARY.json',json.dumps(review,ensure_ascii=False,indent=2)+'\n','data')
        item('demo-review','Lumen Desk · context and sources','docs',[working_id,review_id],'An explicit source map and synthetic state review. It does not claim that a real product was tested.')
        (project/'capsule.json').write_bytes(brief.encoded(data))
        config=json.loads((project/'catalog-view.json').read_text(encoding='utf-8'))
        config['sections'].insert(3,{'id':'presets','title':'Пресеты','title_en':'Presets','description':'Галерея демонстрационных оформлений','description_en':'Demonstration appearance gallery','icon':'theme','collections':['presets'],'layout':'gallery'})
        config['overview_sections']=['builds','presets','docs','library','all','ai']
        (project/'catalog-view.json').write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        brief.refresh(project)
        (project/'.project-capsule-demo').write_text('Generated by scripts/build_demo.py. Synthetic data only.\n',encoding='utf-8')
        destination.mkdir(parents=True,exist_ok=True)
        shutil.copytree(project,destination,dirs_exist_ok=True)
    return destination


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    print(build_demo(args.output))
