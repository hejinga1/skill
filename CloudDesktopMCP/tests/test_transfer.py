import base64
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from cloud_sim.client import Client
from cloud_sim.config import endpoint
from cloud_sim.safety import BridgeError, decode, sha, safe_path
from cloud_sim.backend import run_once, artifact_manifest
from cloud_sim.http_server import make_server
import test_bridge
from test_bridge import new_id


class TransferTests(unittest.TestCase):
    def setUp(self):
        test_bridge.BridgeTests.setUp(self)
        self.server = make_server(self.service,(self.root/'agent.key').read_text().strip(),0)
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.stop_server)
        self.local = Path(self.temp.name)/'client'
        self.local.mkdir(); (self.local/'downloads').mkdir()
        self.config = {'endpoint':f'http://127.0.0.1:{self.server.server_address[1]}',
                       '_config_dir':str(self.local),'upload_root':str(self.local),
                       'download_root':str(self.local/'downloads'),'agent_key_file':str(self.root/'agent.key')}
        self.client = Client(self.config)

    def stop_server(self):
        self.server.shutdown();self.server.server_close();self.thread.join()

    def test_download_checks_manifest_and_refuses_overwrite(self):
        out = self.service.store.case_dir(self.cid)
        out.mkdir(); (out/'case.hm').write_bytes(b'fake model artifact')
        result = self.client.download(self.cid,'case.hm')
        self.assertEqual(sha(result['local_file']),result['sha256'])
        with self.assertRaisesRegex(BridgeError,'download-target-exists'):self.client.download(self.cid,'case.hm')
        with self.assertRaises(BridgeError):self.client.download(self.cid,'../agent.key')

    def test_operation_receipt_is_downloadable(self):
        op=self.service.request(self.cid,{'action':'inspect','request_id':new_id()})
        self.service.store.decide(op['id'],op['digest'],True)
        run_once(self.service.store,self.service.backend)
        name='reports/'+op['id']+'/receipt.json'
        receipt=self.client.download(self.cid,name)
        self.assertTrue(Path(receipt['local_file']).is_file())
        self.assertEqual(sha(receipt['local_file']),receipt['sha256'])

    def test_http_chunk_path_cannot_escape(self):
        with self.assertRaisesRegex(BridgeError,'remote-http-403'):
            self.client.call('POST','/v1/artifact-chunk',{'case_id':self.cid,'name':'../../agent.key','offset':0})

    def test_http_browser_origin_is_refused(self):
        request=urllib.request.Request(self.client.url+'/v1/health',headers={'Origin':'https://example.com','Authorization':'Bearer '+self.client.key})
        with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(request)
        self.assertEqual(error.exception.code,403)

    def test_prepare_retry_returns_existing_plan(self):
        body={'case_id':self.cid,'model_id':self.mid,'metal_component':'Metal','plastic_component':'Plastic','requirement':'test'}
        self.assertEqual(self.service.prepare(body),self.service.case(self.cid))
        with self.assertRaises(BridgeError):self.service.prepare({**body,'requirement':'changed'})

    def test_rejection_does_not_queue(self):
        op=self.service.request(self.cid,{'action':'inspect','request_id':new_id()})
        self.service.store.decide(op['id'],op['digest'],False)
        self.assertEqual(run_once(self.service.store,self.service.backend)['state'],'idle')

    def test_failure_blocks_automatic_repeat(self):
        class FailedBackend:
            def inspect(self,_):raise ValueError('do not expose this private path')
        op=self.service.request(self.cid,{'action':'inspect','request_id':new_id()})
        self.service.store.decide(op['id'],op['digest'],True)
        result=run_once(self.service.store,FailedBackend())
        self.assertEqual(result['state'],'failed')
        self.assertNotIn('private path',str(result))
        with self.assertRaisesRegex(BridgeError,'case-blocked'):
            self.service.request(self.cid,{'action':'inspect','request_id':new_id()})

    def test_invalid_json_duplicate_and_nonfinite_refused(self):
        for raw in ('{"a":1,"a":2}','{"a":NaN}'):
            with self.assertRaises(BridgeError):decode(raw)

    def test_redirect_never_forwards_credentials(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        class RedirectHandler(BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def do_GET(self):
                self.send_response(302)
                self.send_header('Location', 'http://127.0.0.1:1/never')
                self.send_header('Content-Length','0');self.end_headers()
        server=ThreadingHTTPServer(('127.0.0.1',0),RedirectHandler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            client=Client({**self.config,'endpoint':f'http://127.0.0.1:{server.server_address[1]}'})
            with self.assertRaisesRegex(BridgeError,'remote-http-302'):client.call('GET','/v1/health')
        finally:server.shutdown();server.server_close();thread.join()

    def test_nonlocal_plain_http_is_refused(self):
        for url in ('http://remote.example','https://user:pass@remote.example','https://remote.example/?key=x'):
            with self.assertRaises(BridgeError):endpoint({'endpoint':url})

    def test_local_upload_root_is_enforced(self):
        outside=Path(self.temp.name)/'outside.hm';outside.write_bytes(b'fixture')
        with self.assertRaises(BridgeError):self.client.upload(str(outside),new_id())
        inside=self.local/'model.hm';inside.write_bytes(b'uploaded fixture')
        self.assertTrue(self.client.upload(str(inside),new_id())['ready'])


if __name__ == '__main__':unittest.main()
