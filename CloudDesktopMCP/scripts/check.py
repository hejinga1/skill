"""Offline bridge checks; never resolves or launches installed engineering software."""
from pathlib import Path
import subprocess
import sys
import os
root = Path(__file__).resolve().parent.parent
os.environ['PYTHONPATH'] = os.pathsep.join([str(root/'src'), str(root/'vendor/threebar-assistant/src')])
result = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', str(root/'tests'), '-v'], cwd=root)
raise SystemExit(result.returncode)
