"""P1 history identities must be exact, never a positive name score."""
import ast
import builtins
import importlib.util
from pathlib import Path
import re
from types import SimpleNamespace

import pytest


def bridge_and_legacy():
    native=Path(__file__).parents[1]/'src/stiffness_post/native'
    spec=importlib.util.spec_from_file_location('p1_bridge',native/'bridge.py')
    bridge=importlib.util.module_from_spec(spec);spec.loader.exec_module(bridge)
    text=(native/'legacy_post.py').read_text(encoding='utf-8'); lines=text.splitlines(keepends=True)
    names={'_flatten_nodes','_history_region_score','_history_output_key','_history_output_is_zero','_output_value_range','_repository_keys'}
    legacy={'_python_builtins':builtins,'re':re}
    for node in ast.parse(text).body:
        if isinstance(node,ast.FunctionDef) and node.name in names:
            exec(compile(''.join(lines[node.lineno-1:node.end_lineno]),str(native/'legacy_post.py'),'exec'),legacy)
    return bridge,legacy


def odb_for(region_name, point=None):
    def instance(name):
        return SimpleNamespace(nodeSets={'REF-LOADROD':SimpleNamespace(nodes=[SimpleNamespace(label=1,instanceName=name)])})
    region=SimpleNamespace(description='REF-LOADROD',historyOutputs={'RF3':SimpleNamespace(data=[(0,0),(1,18)]),'U3':SimpleNamespace(data=[(0,0),(1,1)])})
    if point is not None: region.point=point
    odb=SimpleNamespace(rootAssembly=SimpleNamespace(nodeSets={},instances={'PART_A':instance('PART_A'),'PART_B':instance('PART_B')}),
        steps={'Step-1':SimpleNamespace(historyRegions={region_name:region})})
    selection={'step_name':'Step-1','force_ref':'PART_A:REF-LOADROD','displacement_ref':'PART_A:REF-LOADROD',
        'force_region':region_name,'displacement_region':region_name}
    return odb,selection


@pytest.mark.parametrize('name',['Node PART_B.1','Node PART_A.2','Node PART_A.11','arbitrary REF-LOADROD'])
def test_wrong_or_unprovable_region_identity_rejected(name):
    bridge,legacy=bridge_and_legacy();odb,selection=odb_for(name)
    with pytest.raises(ValueError,match='identity|instance|node'):
        bridge.exact_selection(odb,selection,legacy)


def test_canonical_exact_instance_and_node_accepted():
    bridge,legacy=bridge_and_legacy();odb,selection=odb_for('Node PART_A.1')
    assert bridge.exact_selection(odb,selection,legacy)['force_region_key']=='Node PART_A.1'


def test_real_point_identity_can_prove_custom_region():
    bridge,legacy=bridge_and_legacy()
    point=SimpleNamespace(node=SimpleNamespace(label=1,instanceName='PART_A'))
    odb,selection=odb_for('custom history output',point)
    assert bridge.exact_selection(odb,selection,legacy)['force_region_key']=='custom history output'


def test_point_and_key_contradiction_rejected():
    bridge,legacy=bridge_and_legacy()
    point=SimpleNamespace(node=SimpleNamespace(label=1,instanceName='PART_A'))
    odb,selection=odb_for('Node PART_B.1',point)
    with pytest.raises(ValueError):bridge.exact_selection(odb,selection,legacy)
