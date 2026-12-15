import pytest

from fpcmesh.core import FPCMesh, MeshError, validate_parameters


def model(tmp_path):
    source = tmp_path / "source.hm"
    source.write_bytes(b"HM sample")
    return source


def test_plan_is_read_only_and_binds_source(tmp_path):
    plan = FPCMesh().plan(model(tmp_path), ["FPC_A"], output_path=tmp_path / "out.hm")
    assert plan["input_sha256"] and plan["code_sha256"] and plan["plan_id"]
    assert plan["component_names"] == ["FPC_A"]
    assert plan["parameters"]["mesh_size"] == 0.5
    assert plan["parameters"]["thick_layers"] == 1
    assert plan["geometry_preflight"] is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["source.hm"]


def test_refuse_same_output_and_existing_output(tmp_path):
    source = model(tmp_path)
    with pytest.raises(MeshError, match="different"):
        FPCMesh().plan(source, ["FPC_A"], output_path=source)
    destination = tmp_path / "out.hm"
    destination.write_bytes(b"existing")
    with pytest.raises(MeshError, match="existing"):
        FPCMesh().plan(source, ["FPC_A"], output_path=destination)


def test_confirmation_and_changed_input(tmp_path):
    source = model(tmp_path)
    service = FPCMesh()
    plan = service.plan(source, ["FPC_A"], output_path=tmp_path / "out.hm")
    with pytest.raises(MeshError, match="confirmation"):
        service.validate_plan(plan)
    source.write_bytes(b"changed")
    with pytest.raises(MeshError, match="changed"):
        service.validate_plan(plan, confirmed=True)


@pytest.mark.parametrize("params", [{"mesh_size": 0}, {"mesh_size": float("inf")},
    {"jacobian": float("nan")}, {"jacobian": 0}, {"thick_layers": True},
    {"thick_layers": 0}, {"mesh_min_size": 1.0}, {"angle_quad_min": 90},
    {"angle_tria_max": 60}, {"unknown": 1}, [], False])
def test_invalid_parameters_rejected(params):
    with pytest.raises(MeshError):
        validate_parameters(params)


@pytest.mark.parametrize("names", [[], ["A", "A"], ["tempfpc"], ["FPC_FAILED_1"],
    ["bad\nname"], [""], "FPC_A", [1]])
def test_invalid_component_names_rejected(tmp_path, names):
    with pytest.raises(MeshError):
        FPCMesh().plan(model(tmp_path), names, output_path=tmp_path / "out.hm")


def test_tampered_plan_rejected(tmp_path):
    source = model(tmp_path)
    service = FPCMesh()
    plan = service.plan(source, ["FPC_A"], output_path=tmp_path / "out.hm")
    plan["component_names"] = ["Other"]
    with pytest.raises(MeshError, match="modified"):
        service.validate_plan(plan, confirmed=True)
