import asyncio
import unittest
from cloud_sim.mcp_server import make_mcp


class MCPTests(unittest.TestCase):
    def test_tools_discoverable_and_no_approval_or_terminal(self):
        tools = asyncio.run(make_mcp().list_tools())
        names = {tool.name for tool in tools}
        self.assertEqual(names, {'cloud_health','cloud_upload_model','cloud_prepare_case','cloud_get_case',
                               'cloud_request_operation','cloud_operation_status','cloud_list_artifacts','cloud_download_artifact'})
        self.assertFalse(any('approve' in name or 'terminal' in name for name in names))
        for tool in tools:self.assertEqual(tool.inputSchema.get('type'),'object')

    def test_tool_call_uses_transport(self):
        class FakeClient:
            def call(self,method,path,body=None):
                return {'status':'ok','method':method,'path':path}
        result=asyncio.run(make_mcp(FakeClient()).call_tool('cloud_health',{}))
        self.assertIn('ok',str(result))


if __name__=='__main__':unittest.main()
