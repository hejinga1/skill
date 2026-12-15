"""Private, explicit configuration; never starts software or creates state."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import tomllib
from urllib.parse import unquote, urlsplit


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    declared_version: str = '2020'
    hmbatch_path: Path | None = None
    help_index: Path | None = None
    test_hm: Path | None = None
    execution_mode: str = 'disabled'
    help_reference_dir: Path | None = None
    index_path: Path | None = None
    state_dir: Path | None = None
    workspace_dir: Path | None = None
    cpu_percent: int = 0


def _local_path(value, base, field):
    if not isinstance(value, str) or any(char in value for char in '\x00\r\n'):
        raise ConfigError(field + ': expected a local path string')
    if not value.strip(): return None
    if value.startswith(('\\\\', '//')): raise ConfigError(field + ': network paths not enabled')
    if '://' in value:
        uri = urlsplit(value)
        if uri.scheme.lower() != 'file' or uri.netloc not in ('', 'localhost') or uri.query or uri.fragment:
            raise ConfigError(field + ': only local file URIs supported')
        value = unquote(uri.path)
        if re.match(r'^/[A-Za-z]:/', value): value = value[1:]
        if any(char in value for char in '\x00\r\n') or value.startswith(('\\\\', '//')):
            raise ConfigError(field + ': invalid local URI')
    path = Path(value).expanduser()
    return (path if path.is_absolute() else base / path).resolve()


def load_config(path=None):
    path = path if path is not None else os.environ.get('HYPERMESH_EXPERT_CONFIG')
    if not path: return Config()
    source = Path(path).expanduser().resolve()
    try:
        data = tomllib.loads(source.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as exc:
        raise ConfigError('configuration cannot be read as TOML') from exc
    allowed = {'software': {'version', 'hmbatch_path', 'help_index', 'help_reference_dir'},
               'execution': {'mode', 'cpu_percent'}, 'index': {'path'},
               'paths': {'state_dir', 'workspace_dir'}, 'samples': {'test_hm'}}
    if set(data) - set(allowed): raise ConfigError('unknown configuration section')
    for section, fields in allowed.items():
        values = data.get(section, {})
        if not isinstance(values, dict) or set(values) - fields:
            raise ConfigError(section + ': unknown fields or invalid section')
    software = data.get('software', {})
    version = software.get('version', '2020')
    execution = data.get('execution', {})
    mode = execution.get('mode', 'disabled')
    cpu_percent = execution.get('cpu_percent', 0)
    if version != '2020': raise ConfigError('software.version: only the 2020 contract is declared')
    if mode not in {'disabled', 'dry-run', 'native'}:
        raise ConfigError('execution.mode: use disabled, dry-run or native')
    if isinstance(cpu_percent, bool) or not isinstance(cpu_percent, int) or not 0 <= cpu_percent <= 100:
        raise ConfigError('execution.cpu_percent: expected an integer from 0 to 100')
    return Config(declared_version=version,
                  hmbatch_path=_local_path(software.get('hmbatch_path', ''), source.parent,
                                           'software.hmbatch_path'),
                  help_index=_local_path(software.get('help_index', ''), source.parent,
                                         'software.help_index'),
                  test_hm=_local_path(data.get('samples', {}).get('test_hm', ''), source.parent,
                                      'samples.test_hm'),
                  execution_mode=mode,
                  help_reference_dir=_local_path(software.get('help_reference_dir', ''),
                                                 source.parent, 'software.help_reference_dir'),
                  index_path=_local_path(data.get('index', {}).get('path', ''), source.parent,
                                         'index.path'),
                  state_dir=_local_path(data.get('paths', {}).get('state_dir', ''), source.parent,
                                        'paths.state_dir'),
                  workspace_dir=_local_path(data.get('paths', {}).get('workspace_dir', ''),
                                            source.parent, 'paths.workspace_dir'),
                  cpu_percent=cpu_percent)
