"""Native bridge protocol with Abaqus modules replaced, not a real Abaqus run."""
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

from stiffness_post.executor import digest


def test_native_bridge_preserves_rf_zero_cf_fallback_and_numeric_checkpoint(tmp_path, monkeypatch):
    times = [index/10 for index in range(101)]
    outputs = {'RF3':SimpleNamespace(data=[(t,0) for t in times]),
               'CF3':SimpleNamespace(data=[(t,18*t) for t in times]),
               'U3':SimpleNamespace(data=[(t,t) for t in times])}
    node = SimpleNamespace(label=1,instanceName='ASSEMBLY')
    odb = SimpleNamespace(rootAssembly=SimpleNamespace(nodeSets={'REF-LOADROD':SimpleNamespace(nodes=[node])},instances={}),
        steps={'Step-1':SimpleNamespace(historyRegions={'Node ASSEMBLY.1':SimpleNamespace(description='REF-LOADROD',historyOutputs=outputs)},frames=[])},close=lambda:None)
    class Session:
        def openOdb(self,*args,**kwargs):
            assert kwargs['readOnly'] is True
            return odb
        def XYData(self, name, data):
            return SimpleNamespace(data=data)
    abaqus = ModuleType('abaqus'); abaqus.session=Session()
    constants=ModuleType('abaqusConstants'); cae=ModuleType('caeModules')
    cae.butterworthFilter=lambda xyData,cutoffFrequency: (assert_cutoff(cutoffFrequency) or xyData)
    for name,module in [('abaqus',abaqus),('abaqusConstants',constants),('caeModules',cae)]:
        monkeypatch.setitem(sys.modules,name,module)
    native=Path(__file__).parents[1]/'src/stiffness_post/native'
    spec=importlib.util.spec_from_file_location('native_bridge_fixture',native/'bridge.py')
    bridge=importlib.util.module_from_spec(spec); spec.loader.exec_module(bridge)
    request={'action':'analysis','job_id':'fixture','input_path':str(tmp_path/'model.odb'),'input_sha256':'source-fixture',
        'algorithm_sha256':digest(native/'legacy_post.py'),'parameters':{'node_set':'REF-LOADROD','displacement_node_set':'','step_name':'',
        'cutoff_frequency_khz':3.0,'fit_start_force_n':20.0,'fit_end_force_n':140.0},
        'selection':{'step_name':'Step-1','force_ref':'assembly:REF-LOADROD','displacement_ref':'assembly:REF-LOADROD',
          'force_region':'Node ASSEMBLY.1','displacement_region':'Node ASSEMBLY.1'},
        'output_dir':str(tmp_path),'numeric_path':str(tmp_path/'numeric.json'),'result_path':str(tmp_path/'final.json')}
    path=tmp_path/'request.json';path.write_text(json.dumps(request))
    monkeypatch.setattr(sys,'argv',['bridge.py','--',str(path)])
    bridge.main()
    final=json.loads((tmp_path/'final.json').read_text())
    numeric=json.loads((tmp_path/'numeric.json').read_text())
    assert final['success'] and numeric['success']
    assert numeric['summary']['force_output']=='CF3'
    assert numeric['summary']['stiffness']==18.0
    assert numeric['summary']['peak_is_fallback'] is True
    assert final['summary']['animation_status']=='failed'
    assert numeric['job_id']=='fixture'


def assert_cutoff(value):
    assert value==3.0  # Existing operator uses inverse-ms; never silently change to 3000.
