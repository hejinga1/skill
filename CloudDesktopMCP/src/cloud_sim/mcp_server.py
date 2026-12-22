"""TeamX stdio MCP: requests native actions but cannot approve them."""
from .client import Client
from .config import env_config
from .safety import uid


def make_mcp(client=None):
    from mcp.server.fastmcp import FastMCP
    server = FastMCP("cloud-desktop-simulation")
    def connection():
        return client or Client(env_config("client"))

    @server.tool()
    def cloud_health() -> dict:
        """Check connectivity only; never starts HyperMesh."""
        return connection().call("GET", "/v1/health")

    @server.tool()
    def cloud_upload_model(local_file: str, model_id: str) -> dict:
        """Upload a caller-approved HM/STEP in the configured upload root. Use a UUID and retain it for retries."""
        uid(model_id)
        return connection().upload(local_file, model_id)

    @server.tool()
    def cloud_prepare_case(case_id: str, model_id: str, metal_component: str,
                           plastic_component: str, requirement: str,
                           parameters: dict | None = None, participate: list[str] | None = None,
                           exclude: list[str] | None = None, rename_plastic_to: str | None = None,
                           cohesive_pairs: list[list[str]] | None = None) -> dict:
        """Prepare a server-owned plan without running software. Parameter names follow threebar-assistant."""
        uid(case_id)
        body = {"case_id": case_id, "model_id": model_id, "metal_component": metal_component,
                "plastic_component": plastic_component, "requirement": requirement}
        body.update({k:v for k,v in {"parameters":parameters,"participate":participate,"exclude":exclude,
                                    "rename_plastic_to":rename_plastic_to,"cohesive_pairs":cohesive_pairs}.items() if v is not None})
        return connection().call("POST", "/v1/cases", body)

    @server.tool()
    def cloud_get_case(case_id: str) -> dict:
        """Read the current case plan and inspection inventory."""
        return connection().call("GET", f"/v1/cases/{uid(case_id)}")

    @server.tool()
    def cloud_request_operation(case_id: str, action: str, request_id: str,
                                metal_components: list[str] | None = None,
                                plastic_components: list[str] | None = None) -> dict:
        """Request inspect/classify/execute. Always waits for separate operator approval; this is NOT consent."""
        body = {"action":action,"request_id":uid(request_id)}
        for key, value in (("metal_components",metal_components),("plastic_components",plastic_components)):
            if value is not None:
                body[key] = value
        return connection().call("POST", f"/v1/cases/{uid(case_id)}/operations", body)

    @server.tool()
    def cloud_operation_status(operation_id: str) -> dict:
        """Read approval/queue/run status. Do not call a pending operation complete."""
        return connection().call("GET", f"/v1/operations/{uid(operation_id)}")

    @server.tool()
    def cloud_list_artifacts(case_id: str) -> dict:
        """List actual files with sizes and SHA-256. Exported INP is not solver completion."""
        return connection().call("GET", f"/v1/cases/{uid(case_id)}/artifacts")

    @server.tool()
    def cloud_download_artifact(case_id: str, artifact_name: str) -> dict:
        """Download a manifest-listed file into the configured local download root; no overwrite."""
        return connection().download(uid(case_id), artifact_name)
    return server


def main():
    make_mcp().run(transport="stdio")


if __name__ == "__main__":
    main()
