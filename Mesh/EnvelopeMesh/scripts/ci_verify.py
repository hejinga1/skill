"""GitLab delivery verification; all installs use temporary virtual environments."""
from __future__ import annotations
import argparse
import ast
import email
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import venv
import zipfile

PROJECTS = {
    'geom-clean': 'geom_clean', 'tet-mesh-opt': 'tet_mesh_opt',
    'envelopemesh-bridge': 'envelopemesh', 'threebar-assistant': 'threebar',
    'hpcbridge': 'hpcbridge', 'stiffness-post': 'stiffness_post',
}
PRIVATE_PARTS = {'.git', '.venv', '.runtime', 'state', 'outbox', '__pycache__'}
PRIVATE_NAMES = {'id_rsa', 'id_ed25519', 'credentials.db', 'local.toml'}


def private_path(path):
    parts = Path(path).parts
    return (any(part.lower() in PRIVATE_PARTS for part in parts)
            or Path(path).name.lower() in PRIVATE_NAMES
            or Path(path).name.lower().startswith(('.env', 'config.local.'))
            or Path(path).suffix.lower() in {'.odb', '.log', '.sqlite3', '.pyc'})


def clean_environment():
    prefixes = ('GEOM_CLEAN_', 'TET_MESH_OPT_', 'ENVELOPEMESH_', 'THREEBAR_', 'HPCBRIDGE_', 'STIFFNESS_POST_')
    env = {key:value for key,value in os.environ.items()
           if not key.startswith(prefixes) and key not in {'PYTHONPATH','PYTHONHOME','PYTHONUSERBASE',
               'HYPERMESH_BATCH_EXE','PIP_TARGET','PIP_PREFIX','PIP_USER'}}
    env['PIP_CONFIG_FILE'] = os.devnull
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PIP_DISABLE_PIP_VERSION_CHECK'] = '1'
    return env


def isolated_environment(directory):
    env = clean_environment()
    home = Path(directory)/'home'; scratch = Path(directory)/'tmp'
    home.mkdir(); scratch.mkdir()
    for key in ('HOME','USERPROFILE','APPDATA','LOCALAPPDATA'):
        env[key] = str(home)
    for key in ('TEMP','TMP','TMPDIR'):
        env[key] = str(scratch)
    env.pop('TCL_LIBRARY',None); env.pop('TK_LIBRARY',None)
    return env


def validate_source(root):
    root = Path(root).resolve()
    metadata = tomllib.loads((root/'pyproject.toml').read_text(encoding='utf-8'))
    project = metadata['project']; module = PROJECTS[project['name']]
    package = root/'src'/module
    versions = [ast.literal_eval(node.value) for node in ast.parse((package/'__init__.py').read_text(encoding='utf-8')).body
                if isinstance(node, ast.Assign) and any(isinstance(t,ast.Name) and t.id=='__version__' for t in node.targets)]
    if versions != [project['version']]:
        raise ValueError('Source version does not match project metadata')
    sources = []
    for path in package.rglob('*'):
        if not path.is_file() or '__pycache__' in path.parts:
            continue
        if not path.resolve().is_relative_to(root) or private_path(path.relative_to(root)):
            raise ValueError('Private or external file found in package source')
        sources.append(path)
    for files in metadata['tool']['setuptools'].get('data-files',{}).values():
        for name in files:
            path = root/name
            if not path.is_file() or not path.resolve().is_relative_to(root) or private_path(name):
                raise ValueError('Missing, private or external distribution document')
    return metadata, sources


def canonical(name):
    return re.sub(r'[-_.]+','-',name).lower()


def verify_wheel(root, wheel, metadata, sources):
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        if len(names)!=len(set(names)) or archive.testzip() is not None:
            raise ValueError('Wheel integrity/unique-part check failed')
        records = [name for name in names if name.endswith('.dist-info/METADATA')]
        if len(records)!=1:
            raise ValueError('Wheel metadata is missing or ambiguous')
        info = email.message_from_bytes(archive.read(records[0]))
        if canonical(info['Name'])!=canonical(metadata['project']['name']) or info['Version']!=metadata['project']['version']:
            raise ValueError('Wheel project/version mismatch')
        for source in sources:
            name = source.relative_to(Path(root)/'src').as_posix()
            if name not in names or archive.read(name)!=source.read_bytes():
                raise ValueError('Wheel source/resource differs: '+name)
        for group, files in metadata['tool']['setuptools'].get('data-files',{}).items():
            for source in files:
                suffix = '.data/data/'+group+'/'+Path(source).name
                matches = [name for name in names if name.endswith(suffix)]
                if len(matches)!=1 or archive.read(matches[0])!=(Path(root)/source).read_bytes():
                    raise ValueError('Wheel document missing/different: '+source)
        if any(private_path(name) for name in names):
            raise ValueError('Private data found in wheel')


def verify_sdist(path):
    with tarfile.open(path,'r:gz') as archive:
        for member in archive.getmembers():
            name = Path(member.name)
            if name.is_absolute() or '..' in name.parts or private_path(member.name):
                raise ValueError('Private or unsafe file found in sdist')


def run(command, cwd, env):
    subprocess.run([str(value) for value in command], cwd=cwd, env=env, check=True)


def environment_python(directory):
    venv.EnvBuilder(with_pip=True).create(directory)
    return Path(directory)/('Scripts/python.exe' if os.name=='nt' else 'bin/python')


def pip_install(python, requirements, cwd, env):
    run([python,'-I','-B','-m','pip','install','--no-input','--timeout','30','--retries','1',*requirements],cwd,env)


def verify_delivery(root):
    root = Path(root).resolve()
    metadata, sources = validate_source(root)
    project = metadata['project']
    output = root/'dist'/'ci'
    output.mkdir(parents=True, exist_ok=False)
    env = clean_environment()
    report = {'project':project['name'], 'version':project['version'],
              'native_execution':False, 'publication_performed':False, 'status':'failed'}
    try:
        with tempfile.TemporaryDirectory(prefix='cae-delivery-') as temporary:
            temporary = Path(temporary)
            env = isolated_environment(temporary)
            tester = environment_python(temporary/'test-env')
            pip_install(tester,['setuptools>=68,<81','wheel>=0.44,<1','build>=1.2,<2','pytest>=8,<10'],temporary,env)
            lock = root/'requirements.lock.txt'
            constraints = ['--constraint',str(lock)] if lock.is_file() else []
            extras = '[mcp]' if 'mcp' in project.get('optional-dependencies',{}) else ''
            pip_install(tester,[*constraints,'--no-build-isolation',str(root)+extras],temporary,env)
            run([tester,'-m','pytest','tests','-q','-p','no:cacheprovider',
                 '--junitxml='+str(output/'test-results.xml')],root,env)
            run([tester,'-m','build','--sdist','--wheel','--no-isolation',
                 '--outdir',output,root],temporary,env)
            wheels = list(output.glob('*.whl')); sdists = list(output.glob('*.tar.gz'))
            if len(wheels)!=1 or len(sdists)!=1:
                raise ValueError('Expected exactly one freshly built wheel and sdist')
            verify_wheel(root,wheels[0],metadata,sources)
            verify_sdist(sdists[0])
            installed = environment_python(temporary/'install-env')
            wheel_extras = '[mcp]' if extras else ''
            pip_install(installed,[*constraints,str(wheels[0])+wheel_extras],temporary,env)
            run([installed,'-I',root/'scripts'/'installed_probe.py',
                 '--distribution',project['name'],'--version',project['version']],temporary,env)
            report.update(status='passed',source_files=len(sources),
                          wheel=wheels[0].name,sdist=sdists[0].name,isolated_install=True)
    except BaseException as exc:
        report['error_type'] = type(exc).__name__
        raise
    finally:
        (output/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--validate-only',action='store_true',help='Check source metadata/resources without building or installing')
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    if args.validate_only:
        metadata, sources = validate_source(root)
        print(json.dumps({'project':metadata['project']['name'],'version':metadata['project']['version'],
                          'source_files':len(sources),'status':'source_manifest_validated'}))
    else:
        verify_delivery(root)


if __name__=='__main__':
    main()

