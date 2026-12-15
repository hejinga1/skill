import pytest

from glassmesh.core import GlassMesh, MeshError, validate_parameters


def model(tmp_path):
    source = tmp_path / "source.hm"
    source.write_bytes(b"HM sample")
    return source


def test_plan_is_read_only_and_binds_source(tmp_path):
    plan = GlassMesh().plan(model(tmp_path), "TP-LENS-R-CG5", output_path=tmp_path / "out.hm")
    assert plan["input_sha256"] and plan["code_sha256"] and plan["plan_id"]
    assert plan["parameters"]["mesh_size"] == 0.8
    assert plan["geometry_preflight"] is False
    assert plan["stages"] == ["split", "seams", "secondary_split", "hardpoints", "surface", "solids", "independent_reload"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["source.hm"]


def test_refuse_same_output_and_existing_output(tmp_path):
    source = model(tmp_path)
    with pytest.raises(MeshError, match="different"):
        GlassMesh().plan(source, "TP-LENS-R-CG5", output_path=source)
    destination = tmp_path / "out.hm"
    destination.write_bytes(b"existing")
    with pytest.raises(MeshError, match="existing"):
        GlassMesh().plan(source, "TP-LENS-R-CG5", output_path=destination)


def test_confirmation_and_changed_input(tmp_path):
    source = model(tmp_path)
    service = GlassMesh()
    plan = service.plan(source, "TP-LENS-R-CG5", output_path=tmp_path / "out.hm")
    with pytest.raises(MeshError, match="confirmation"):
        service.validate_plan(plan)
    source.write_bytes(b"changed")
    with pytest.raises(MeshError, match="changed"):
        service.validate_plan(plan, confirmed=True)


@pytest.mark.parametrize("params", [{"mesh_size": 0}, {"mesh_size": float("inf")},
    {"jacobian": float("nan")}, {"thick_layers": True}, {"material": "bad space"},
    {"skip_meshed_faces": 1}, {"unknown": 1}, [], False])
def test_invalid_parameters_rejected(params):
    with pytest.raises(MeshError):
        validate_parameters(params)


def test_invalid_component_and_tampered_plan(tmp_path):
    source = model(tmp_path)
    service = GlassMesh()
    with pytest.raises(MeshError, match="component"):
        service.plan(source, "bad\nname", output_path=tmp_path / "out.hm")
    with pytest.raises(MeshError, match="TP-LENS-R-CG5"):
        service.plan(source, "TP-LENS-R-OTHER", output_path=tmp_path / "out.hm",
                     parameters={"material": "CG5"})
    plan = service.plan(source, "TP-LENS-R-CG5", output_path=tmp_path / "out.hm")
    plan["component_name"] = "Other"
    with pytest.raises(MeshError, match="modified"):
        service.validate_plan(plan, confirmed=True)
