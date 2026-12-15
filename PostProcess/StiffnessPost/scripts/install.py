"""Install code into a fresh environment; does not configure or launch Abaqus/Office."""
import argparse
import subprocess
import sys
import venv
from pathlib import Path

if __name__=='__main__':
    root=Path(__file__).resolve().parents[1]
    parser=argparse.ArgumentParser();parser.add_argument('--venv',default=str(root/'.venv'));parser.add_argument('--wheelhouse');args=parser.parse_args()
    environment=Path(args.venv).resolve()
    if environment.exists():raise SystemExit('Choose a new environment; never copy/overwrite an existing application venv')
    venv.EnvBuilder(with_pip=True).create(environment)
    python=environment/('Scripts/python.exe' if sys.platform=='win32' else 'bin/python')
    options=['--no-index','--find-links',str(Path(args.wheelhouse).resolve())] if args.wheelhouse else []
    subprocess.run([str(python),'-m','pip','install',*options,str(root)+'[mcp]'],check=True)
    subprocess.run([str(python),'-m','pip','check'],check=True)
    print('Installed code. Configure actual executables and obtain native validation before use.')
