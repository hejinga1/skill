"""Notification adapters consume standard results; credentials/recipients come from trusted host callbacks."""
from __future__ import annotations

import json
import uuid


class ChannelAdapter:
    def authenticate(self, request):
        raise NotImplementedError("Implement the actual channel authentication protocol; never trust a model-supplied user ID")
    def transport(self, profile):
        raise NotImplementedError("Resolve credentials server-side")
    def approve(self, context, fingerprint, reference, action):
        raise NotImplementedError("Verify a receipt originating from a human confirmation")
    def authorize_job(self, context, profile, identifier, action):
        return False


class FeishuSink:
    def __init__(self, credential_provider, recipient_resolver, http=None):
        self.credentials = credential_provider
        self.recipient = recipient_resolver
        self.http = http

    def __call__(self, principal, event_id, payload):
        if self.http is None:
            import requests
            self.http = requests
        app_id, app_secret = self.credentials()
        recipient = self.recipient(principal)
        if not app_id or not app_secret or not recipient:
            raise ValueError("Trusted Feishu credential/recipient mapping is missing")
        auth = self.http.post("https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": app_id, "app_secret": app_secret}, timeout=30)
        auth.raise_for_status()
        token = auth.json()
        if token.get("code") != 0:
            raise ValueError("Feishu authentication failed")
        lines = ["计算任务状态更新"]
        for job in payload.get("data", {}).get("jobs", []):
            status = job.get("result", {})
            lines.append(f"作业 {job['job_id']}：调度 {status.get('scheduler_status', 'unknown')}，求解 {status.get('solver_status', 'unknown')}")
        response = self.http.post("https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=open_id",
            headers={"Authorization": "Bearer " + token["tenant_access_token"]},
            json={"receive_id": recipient, "msg_type": "text", "content": json.dumps({"text": "\n".join(lines)}, ensure_ascii=False),
                  "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, "hpcbridge:" + event_id))}, timeout=30)
        response.raise_for_status()
        if response.json().get("code") != 0:
            raise ValueError("Feishu delivery was not confirmed")
        return True
