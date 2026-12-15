"""Process safety with explicit stubs; never starts a native program."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest

from stiffness_post.executor import ProcessRunner, ExecutionError, NativeExecutor
from stiffness_post.config import Config


def test_cancelled_process_is_not_launched(tmp_path):
    with patch('stiffness_post.executor.subprocess.Popen') as spawn:
        with pytest.raises(ExecutionError) as failed:
            ProcessRunner(tmp_path,lambda:True).run(['not-a-program'],1)
    assert failed.value.code=='CANCELLED';spawn.assert_not_called()


def test_metadata_write_failure_still_cleans_owned_process(tmp_path):
    class Process:
        pid=123
        def poll(self):return None
        def wait(self,timeout):pass
    process=Process()
    with patch('stiffness_post.executor.subprocess.Popen',return_value=process), patch('stiffness_post.executor.process_identity',return_value='birth'), \
         patch('stiffness_post.executor.atomic_json',side_effect=OSError('receipt write failed')), patch('stiffness_post.executor.terminate_owned') as cleanup:
        with pytest.raises(OSError):
            ProcessRunner(tmp_path).run(['fake'],1)
    cleanup.assert_called_once_with(123,'birth')


def test_wrong_native_receipt_never_accepted(tmp_path):
    config=Config.load(tmp_path/'missing.toml')
    folder=tmp_path/'native'
    class Runner:
        def __init__(self,*args):pass
        def run(self,*args,**kwargs):
            import json
            (folder/'result.json').write_text(json.dumps({'success':True,'job_id':'another-job','input_sha256':'wrong','algorithm_sha256':'wrong'}))
            return SimpleNamespace(returncode=0)
    with patch.object(Config,'native_ready'),patch('stiffness_post.executor.ProcessRunner',Runner):
        with pytest.raises(ExecutionError,match='tagged'):
            NativeExecutor(config,tmp_path).execute('inspect',tmp_path/'input.odb','approved',{},None,folder,'this-job')
