"""Agent routing and software-call rules shared by the digital employees."""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / "CAEToolkit" / "skills"


class AgentCapabilitySkillTests(unittest.TestCase):
    def read_skill(self, project: str) -> str:
        return (SKILLS / project / "SKILL.md").read_text(encoding="utf-8")

    def test_orchestrator_defines_software_policy_and_agent_boundaries(self):
        text = self.read_skill("cae-orchestrator")
        for expected in (
            "默认使用执行机已经安装的现有软件版本",
            "不把许可证检查作为前置条件",
            "## Agent 能力边界与派单（必须执行）",
            "| 几何清理工程师 |",
            "| 网格工程师 |",
            "| 三杆弯工程师 |",
            "| HPC 作业管理 |",
            "不得把同一任务同时派给所有 Agent",
            "不得把 SimLab/HyperMesh 体网格失败派给 HPC 查询许可证",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)

    def test_threebar_is_rod_only_and_does_not_diagnose_licenses(self):
        text = self.read_skill("threebar")
        for expected in (
            "三杆弯工程师只创建并划分 `LoadRod` 与两根 `SupportRod`",
            "严禁对非三杆组件调用 NewTetmesh、FPC、Envelope、TetMesh、solidmap",
            "不做几何清理",
            "不诊断 HyperMesh/SimLab/Abaqus 许可证",
            "许可证不作为前置检查，直接执行脚本",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)

    def test_geom_clean_does_not_mesh_and_hands_off_short_name(self):
        text = self.read_skill("geom-clean")
        for expected in (
            "不负责网格划分、材料、属性、连接、工况、INP 导出或 HPC 求解",
            "时间戳任务目录不得直接作为最终交付目录",
            "不做许可证前置检查",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)

    def test_mesh_engineer_returns_geometry_evidence_instead_of_repairing(self):
        text = self.read_skill("tet-mesh-opt")
        for expected in (
            "不负责几何修复、材料、属性、连接、工况、INP 导出或 HPC 求解",
            "证据指向自交、重叠边/面、短边或退化几何时，交给队长转几何清理工程师",
            "不得把 SimLab/HyperMesh 网格失败转交 HPC 查询许可证",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)

    def test_hpc_does_not_handle_local_cae_or_license_diagnostics(self):
        text = self.read_skill("hpcbridge")
        for expected in (
            "不负责 HyperMesh/SimLab 网格划分、几何修复、材料/连接/工况或本地许可证诊断",
            "不得以“检查许可证”为由转交 HPC",
            "不主动做许可证前置检查",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)

    def test_direct_agent_skills_keep_the_same_boundaries(self):
        tet = (ROOT / "Mesh" / "TetMesh" / "integrations" / "hermes" / "SKILL.md").read_text(encoding="utf-8")
        geom = (ROOT / "Geo_Clean" / "integrations" / "hermes" / "skill" / "SKILL.md").read_text(encoding="utf-8")
        hpc = (ROOT / "HPC" / "HPCBridge" / "SKILL.md").read_text(encoding="utf-8")
        teamx_hpc = (ROOT / "HPC" / "HPCBridge" / "teamx-skill" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("不擅自修几何，也不派 HPC 查许可证", tet)
        self.assertIn("不做许可证前置检查", geom)
        self.assertIn("不负责 HyperMesh/SimLab 网格划分", hpc)
        self.assertEqual(teamx_hpc, hpc)

    def test_orchestrator_requires_exactly_three_final_files(self):
        text = self.read_skill("cae-orchestrator")
        for expected in (
            "## 全任务最终清理与三文件验收（必须执行）",
            "恰好只有 3 个普通文件",
            "不得残留任何子目录、符号链接",
            "不得以“保留诊断”“便于复现”“审计需要”为由保留",
            "清理失败或最终文件数不是 3 时，不得声称任务完整完成",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)

    def test_threebar_cleanup_covers_every_agent_generated_script(self):
        text = self.read_skill("threebar")
        for expected in (
            "不论由队长、三杆弯工程师还是其他 Agent 生成，都不得保留",
            "Tcl、Python、Shell、批处理",
            "递归审计最终成果目录",
            "恰好只有第一步 HM、FRONT INP、BACK INP 三个普通文件",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)

    def test_upstream_agents_do_not_leave_scripts_in_final_directory(self):
        geom = self.read_skill("geom-clean")
        tet = self.read_skill("tet-mesh-opt")
        direct_geom = (ROOT / "Geo_Clean" / "integrations" / "hermes" / "skill" / "SKILL.md").read_text(encoding="utf-8")
        direct_tet = (ROOT / "Mesh" / "TetMesh" / "integrations" / "hermes" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("不得在队长最终成果目录遗留测试脚本、Tcl、日志、临时模型或诊断文件", geom)
        self.assertIn("不得在队长最终成果目录遗留测试脚本、Tcl、日志、临时模型或诊断文件", tet)
        self.assertIn("不得遗留脚本或中间文件", direct_geom)
        self.assertIn("不得在队长最终成果目录遗留测试脚本、Tcl、日志、临时模型或诊断文件", direct_tet)


if __name__ == "__main__":
    unittest.main()
