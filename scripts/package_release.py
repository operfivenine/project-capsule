"""Build small source, complete Skill, and standalone synthetic demo release ZIPs."""
from pathlib import Path
import argparse
import hashlib
import shutil
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from check_distribution import public_files,check
from build_demo import build_demo


def zip_files(path, entries):
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        for source,name in sorted(entries,key=lambda pair:pair[1]):
            info=zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=(0o100755 if source.suffix=='.sh' else 0o100644)<<16
            archive.writestr(info,source.read_bytes())


def package(output=None):
    output=Path(output or ROOT/'dist').resolve();output.mkdir(parents=True,exist_ok=True)
    demo=build_demo()
    errors,_=check()
    if errors:raise ValueError('\n'.join(errors))
    version=(ROOT/'VERSION').read_text(encoding='utf-8').strip()
    prefix='Project-Capsule-'+version
    paths=[]
    source=output/(prefix+'.zip');zip_files(source,[(p,prefix+'/'+p.relative_to(ROOT).as_posix()) for p in public_files()]);paths.append(source)
    scratch=ROOT/'build';scratch.mkdir(exist_ok=True)
    assert scratch.resolve().is_relative_to(ROOT.resolve())
    with tempfile.TemporaryDirectory(prefix='skill-',dir=scratch) as temporary:
        skill=Path(temporary)/'project-capsule';shutil.copytree(ROOT/'skill/project-capsule',skill)
        runtime=skill/'runtime';runtime.mkdir()
        for name in ['tools','templates','assets']:
            shutil.copytree(ROOT/name,runtime/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc','screenshots'))
        for name in ['VERSION','LICENSE','requirements-desktop.txt','OPEN_LIBRARY.bat','OPEN_LIBRARY.sh','START_CAPSULE.bat','START_CAPSULE.sh']:
            shutil.copy2(ROOT/name,runtime/name)
        skill_zip=output/('Project-Capsule-Skill-'+version+'.zip');zip_files(skill_zip,[(p,'project-capsule/'+p.relative_to(skill).as_posix()) for p in skill.rglob('*') if p.is_file()]);paths.append(skill_zip)
    demo_zip=output/('Project-Capsule-Demo-'+version+'.zip');zip_files(demo_zip,[(p,'Lumen-Desk/'+p.relative_to(demo).as_posix()) for p in demo.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc']);paths.append(demo_zip)
    (output/'SHA256SUMS.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n' for p in paths),encoding='ascii')
    return paths


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path);args=parser.parse_args()
    for path in package(args.output):print(path.name,path.stat().st_size)
