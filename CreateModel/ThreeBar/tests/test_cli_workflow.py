import json
from pathlib import Path
import subprocess
import sys


def test_cli_prepare_and_refuse_execution_without_confirmation(tmp_path):
    model = tmp_path / "source.hm"
    model.write_bytes(b"test model")
    env = __import__("os").environ.copy()
    prepared = subprocess.run([sys.executable, "-m", "threebar.cli", "prepare-case", "--input", str(model),
                               "--metal-component", "Metal", "--plastic-component", "Plastic",
                               "--output-dir", str(tmp_path / "new")], capture_output=True, text=True, env=env, timeout=15)
    assert prepared.returncode == 0, prepared.stderr
    draft = json.loads(prepared.stdout)
    assert draft["status"] == "requires_inspection"
    record = tmp_path / "plan.json"
    record.write_text(prepared.stdout, encoding="utf-8")
    rejected = subprocess.run([sys.executable, "-m", "threebar.cli", "execute-case", "--plan", str(record)],
                              capture_output=True, text=True, env=env, timeout=15)
    assert rejected.returncode != 0
    assert "confirmation" in rejected.stderr
    assert not (tmp_path / "new").exists()


def test_cli_prepare_accepts_staged_hm_mode(tmp_path):
    model = tmp_path / "model-01.hm"
    model.write_bytes(b"test model")
    env = __import__("os").environ.copy()
    prepared = subprocess.run([sys.executable, "-m", "threebar.cli", "prepare-case", "--input", str(model),
                               "--metal-component", "Metal", "--plastic-component", "Plastic", "--staged-hm"],
                              capture_output=True, text=True, env=env, timeout=15)
    assert prepared.returncode == 0, prepared.stderr
    draft = json.loads(prepared.stdout)
    assert draft["staged_hm"] is True
    assert draft["output_dir"] == str(tmp_path)
