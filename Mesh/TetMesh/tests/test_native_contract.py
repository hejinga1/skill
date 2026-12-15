"""Exercise real Tcl control flow while stubbing only external CAE operations."""
import unittest
import ast
import tempfile
from pathlib import Path

from tet_mesh_opt.executor import RESOURCES

try:
    import tkinter
except ImportError:
    tkinter = None


@unittest.skipIf(tkinter is None, "Optional Tcl interpreter is unavailable")
class NativeControlFlow(unittest.TestCase):
    def setUp(self):
        self.tcl = tkinter.Tcl()
        self.tcl.eval("namespace eval ::NewTetmesh {variable Embedded 1}")
        self.tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "NewTetmesh.tcl"))

    def test_complete_embedded_load_without_gui_or_external_pack(self):
        self.assertEqual(self.tcl.eval("set ::NewTetmesh::LoadedComplete"), "1")
        self.assertEqual(self.tcl.eval("set ::NewTetmesh::Version"), "2026.11.14-single.13")
        self.assertEqual(self.tcl.eval("set ::NewTetmeshSingle::DefaultSimLabPath"), "")
        for path in ("codec.tcl", "model.tcl", "driver.tcl"):
            self.tcl.call("source", "-encoding", "utf-8", str(RESOURCES / path))
        self.assertEqual(self.tcl.eval("llength [info commands ::TetMeshOpt::Main]"), "1")

    def test_optimization_assets_compile_with_explicit_mm_export(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("meshopt_surf.py", "meshopt_surf1.py", "meshopt_sold.py"):
                path = Path(folder) / name
                self.tcl.call("::NewTetmeshSingle::WriteAsset", name, str(path))
                text = path.read_text(encoding="utf-8")
                ast.parse(text)
                self.assertIn('MPA (mm t N s)', text)
                self.assertIn('simlab.execute(ExportTetMesh)', text)
                self.assertNotIn('simlab.execute(ExportandSolve)', text)

    def test_module_membership_accepts_only_owned_candidates(self):
        self.tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "codec.tcl"))
        self.tcl.call("source", "-encoding", "utf-8", str(RESOURCES / "model.tcl"))
        self.tcl.eval("""
            proc ::TetMeshOpt::Record {type id} {return {comps {1 2 6} titles 1}}
            proc ::TetMeshOpt::Ids {type} {return {2}}
            set baseline {records {modules {2 {comps {1 2} titles 1}}} protected_counts {modules 1}}
        """)
        self.assertEqual(self.tcl.eval("::TetMeshOpt::CheckPreserved $baseline {6}"), "")
        self.assertNotEqual(self.tcl.eval("::TetMeshOpt::CheckPreserved $baseline {}"), "")

    def prepare_continuation(self, code):
        self.tcl.eval("""
            set ::nativeCalled 0
            proc ::NewTetmesh::RunSimLab {args} {return [dict create status MARK1_EXPORT_SUCCESS]}
            proc ::NewTetmesh::ImportMark1SurfaceMesh {args} {return {surface}}
            proc ::NewTetmesh::CheckMark1SurfaceMesh {args} {return {}}
            proc ::NewTetmesh::DeleteTemporaryComponents {args} {return}
            proc ::NewTetmesh::NativeVolumeMesh {args} {
                incr ::nativeCalled
                return [dict create ok 1 inp result.inp tets 5 volume 1.0 free_edges 0 nonmanifold_edges 0]
            }
            proc ::NewTetmesh::ProcessTetMeshInHyperMesh {args} {
                return [list HM3D_CHECK_PASS {} [list {} {} {} [dict create volume 1.0]]]
            }
            proc ::NewTetmesh::CreateElementMarkForComponents {args} {return 1}
            proc ::hm_getmark {args} {return {1 2 3 4 5}}
            proc ::NewTetmesh::ReadStatus {args} {return {}}
        """)
        self.tcl.eval("proc ::NewTetmesh::RunMark1TetContinuation {args} {return -code error -errorcode {NEWTETMESH " + code + "} simulated}")

    def test_cancel_timeout_cleanup_never_trigger_fallback(self):
        for code in ("CANCELLED", "TIMEOUT", "CLEANUP_FAILED", "MONITOR_FAILED"):
            with self.subTest(code=code):
                self.prepare_continuation(code)
                self.tcl.eval("catch {::NewTetmesh::RunSolidJob {1 1 cube} /not-existing [dict create python p stp s corner 0 mapping 0 warnings {}]} message options")
                self.assertEqual(self.tcl.eval("set ::nativeCalled"), "0")
                self.assertEqual(self.tcl.eval("dict get $options -errorcode"), "NEWTETMESH " + code)

    def test_compute_fallback_is_success_with_informational_message(self):
        self.prepare_continuation("COMPUTE_FAILED")
        self.tcl.eval("set result [::NewTetmesh::RunSolidJob {1 1 cube} /not-existing [dict create python p stp s corner 0 mapping 0 warnings {}]]")
        self.assertEqual(self.tcl.eval("dict get $result status"), "success")
        self.assertEqual(self.tcl.eval("dict get $result native_fallback"), "1")
        self.assertEqual(self.tcl.eval("llength [dict get $result warnings]"), "0")
        self.assertEqual(self.tcl.eval("llength [dict get $result messages]"), "1")


if __name__ == "__main__":
    unittest.main()
