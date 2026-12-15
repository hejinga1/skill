import pytest

from envelopemesh.core import EnvelopeMesh, MeshError, validate_parameters


def model(tmp_path):
    source = tmp_path / "source.hm"
    source.write_bytes(b"HM sample")
    return source


def plan(tmp_path, **kwargs):
    return EnvelopeMesh().plan(model(tmp_path), tmp_path / "out.hm", **kwargs)


def test_components_plan_is_read_only_and_binds_source(tmp_path):
    result = plan(tmp_path, component_names=["ENV_A"])
    assert result["input_sha256"] and result["code_sha256"] and result["plan_id"]
    assert result["mode"] == "components" and result["component_names"] == ["ENV_A"]
    assert result["parameters"]["mesh_size"] == 0.5 and result["parameters"]["min_layers"] == 2
    assert result["geometry_preflight"] is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["source.hm"]


def test_solids_mode_plan(tmp_path):
    result = plan(tmp_path, mode="solids", solid_ids=[10, 11])
    assert result["solid_ids"] == [10, 11] and result["component_names"] is None


def test_refuse_same_output_and_existing_output(tmp_path):
    source = model(tmp_path)
    with pytest.raises(MeshError, match="different"):
        EnvelopeMesh().plan(source, source, component_names=["ENV_A"])
    destination = tmp_path / "out.hm"
    destination.write_bytes(b"existing")
    with pytest.raises(MeshError, match="existing"):
        EnvelopeMesh().plan(source, destination, component_names=["ENV_A"])


def test_confirmation_and_changed_input(tmp_path):
    source = model(tmp_path)
    service = EnvelopeMesh()
    created = service.plan(source, tmp_path / "out.hm", component_names=["ENV_A"])
    with pytest.raises(MeshError, match="confirmation"):
        service.validate_plan(created)
    source.write_bytes(b"changed")
    with pytest.raises(MeshError, match="changed"):
        service.validate_plan(created, confirmed=True)


def test_min_layers_restores_upstream_range(tmp_path):
    assert validate_parameters({"min_layers": 1000})["min_layers"] == 1000
    with pytest.raises(MeshError):
        validate_parameters({"min_layers": 1001})


def test_partial_plan_flag_is_fingerprinted(tmp_path):
    result = plan(tmp_path, component_names=["ENV_A"], allow_partial=True)
    assert result["allow_partial"] is True
    assert EnvelopeMesh().validate_plan(result, confirmed=True) == result
    result["allow_partial"] = False
    with pytest.raises(MeshError, match="modified"):
        EnvelopeMesh().validate_plan(result, confirmed=True)


@pytest.mark.parametrize("params", [{"mesh_size": 0}, {"mesh_size": float("inf")},
    {"jacobian": float("nan")}, {"jacobian": 0}, {"min_layers": True},
    {"min_layers": 0}, {"mesh_min_size": 1.0}, {"unknown": 1}, [], False])
def test_invalid_parameters_rejected(params):
    with pytest.raises(MeshError):
        validate_parameters(params)


@pytest.mark.parametrize("kwargs", [
    {"component_names": []},
    {"component_names": ["A", "A"]},
    {"component_names": ["_envTmp1"]},
    {"component_names": ["bad\nname"]},
    {"component_names": [""]},
    {"component_names": ["ENV_A"], "solid_ids": [1]},
    {"mode": "solids"},
    {"mode": "solids", "solid_ids": [0]},
    {"mode": "solids", "solid_ids": [1, 1]},
    {"mode": "other", "component_names": ["A"]},
    {"mode": "solids", "solid_ids": [1], "component_names": ["A"]},
])
def test_invalid_targets_rejected(tmp_path, kwargs):
    with pytest.raises(MeshError):
        plan(tmp_path, **kwargs)


def test_tampered_plan_rejected(tmp_path):
    service = EnvelopeMesh()
    created = service.plan(model(tmp_path), tmp_path / "out.hm", component_names=["ENV_A"])
    created["component_names"] = ["Other"]
    with pytest.raises(MeshError, match="modified"):
        service.validate_plan(created, confirmed=True)
