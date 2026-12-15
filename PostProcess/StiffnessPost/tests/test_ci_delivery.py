"""CI helper guards tested without network, package builds or native programs."""
import importlib.util
from pathlib import Path
from unittest.mock import patch
import zipfile
import pytest

SCRIPT = Path(__file__).parents[1]/'scripts'/'ci_verify.py'
spec = importlib.util.spec_from_file_location('delivery_ci', SCRIPT)
ci = importlib.util.module_from_spec(spec); spec.loader.exec_module(ci)


def fixture(tmp_path):
    root=tmp_path/'project';package=root/'src'/'stiffness_post';package.mkdir(parents=True)
    (package/'__init__.py').write_text('__version__ = "0.1.2"\n',encoding='utf-8')
    (package/'asset.tcl').write_text('fixture',encoding='utf-8')
    (root/'README.md').write_text('fixture docs',encoding='utf-8')
    (root/'pyproject.toml').write_text('[project]\nname="stiffness-post"\nversion="0.1.2"\n[tool.setuptools.data-files]\n"share/stiffness-post"=["README.md"]\n',encoding='utf-8')
    metadata,sources=ci.validate_source(root)
    wheel=tmp_path/'fixture.whl'
    with zipfile.ZipFile(wheel,'w') as archive:
        for source in sources:archive.writestr(source.relative_to(root/'src').as_posix(),source.read_bytes())
        archive.writestr('stiffness_post-0.1.2.dist-info/METADATA','Name: stiffness-post\nVersion: 0.1.2\n')
        archive.writestr('stiffness_post-0.1.2.data/data/share/stiffness-post/README.md','fixture docs')
    return root,wheel,metadata,sources


def test_source_and_wheel_fixture_validate(tmp_path):
    root,wheel,metadata,sources=fixture(tmp_path)
    ci.verify_wheel(root,wheel,metadata,sources)


@pytest.mark.parametrize('kind',['source','document','metadata','missing','private'])
def test_wheel_mismatch_or_private_data_is_rejected(tmp_path,kind):
    root,wheel,metadata,sources=fixture(tmp_path)
    with zipfile.ZipFile(wheel) as z:parts={name:z.read(name) for name in z.namelist()}
    if kind=='source':parts['stiffness_post/asset.tcl']=b'changed'
    elif kind=='document':parts['stiffness_post-0.1.2.data/data/share/stiffness-post/README.md']=b'changed'
    elif kind=='metadata':parts['stiffness_post-0.1.2.dist-info/METADATA']=b'Name: stiffness-post\nVersion: 0.1.0\n'
    elif kind=='missing':parts.pop('stiffness_post/asset.tcl')
    else:parts['stiffness_post/.env']=b'fixture placeholder'
    with zipfile.ZipFile(wheel,'w') as z:
        for name,data in parts.items():z.writestr(name,data)
    with pytest.raises(ValueError):ci.verify_wheel(root,wheel,metadata,sources)


def test_environment_does_not_redirect_install_to_global_target():
    with patch.dict(ci.os.environ,{'PYTHONHOME':'fixture','PIP_TARGET':'fixture','PIP_PREFIX':'fixture','PIP_USER':'1','HPCBRIDGE_CONFIG':'fixture'}):
        env=ci.clean_environment()
    assert not any(key in env for key in ('PYTHONHOME','PIP_TARGET','PIP_PREFIX','PIP_USER','HPCBRIDGE_CONFIG'))
    assert env['PIP_CONFIG_FILE']==ci.os.devnull


def test_source_version_mismatch_is_rejected(tmp_path):
    root,_,_,_=fixture(tmp_path)
    (root/'src/stiffness_post/__init__.py').write_text('__version__="0.1.0"',encoding='utf-8')
    with pytest.raises(ValueError):ci.validate_source(root)


def test_pip_uses_isolated_temporary_environment_command(tmp_path):
    with patch.object(ci,'run') as run:
        ci.pip_install(tmp_path/'python.exe',['fixture-package'],tmp_path,{})
    command=run.call_args.args[0]
    assert command[:5]==[tmp_path/'python.exe','-I','-B','-m','pip']
    assert 'git' not in command


def test_home_and_temp_are_isolated_without_changing_process_environment(tmp_path):
    before=ci.os.environ.get('USERPROFILE')
    with patch.dict(ci.os.environ,{'TCL_LIBRARY':'fixture','TK_LIBRARY':'fixture'}):
        env=ci.isolated_environment(tmp_path)
    assert ci.os.environ.get('USERPROFILE')==before
    assert env['USERPROFILE']==env['HOME']==str(tmp_path/'home')
    assert env['TEMP']==env['TMP']==str(tmp_path/'tmp')
    assert 'TCL_LIBRARY' not in env and 'TK_LIBRARY' not in env
    assert (tmp_path/'home').is_dir() and (tmp_path/'tmp').is_dir()


def test_installed_probe_rejects_failed_readonly_response(tmp_path):
    import asyncio
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    probe_spec=importlib.util.spec_from_file_location('delivery_probe',SCRIPT.with_name('installed_probe.py'))
    probe=importlib.util.module_from_spec(probe_spec);probe_spec.loader.exec_module(probe)
    @asynccontextmanager
    async def transport(*args,**kwargs):
        yield None,None
    class Session:
        def __init__(self,*args,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def initialize(self):pass
        async def list_tools(self):
            return SimpleNamespace(tools=[SimpleNamespace(name='readonly',inputSchema={'type':'object'})])
        async def call_tool(self,*args):
            return SimpleNamespace(isError=False,structuredContent={'success':False},content=[])
    with patch('mcp.ClientSession',Session),patch('mcp.client.stdio.stdio_client',transport):
        with pytest.raises(ValueError,match='invalid or failed'):
            asyncio.run(probe.session_probe('stiffness_post',tmp_path,tmp_path/'empty.toml',{'readonly':None},'readonly'))


