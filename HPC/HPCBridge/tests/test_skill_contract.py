"""Contract tests for the operator-facing HPC workflow rules."""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "SKILL.md"


class HpcSkillContractTests(unittest.TestCase):
    def test_hpc_deployment_preflight_and_local_fallback_are_explicit(self):
        text = SKILL.read_text(encoding="utf-8")
        self.assertIn("先确认 HPC 是否已部署", text)
        self.assertIn("HPC 已部署且验证通过时，优先使用 HPC", text)
        self.assertIn("是否改为本地提交", text)
        self.assertIn("不得自动本地提交", text)
        self.assertIn("不得用 terminal 直接 `sbatch`", text)

    def test_cli_config_and_workspace_rules_are_explicit(self):
        text = SKILL.read_text(encoding="utf-8")
        self.assertIn("CLI 与 MCP 必须使用同一份配置", text)
        self.assertIn("hpcbridge --config <HPCBRIDGE_CONFIG> runtime-info", text)
        self.assertIn("NEEDS_REGISTRATION", text)
        self.assertIn("先复制到 profile.workspace", text)
        self.assertNotIn("cae capabilities", text)
        self.assertIn("confirmation_token", text)

    def test_post_submission_monitoring_and_odb_return_are_explicit(self):
        text = SKILL.read_text(encoding="utf-8")
        for expected in (
            "每 30 分钟检查一次",
            "hpc_download_result(confirmed=true)",
            "failure_evidence",
            "不得自动重提",
            "solver_status=unknown",
            "<job>.dat",
            "***ERROR",
            "failure_evidence` 为空",
            "FATAL ERRORS",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)

    def test_teamx_skill_mirrors_project_skill(self):
        teamx = (ROOT / "teamx-skill" / "SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(teamx, SKILL.read_text(encoding="utf-8"))

    def test_ehpc_reference_files_and_parameters_are_pinned(self):
        text = SKILL.read_text(encoding="utf-8")
        for expected in (
            r"D:\ehpc\subject\abaqus_v6.env",
            r"D:\ehpc\subject\Abaqus-owner_FRONT_250.sh",
            "std.out",
            "std.err",
            "DSY_Force_OS=linux_a64",
            "I_MPI_FABRICS='shm:tcp'",
            "srun hostname",
            "mp_host_list",
            "SMALauncher",
            "mp_mode=MPI",
            "double=off",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)


if __name__ == "__main__":
    unittest.main()
