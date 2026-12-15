"""Build a source migration ZIP from an explicit allowlist; never include private state."""
from pathlib import Path
import argparse
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parent.parent
parser = argparse.ArgumentParser()
parser.add_argument('--label', default='0.1.0', help='Unique release label; never overwrites an archive')
args = parser.parse_args()
if not args.label or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-' for c in args.label):
    parser.error('invalid release label')
INCLUDE = ['src','scripts','config','docs','tests','vendor','SKILL.md','README.md','LICENSE','pyproject.toml','.gitignore']
EXCLUDED = {'__pycache__','.venv','.git','node_modules','build','dist','*.egg-info'}
files = []
for name in INCLUDE:
    path = ROOT/name
    for file in ([path] if path.is_file() else path.rglob('*')):
        if not file.is_file():
            continue
        relative = file.relative_to(ROOT)
        if any(part in EXCLUDED or part.endswith('.egg-info') for part in relative.parts):
            continue
        if file.suffix in ('.pyc','.key') or file.name in ('.env','local.toml','local.yaml'):
            continue
        if file.is_symlink():
            raise SystemExit('Symlink cannot be packaged: '+str(relative))
        files.append(file)
files = sorted(set(files))
output = ROOT/'dist'
output.mkdir(exist_ok=True)
archive = output/('CloudDesktopMCP-'+args.label+'.zip')
if archive.exists():
    raise SystemExit('Archive exists; do not overwrite a previous release')
manifest = {file.relative_to(ROOT).as_posix():hashlib.sha256(file.read_bytes()).hexdigest() for file in files}
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as bundle:
    for file in files:
        bundle.write(file,'CloudDesktopMCP/'+file.relative_to(ROOT).as_posix())
    bundle.writestr('CloudDesktopMCP/MANIFEST.sha256.json',json.dumps(manifest,indent=2)+'\n')
checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
(archive.with_suffix('.zip.sha256')).write_text(checksum+'  '+archive.name+'\n')
print('Packaged',len(files),'files:',archive)
print('SHA256:',checksum)
