import pytest

from screwmesh.core import MeshError, ScrewMesh, validate_parameters


def model(tmp_path):
    source = tmp_path / "source.hm"
    source.write_bytes(b"HM sample")
    return source


def test_plan_is_read_only_and_binds_source(tmp_path):
    plan = ScrewMesh().plan(model(tmp_path), tmp_path / "out.hm", screw_component_names=["SCREW_A"])
    assert plan["input_sha256"] and plan["code_sha256"] and plan["plan_id"]
    assert plan["screw_component_names"] == ["SCREW_A"]
    assert plan["structure_component_names"] == []
    assert plan["parameters"]["mesh_size"] == 0.5 and plan["parameters"]["head_layers"] == 2
    assert plan["parameters"]["collapse"] == 0.1 and plan["parameters"]["holnum"] == 8
    assert plan["stage"] == "screws"
    assert plan["geometry_preflight"] is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["source.hm"]


def test_structure_components_are_recorded(tmp_path):
    plan = ScrewMesh().plan(model(tmp_path), tmp_path / "out.hm",
                            screw_component_names=["SCREW_A"], structure_component_names=["PLATE"])
    assert plan["structure_component_names"] == ["PLATE"]


def test_structure_tet_stage_requires_structures_and_binds_runtime(tmp_path):
    source = model(tmp_path)
    with pytest.raises(MeshError, match="requires"):
        ScrewMesh().plan(source, tmp_path / "out.hm", screw_component_names=["SCREW_A"], stage="structure_tet")
    plan = ScrewMesh().plan(source, tmp_path / "out.hm", structure_component_names=["PLATE"], stage="structure_tet")
    assert plan["stages"] == ["structure_tet", "independent_reload"]
    assert plan["stage"] == "structure_tet"


def test_refuse_same_output_and_existing_output(tmp_path):
    source = model(tmp_path)
    with pytest.raises(MeshError, match="different"):
        ScrewMesh().plan(source, source, screw_component_names=["SCREW_A"])
    destination = tmp_path / "out.hm"
    destination.write_bytes(b"existing")
    with pytest.raises(MeshError, match="existing"):
        ScrewMesh().plan(source, destination, screw_component_names=["SCREW_A"])


def test_confirmation_and_changed_input(tmp_path):
    source = model(tmp_path)
    service = ScrewMesh()
    plan = service.plan(source, tmp_path / "out.hm", screw_component_names=["SCREW_A"])
    with pytest.raises(MeshError, match="confirmation"):
        service.validate_plan(plan)
    source.write_bytes(b"changed")
    with pytest.raises(MeshError, match="changed"):
        service.validate_plan(plan, confirmed=True)


@pytest.mark.parametrize("params", [{"mesh_size": 0}, {"mesh_size": float("inf")},
    {"jacobian": float("nan")}, {"jacobian": 0}, {"head_layers": True},
    {"head_layers": 0}, {"mesh_min_size": 1.0}, {"unknown": 1}, [], False,
    {"collapse": 0}, {"collapse": True}, {"holnum": 0}, {"holnum": True}])
def test_invalid_parameters_rejected(params):
    with pytest.raises(MeshError):
        validate_parameters(params)


@pytest.mark.parametrize("kwargs", [
    {"screw_component_names": []},
    {"screw_component_names": ["A", "A"]},
    {"screw_component_names": ["bad\nname"]},
    {"screw_component_names": [""]},
    {"screw_component_names": ["A"], "structure_component_names": ["A"]},
    {"screw_component_names": ["A"], "structure_component_names": ["B", "B"]},
])
def test_invalid_targets_rejected(tmp_path, kwargs):
    with pytest.raises(MeshError):
        ScrewMesh().plan(model(tmp_path), tmp_path / "out.hm", **kwargs)


def test_tampered_plan_rejected(tmp_path):
    service = ScrewMesh()
    plan = service.plan(model(tmp_path), tmp_path / "out.hm", screw_component_names=["SCREW_A"])
    plan["screw_component_names"] = ["Other"]
    with pytest.raises(MeshError, match="modified"):
        service.validate_plan(plan, confirmed=True)