"""TeamX/Multica wrapper skill must preserve HPC-first execution rules."""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "hpcbridge" / "SKILL.md"


class HpcBridgeWrapperSkillTests(unittest.TestCase):
    def test_wrapper_requires_hpc_preflight_before_local_fallback(self):
        text = SKILL.read_text(encoding="utf-8")
        self.assertIn("HPC 部署探测与提交方式选择", text)
        self.assertIn("hpcbridge` 为 `available=true", text)
        self.assertIn("HPC 可用时优先使用 HPC", text)
        self.assertIn("是否改为本地提交", text)
        self.assertIn("不得自动本地提交", text)
        self.assertIn("不得用 terminal 直接 `sbatch`", text)

    def test_wrapper_uses_cae_toolkit_and_dynamic_config(self):
        text = SKILL.read_text(encoding="utf-8")
        self.assertIn("cae capabilities", text)
        self.assertIn("cae run hpcbridge -- runtime-info", text)
        self.assertIn("HPCBRIDGE_CONFIG", text)
        self.assertIn("NEEDS_REGISTRATION", text)
        self.assertIn("复制到 `hpc_onboarding_status`", text)

    def test_wrapper_pins_ehpc_runtime_contract(self):
        text = SKILL.read_text(encoding="utf-8")
        for expected in (
            "deploy/ehpc/hpcbridge.toml.example",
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

    def test_wrapper_contains_monitoring_and_failure_diagnosis(self):
        text = SKILL.read_text(encoding="utf-8")
        for expected in (
            "每 30 分钟检查一次",
            "confirmation_token",
            "<job>.dat",
            "***ERROR",
            "FATAL ERRORS",
            "failure_evidence` 为空",
            "hpc_download_result(confirmed=true)",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)


if __name__ == "__main__":
    unittest.main()
