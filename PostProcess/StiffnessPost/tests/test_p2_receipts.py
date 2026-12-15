"""Dead-worker terminal receipts must not become spurious recovery requests."""
from pathlib import Path
from unittest.mock import patch
import pytest
from stiffness_post import checkpoint, worker
from stiffness_post.executor import ExecutionError
from stiffness_post.util import atomic_json
from test_p1_durability import analysis_job, numerical_items


@pytest.mark.parametrize('status,cleanup', [('completed',False),('failed',True)])
def test_reap_reconciles_terminal_receipt_before_recovery_guard(tmp_path,status,cleanup):
    api,job,output=analysis_job(tmp_path);output.mkdir()
    saved=checkpoint.save(job,numerical_items(),output)
    api.store.set_owner(job['id'],123,'old-birth')
    receipt={**saved,'job_id':job['id'],'status':status,'success':status=='completed','cleanup_required':cleanup}
    atomic_json(Path(job['request']['directory'])/'result.json',receipt)
    with patch.object(worker,'process_identity',return_value=None),patch.object(worker,'recover') as recover:
        if cleanup:
            with pytest.raises(ExecutionError):worker.reap(api.store,'new')
        else:
            worker.reap(api.store,'new')
        recover.assert_not_called()
    assert api.store.get(job['id'])['result']==receipt
