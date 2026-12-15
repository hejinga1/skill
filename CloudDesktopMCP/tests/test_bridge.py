import base64
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
import uuid
from cloud_sim.backend import run_once
from cloud_sim.cli import init_state
from cloud_sim.safety import BridgeError, CHUNK_SIZE, digest, sha, safe_path
from cloud_sim.service import Service
from cloud_sim.http_server import make_server


def new_id():
    return str(uuid.uuid4())


class FakeBackend:
    def prepare(self, source, **kwargs):
        return {"input_path":source, "output_dir":kwargs["output_dir"], "status":"requires_inspection",
                "parameters": kwargs.get("parameters", {}), "source_sha256":sha(source)}

    def inspect(self, plan):
        return {**plan, "status":"ready_to_confirm", "inspection":{"components":[{"name":"Metal"},{"name":"Plastic"}]}}

    def execute(self, plan, confirmed=False):
        assert confirmed
        target = Path(plan["output_dir"])
        target.mkdir()
        for name in ("case.hm", "case_FRONT_1.inp", "case_BACK_1.inp"):
            (target/name).write_text("synthetic fixture, not a model")
        hm = target/'case.hm'
        inps = [target/'case_FRONT_1.inp', target/'case_BACK_1.inp']
        return {"status":"passed", "check_passed":True, "solver_ready":False,
                "hm_path":str(hm), "hm_sha256":sha(hm), "inp_files":[str(p) for p in inps],
                "inp_sha256":{str(p):sha(p) for p in inps}}


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)/"state"
        init_state(self.root)
        self.service = Service(self.root, FakeBackend())
        self.mid, self.cid = new_id(), new_id()
        self.raw = b"synthetic HM fixture"
        import hashlib
        self.checksum = hashlib.sha256(self.raw).hexdigest()
        self.service.upload({"model_id":self.mid,"name":"model.hm","size":len(self.raw),"sha256":self.checksum})
        self.service.chunk(self.mid,{"offset":0,"data":base64.b64encode(self.raw).decode()})
        self.service.finish_upload(self.mid)
        self.service.prepare({"case_id":self.cid,"model_id":self.mid,"metal_component":"Metal",
                              "plastic_component":"Plastic","requirement":"test"})

    def test_no_execution_before_operator_approval(self):
        op = self.service.request(self.cid,{"action":"inspect","request_id":new_id()})
        self.assertEqual(op["state"],"awaiting_approval")
        self.assertEqual(run_once(self.service.store, self.service.backend)["state"],"idle")
        self.service.store.decide(op["id"],op["digest"],True)
        self.assertEqual(run_once(self.service.store,self.service.backend)["state"],"succeeded")
        self.assertEqual(self.service.case(self.cid)["plan"]["status"],"ready_to_confirm")

    def test_full_flow_produces_verified_manifest(self):
        from cloud_sim.backend import artifact_manifest
        for action in ('inspect','execute'):
            op=self.service.request(self.cid,{'action':action,'request_id':new_id()})
            self.assertEqual(run_once(self.service.store,self.service.backend)['state'],'idle')
            self.service.store.decide(op['id'],op['digest'],True)
            result=run_once(self.service.store,self.service.backend)
            self.assertEqual(result['state'],'succeeded')
        artifacts=artifact_manifest(self.service.store,self.cid)
        self.assertEqual(len(artifacts['artifacts']),5)
        self.assertEqual(sum(x['name'].endswith('receipt.json') for x in artifacts['artifacts']),2)
        self.assertFalse(artifacts['solver_ready'])
        with self.assertRaisesRegex(BridgeError,'case-blocked'):
            self.service.request(self.cid,{'action':'execute','request_id':new_id()})

    def test_execute_requires_inspection(self):
        with self.assertRaisesRegex(BridgeError,"wrong-case-stage"):
            self.service.request(self.cid,{"action":"execute","request_id":new_id()})

    def test_approval_digest_cannot_be_changed(self):
        op = self.service.request(self.cid,{"action":"inspect","request_id":new_id()})
        with self.assertRaisesRegex(BridgeError,"approval-digest-mismatch"):
            self.service.store.decide(op["id"],"0"*64,True)
        self.assertEqual(self.service.store.operation(op["id"])["state"],"awaiting_approval")

    def test_request_replay_does_not_repeat(self):
        rid = new_id()
        op = self.service.request(self.cid,{"action":"inspect","request_id":rid})
        self.assertEqual(op,self.service.request(self.cid,{"action":"inspect","request_id":rid}))
        self.service.store.decide(op["id"],op["digest"],True)
        run_once(self.service.store,self.service.backend)
        repeated = self.service.request(self.cid,{"action":"inspect","request_id":rid})
        self.assertEqual(repeated["id"],op["id"])
        self.assertEqual(repeated["state"],"succeeded")
        with self.assertRaisesRegex(BridgeError,"request-conflict"):
            self.service.request(self.cid,{"action":"execute","request_id":rid})

    def test_interrupted_operation_never_reclaimed(self):
        op = self.service.request(self.cid,{"action":"inspect","request_id":new_id()})
        self.service.store.decide(op["id"],op["digest"],True)
        self.service.store.claim()
        with self.assertRaisesRegex(BridgeError,"previous-operation-unresolved"):
            self.service.store.claim()

    def test_cleanup_unconfirmed_blocks_all_future_native_runs(self):
        class CleanupFailure(Exception):
            cleanup_required=True
        class UnsafeBackend:
            def inspect(self,_):raise CleanupFailure()
        op=self.service.request(self.cid,{'action':'inspect','request_id':new_id()})
        self.service.store.decide(op['id'],op['digest'],True)
        result=run_once(self.service.store,UnsafeBackend())
        self.assertEqual(result['error'],'native-cleanup-unconfirmed')
        with self.assertRaisesRegex(BridgeError,'native-cleanup-unconfirmed-operator-required'):
            self.service.store.claim()

    def test_paths_reject_traversal_and_symlinks(self):
        with self.assertRaises(BridgeError):safe_path(self.root,self.root/".."/"outside")
        with self.assertRaises(BridgeError):safe_path(self.root,Path(self.temp.name)/"outside")

    def test_chunk_retry_is_identical(self):
        out = self.service.chunk(self.mid,{"offset":0,"data":base64.b64encode(self.raw).decode()})
        self.assertEqual(out["offset"],len(self.raw))
        with self.assertRaises(BridgeError):
            self.service.chunk(self.mid,{"offset":0,"data":base64.b64encode(b"wrong").decode()})

    def test_unknown_operations_and_fields_rejected(self):
        with self.assertRaises(BridgeError):self.service.request(self.cid,{"action":"shell","request_id":new_id()})
        with self.assertRaises(BridgeError):self.service.request(self.cid,{"action":"inspect","request_id":new_id(),"command":"evil"})

    def test_http_auth_and_no_approval_route(self):
        key = (self.root/"agent.key").read_text().strip()
        server = make_server(self.service,key,0)
        thread = threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            url=f"http://127.0.0.1:{server.server_address[1]}"
            with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(url+"/v1/health")
            self.assertEqual(error.exception.code,401)
            req=urllib.request.Request(url+"/v1/health",headers={"Authorization":"Bearer "+key})
            with urllib.request.urlopen(req) as response:self.assertEqual(json.load(response)["protocol"],1)
            req=urllib.request.Request(url+"/v1/approve",data=b"{}",headers={"Authorization":"Bearer "+key})
            with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req)
            self.assertEqual(error.exception.code,404)
        finally:server.shutdown();server.server_close();thread.join()


if __name__ == "__main__":unittest.main()
