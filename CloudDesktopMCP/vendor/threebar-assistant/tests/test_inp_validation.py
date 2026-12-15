"""INP parameter/identity checks use tiny synthetic decks, never real model fixtures."""
from pathlib import Path
import pytest
from threebar.workflow import ThreeBar, _parameters


def deck(direction='FRONT', load=8, time=10, field=0.1, history=0.01, frequency=1):
    value=-load if direction=='FRONT' else load
    return f'''*HEADING
synthetic keyword fixture, not a solve-ready model
*NSET, NSET=REF-LOADROD
1,
*NSET, NSET=REF-SUPPORTROD
2,
*RIGID BODY, REF NODE=REF-LOADROD, ELSET=LoadRod
*RIGID BODY, REF NODE=REF-SUPPORTROD, ELSET=SupportRod
*AMPLITUDE, NAME=load_curve, DEFINITION=SMOOTH STEP
0, 0, {time}, 1
*STEP, NLGEOM=YES
*DYNAMIC, EXPLICIT
, {time}
*BOUNDARY
REF-SUPPORTROD, 1, 6, 0
*BOUNDARY, AMPLITUDE=load_curve
REF-LOADROD, 1, 2, 0
REF-LOADROD, 3, 3, {value}
REF-LOADROD, 4, 6, 0
*VARIABLE MASS SCALING, DT=1.6e-5, TYPE=BELOW MIN, FREQUENCY={frequency}
*OUTPUT, FIELD, TIME INTERVAL={field}
*NODE OUTPUT
U,
*ELEMENT OUTPUT
S, LE, PEEQ
*OUTPUT, HISTORY, TIME INTERVAL={history}
*NODE OUTPUT, NSET=REF-LOADROD
U3, RF3, CF3
*END STEP
'''


def run_fixture(tmp_path, mutation):
    source=tmp_path/'source.hm';source.write_bytes(b'fake source')
    def fake(action, params):
        if action=='inspect':return {'status':'ok','components':[{'name':'Metal'},{'name':'Plastic'}]}
        if action=='build_case':
            output=Path(params['hm_path']).with_name('built.hm');output.write_bytes(b'fake built')
            return {'status':'ok','copy_path':str(output),'check_passed':'1',
                'check_details':[key+'=OK' for key in ('mesh','material','connect','rod','load','output','template')]}
        paths=[]
        for direction in ('FRONT','BACK'):
            path=Path(params['copy_path']).parent/('case_'+direction+'_8mm.inp')
            text=mutation(deck(direction),direction)
            path.write_text(text,encoding='utf-8');paths.append(str(path))
        return {'status':'ok','inp_files':paths}
    service=ThreeBar(config={},executor=fake)
    plan=service.prepare(str(source),metal_component='Metal',plastic_component='Plastic',output_dir=str(tmp_path/'output'))
    return service.execute(service.inspect(plan),confirmed=True)


@pytest.mark.parametrize('mutation',[
    lambda text,direction:'*HEADING\nnot a valid export',
    lambda text,direction:deck(direction,load=7),
    lambda text,direction:deck('BACK'),
    lambda text,direction:deck(direction,time=9),
    lambda text,direction:deck(direction,history=0.1),
    lambda text,direction:deck(direction,field=0.2),
    lambda text,direction:deck(direction,frequency=100),
    lambda text,direction:text.replace('DT=1.6e-5','DT=2e-5'),
    lambda text,direction:text.replace('*STEP, NLGEOM=YES','*STEP, NLGEOM'),
    lambda text,direction:text.replace('REF NODE=REF-LOADROD','REF NODE'),
    lambda text,direction:text.replace('U3, RF3, CF3','U3'),
    lambda text,direction:text+'*INCLUDE, INPUT=unapproved.inc\n',
])
def test_nonempty_wrong_export_is_not_success(tmp_path,mutation):
    result=run_fixture(tmp_path,mutation)
    assert result['status']=='failed'


def test_valid_parameter_export_passes(tmp_path):
    result=run_fixture(tmp_path,lambda text,direction:text)
    assert result['status']=='passed'


def test_mass_scaling_frequency_is_explicit_and_integer():
    assert _parameters({'mass_scaling_frequency':100})['mass_scaling_frequency']==100
    for value in (0,-1,1.5,True):
        with pytest.raises(ValueError):_parameters({'mass_scaling_frequency':value})


def test_legacy_reference_case_settings_are_supported(tmp_path):
    from threebar.inp import validate_export
    path=tmp_path/'legacy_BACK.inp'
    path.write_text(deck('BACK',field=0.2,frequency=100).replace('REF-LOADROD','ref-LoadRod').replace('REF-SUPPORTROD','ref-SupportRod'),encoding='utf-8')
    result=validate_export(path,_parameters({'output_field_interval':0.2,'mass_scaling_frequency':100}),'BACK')
    assert result['status']=='passed' and result['scope']=='case_parameters_only'
    assert result['solver_ready'] is False


def test_empty_file_name_load_tag_is_not_the_authority(tmp_path):
    from threebar.inp import validate_export
    path=tmp_path/'case_FRONT_7mm.inp';path.write_text(deck('FRONT',load=8),encoding='utf-8')
    assert validate_export(path,_parameters({}),'FRONT')['loading_value']==-8
    with pytest.raises(ValueError):validate_export(path,_parameters({'load_value':7}),'FRONT')


def test_mass_frequency_is_forwarded_to_tcl_case_parameters():
    import tkinter
    source=(Path(__file__).parents[1]/'src/threebar/assets/3Bar/3bar_batch.tcl').read_text(encoding='utf-8')
    interpreter=tkinter.Tcl()
    interpreter.eval('namespace eval ::Batch {}; namespace eval ::ThreeRodBend {}; namespace eval ::ThreeRodBendStep1 {}')
    interpreter.eval('proc ::Batch::Get {key default} {switch -- $key {mass_scaling_frequency {return 100} metal_component {return Metal} plastic_component {return Plastic} default {return $default}}}')
    interpreter.eval('proc ::ThreeRodBendStep1::ValidateMidComponentSelection {} {return {1 ok}}; proc ::Batch::Log {args} {}')
    lines=source[source.index('proc ::Batch::ApplyCaseParams {}'):].splitlines(keepends=True)
    body=''
    for line in lines:
        body+=line
        if interpreter.call('info','complete',body):break
    interpreter.eval(body);interpreter.eval('::Batch::ApplyCaseParams')
    assert int(interpreter.getvar('::ThreeRodBend::MassFrequence'))==100


