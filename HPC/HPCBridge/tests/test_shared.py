"""Shared channels fail closed unless a trusted host supplies identity, transport and human approval."""
from hpcbridge.config import Context
from test_api import service, prepare


def test_shared_mode_never_falls_back_to_local_ssh_identity(service):
    api, backend, _, _ = service
    api.config.mode = "shared"
    refused = api.call("hpc_prepare_job", {"script_text": "#!/bin/bash\necho calculate\n"})
    assert refused["error"]["code"] == "IDENTITY_PROVIDER_REQUIRED"
    assert not backend.commands


def test_shared_submission_requires_verified_human_reference(service):
    api, backend, _, _ = service
    api.config.mode = "shared"
    api.context = Context("principal-1", "session-1", "trusted-channel")
    api.config.data["profiles"]["default"]["owner"] = api.context.principal_id
    draft = prepare(api)
    args = {"draft_id": draft["draft_id"], "confirmation_token": draft["confirmation_token"], "confirmed": True}
    assert api.call("hpc_submit_job", args)["error"]["code"] == "APPROVAL_PROVIDER_REQUIRED"
    assert backend.submissions == 0
    api.approval_verifier = lambda context, fingerprint, reference, action: reference == "verified-human"
    accepted = api.call("hpc_submit_job", {**args, "confirmation_ref": "verified-human"})
    assert accepted["status"] == "submitted"
    assert api.call("hpc_job_status", {"job_id": "99999"})["error"]["code"] == "FORBIDDEN"
    assert api.call("hpc_job_status", {"job_id": accepted["data"]["jobs"][0]["job_id"]})["success"]
