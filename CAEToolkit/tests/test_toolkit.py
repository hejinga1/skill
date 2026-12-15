from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from cae_toolkit.core import ToolkitError, capabilities, load_registry, run_project
from cae_toolkit.skills import build_skill, create_skill, discover_skills, validate_skill
from cae_toolkit.plugins import PluginError, discover_plugins


class RegistryTests(unittest.TestCase):
    def test_bundled_projects(self):
        registry = load_registry({})
        self.assertIn("threebar", registry["projects"])
        self.assertEqual(registry["projects"]["threebar"]["command"], ["threebar-assistant"])

    def test_external_project_and_duplicate(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "registry.json"
            path.write_text(json.dumps({"schema_version": 1, "projects": [
                {"id": "custom", "command": "custom-cli", "package": "custom"}]}), encoding="utf-8")
            with patch.dict(os.environ, {"CAE_TOOLKIT_REGISTRY": str(path)}):
                self.assertIn("custom", load_registry()["projects"])
                path.write_text(json.dumps({"schema_version": 1, "projects": [
                    {"id": "threebar", "command": "other"}]}), encoding="utf-8")
                with self.assertRaises(ToolkitError):
                    load_registry()

    def test_forwarding_and_exit_code(self):
        registry = {"projects": {"echo": {"command": [sys.executable, "-c",
                    "import sys; print(sys.argv[1]); sys.exit(7)"], "command_env": ""}}}
        result = run_project("echo", ["hello"], registry)
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout.strip(), "hello")
        with self.assertRaises(ToolkitError):
            run_project("missing", [], registry)


class SkillTests(unittest.TestCase):
    def test_create_build_and_module(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "skills"
            directory = create_skill(root, "my-skill", "workflow", "test")
            entry = (directory / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("## 操作流程", entry)
            self.assertNotIn("{{", entry)
            (directory / "modules").mkdir(exist_ok=True)
            (directory / "modules" / "flow.md").write_text("Extra workflow", encoding="utf-8")
            (directory / "scripts").mkdir(exist_ok=True)
            (directory / "scripts" / "check.py").write_text("print('ok')", encoding="utf-8")
            self.assertEqual(discover_skills(root)[0]["id"], "my-skill")
            self.assertTrue(validate_skill(directory)["valid"])
            archive_path = build_skill(directory, Path(temporary) / "dist")
            with zipfile.ZipFile(archive_path) as archive:
                text = archive.read("my-skill/SKILL.md").decode("utf-8")
                self.assertIn("Extra workflow", text)
                self.assertIn("my-skill/scripts/check.py", archive.namelist())

    def test_builtin_skills_have_required_sections(self):
        root = Path(__file__).resolve().parents[1] / "skills"
        required = {"## 适用场景", "## 前置检查", "## 调用方式", "## 操作流程",
                    "## 输出与验收", "## 失败、取消与恢复", "## 实机验收状态"}
        skills = discover_skills(root)
        self.assertEqual(len(skills), 8)
        for skill in skills:
            text = (skill["path"] / "SKILL.md").read_text(encoding="utf-8")
            missing = required - set(line for line in text.splitlines() if line.startswith("## "))
            self.assertFalse(missing, f"{skill['id']}: {missing}")
            self.assertNotIn("{{", text)

    def test_rendered_entry_limit(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = create_skill(root / "skills", "large")
            (directory / "modules").mkdir(exist_ok=True)
            (directory / "modules" / "large.md").write_text("x" * 2048, encoding="utf-8")
            with patch("cae_toolkit.skills.catalog.MAX_ENTRY_BYTES", 1024):
                with self.assertRaisesRegex(ValueError, "Rendered SKILL.md"):
                    validate_skill(directory)

    def test_missing_entry_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = create_skill(root / "skills", "broken")
            (directory / "SKILL.md").unlink()
            with self.assertRaises(ValueError):
                validate_skill(directory)


class ContractTests(unittest.TestCase):
    def test_documented_tools_and_commands_exist(self):
        repository = Path(__file__).resolve().parents[2]
        sources = {
            "threebar": ["CreateModel/ThreeBar/src/threebar/cli.py", "CreateModel/ThreeBar/src/threebar/mcp_server.py"],
            "hpcbridge": ["HPC/HPCBridge/src/hpcbridge/cli.py", "HPC/HPCBridge/src/hpcbridge/contracts.py"],
            "hypermesh-expert": ["HyperMeshExpert/src/hypermesh_expert/cli.py", "HyperMeshExpert/src/hypermesh_expert/mcp_server.py"],
            "glassmesh": ["Mesh/GlassMesh/src/glassmesh/cli.py", "Mesh/GlassMesh/src/glassmesh/contracts.py"],
            "tet-mesh-opt": ["Mesh/TetMesh/src/tet_mesh_opt/cli.py", "Mesh/TetMesh/src/tet_mesh_opt/contracts.py"],
            "stiffness-post": ["PostProcess/StiffnessPost/src/stiffness_post/cli.py", "PostProcess/StiffnessPost/src/stiffness_post/contracts.py"],
            "geom-clean": ["Geo_Clean/src/geom_clean/runner.py"],
        }
        documented = {
            "threebar": ["prepare-case", "inspect-case", "classify-step", "execute-case", "prepare_case", "execute_case"],
            "hpcbridge": ["prepare", "submit", "resume", "prepare_job", "submit_job", "resume_submission"],
            "hypermesh-expert": ["runtime-info", "create-job", "run-job", "hmexpert_create_job", "hmexpert_run_job"],
            "glassmesh": ["plan", "inspect", "run", "glassmesh_", "job_result"],
            "tet-mesh-opt": ["inspect", "generate", "optimize", "check", "tet_mesh_generate", "tet_mesh_job_result"],
            "stiffness-post": ["inspect", "plan", "run", "plan-reports", "inspect_odb", "run_analysis"],
            "geom-clean": ["--classify-only", "--output-dir", "--json"],
        }
        for project_id, tokens in documented.items():
            text = "\n".join((repository / path).read_text(encoding="utf-8") for path in sources[project_id])
            for token in tokens:
                self.assertIn(token, text, f"{project_id}: missing {token}")


class ExportTests(unittest.TestCase):
    def test_installed_config_has_no_source_path(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, str(root / "scripts/export_mcp.py")],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        server = json.loads(result.stdout)["mcpServers"]["cae-toolkit"]
        self.assertEqual(server["env"], {})
        self.assertEqual(server["args"], ["-m", "cae_toolkit.mcp_server"])


class PluginTests(unittest.TestCase):
    def test_plugin_discovery_and_invalid_entry(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plugin = root / "example"
            plugin.mkdir()
            (plugin / "plugin.toml").write_text('id="example"\nentry="main.py"\n', encoding="utf-8")
            (plugin / "main.py").write_text("print('ok')", encoding="utf-8")
            self.assertEqual(discover_plugins(root)[0]["id"], "example")
            (plugin / "plugin.toml").write_text('id="example"\n', encoding="utf-8")
            self.assertEqual(discover_plugins(root)[0]["entry"], "main.py")
            (plugin / "main.py").unlink()
            with self.assertRaises(PluginError):
                discover_plugins(root)


if __name__ == "__main__":
    unittest.main()
