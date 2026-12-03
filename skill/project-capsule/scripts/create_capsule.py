"""Create a Capsule using this installed Skill or its source checkout."""
from pathlib import Path
import subprocess
import sys

skill = Path(__file__).resolve().parents[1]
runtime = next((p for p in (skill / 'runtime', skill.parents[1]) if (p / 'tools/new_project.py').is_file()), None)
if runtime is None:
    raise SystemExit('Install the complete Project Capsule Skill release ZIP, or use the source checkout.')
raise SystemExit(subprocess.call([sys.executable, '-B', str(runtime / 'tools/new_project.py'), *sys.argv[1:]]))
