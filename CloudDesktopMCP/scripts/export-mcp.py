"""Generate manual TeamX stdio registration; no credential values are included."""
import argparse
import json
from pathlib import Path
import sys

parser = argparse.ArgumentParser()
parser.add_argument('--config', required=True, help='Private client TOML absolute path')
parser.add_argument('--python', default=sys.executable, help='Python with the MCP dependency installed')
parser.add_argument('--output', required=True, help='New JSON file; never overwritten')
args = parser.parse_args()
root = Path(__file__).resolve().parent.parent
config = Path(args.config).expanduser()
if not config.is_absolute():
    parser.error('private client config must be an absolute path')
python = Path(args.python).expanduser().resolve(strict=True)
entry = {'mcpServers': {'cloud-desktop-simulation': {
    'command': str(python),
    'args': [str(root / 'scripts' / 'bootstrap.py'), 'mcp'],
    'env': {'CLOUD_SIM_CLIENT_CONFIG': str(config)},
}}}
with Path(args.output).open('x', encoding='utf-8') as output:
    json.dump(entry, output, ensure_ascii=False, indent=2)
    output.write('\n')
print('MCP registration exported; add it to selected agents yourself. No TeamX changes made.')
