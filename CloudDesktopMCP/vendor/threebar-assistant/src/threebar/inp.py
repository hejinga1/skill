"""Read-only, bounded INP case-parameter checks; not an Abaqus grammar/solver validator."""
from collections import Counter
import hashlib
from itertools import islice
import math
import mmap
from pathlib import Path
import re


class InpError(ValueError):
    pass


def fields(line):
    return [part.strip().strip('"') for part in re.split(r',(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)',line)]


def header(line):
    parts=fields(line)
    keyword=' '.join(parts[0].upper().split())
    attrs={}
    for part in parts[1:]:
        key,sep,value=part.partition('=')
        key=' '.join(key.upper().split())
        if key:
            if key in attrs:raise InpError('Duplicate INP keyword attribute')
            attrs[key]=value.strip().strip('"') if sep else None
    return keyword,attrs


def text(data):
    try:return data.decode('utf-8-sig')
    except UnicodeDecodeError:return data.decode('gb18030')


def rows(data,start,end):
    result=[];position=data.find(b'\n',start,end)+1
    while position>0 and position<end:
        stop=data.find(b'\n',position,end)
        if stop<0:stop=end
        if stop-position>65536:raise InpError('INP case row exceeds inspection budget')
        value=text(data[position:stop]).strip();position=stop+1
        if value and not value.startswith('**'):
            if len(result)>=256:raise InpError('INP case section exceeds inspection budget')
            result.append(fields(value))
    return result


def attribute(attrs,key):
    return attrs.get(key) or ''


def number(value):
    try:result=float(value.replace('D','E').replace('d','e'))
    except (ValueError,AttributeError) as exc:raise InpError('INP case value is not numeric') from exc
    if not math.isfinite(result):raise InpError('INP case value is not finite')
    return result


def same(actual,expected):
    return math.isclose(actual,float(expected),rel_tol=1e-8,abs_tol=1e-10)


SURFACE_INTERACTION_SUBKEYWORDS = frozenset({
    'COHESIVE BEHAVIOR', 'FRICTION', 'SURFACE BEHAVIOR',
    'DAMAGE INITIATION', 'DAMAGE EVOLUTION', 'DAMAGE STABILIZATION',
    'GAP CONDUCTANCE', 'GAP RADIATION', 'GAP HEAT GENERATION',
    'GAP ELECTRICAL CONDUCTANCE', 'THERMAL CONDUCTANCE', 'CONTACT DAMPING',
    'CHANGE FRICTION', 'DEPVAR', 'USER DEFINED FIELD',
})


def inspect_inp(path):
    path=Path(path)
    if not path.is_file() or path.suffix.lower()!='.inp' or not path.stat().st_size:
        raise InpError('INP must be a nonempty regular file')
    interesting={'STEP','END STEP','DYNAMIC','AMPLITUDE','BOUNDARY','CLOAD',
                 'VARIABLE MASS SCALING','FIXED MASS SCALING','OUTPUT','NODE OUTPUT','ELEMENT OUTPUT',
                 'RIGID BODY','INCLUDE','SURFACE INTERACTION','COHESIVE BEHAVIOR',
                 'DAMAGE INITIATION','DAMAGE EVOLUTION','CONTACT PROPERTY ASSIGNMENT'}
    counts=Counter();types=Counter();blocks=[];sets=set();surfaces=set()
    current_si=None
    with path.open('rb') as stream:
        before=hashlib.file_digest(stream,'sha256').hexdigest()
        with mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
            matches=list(islice(re.finditer(rb'^[ \t]*\*(?!\*)([^\r\n]*)',data,re.M),100001))
            if len(matches)>100000:raise InpError('INP keyword count exceeds inspection budget')
            for index,match in enumerate(matches):
                keyword,attrs=header(text(match.group(1)))
                counts[keyword]+=1
                if keyword=='ELEMENT':types[attrs.get('TYPE','unknown').upper()]+=1
                if keyword=='NSET' and attrs.get('NSET'):sets.add(attrs['NSET'].casefold())
                if keyword=='SURFACE' and attrs.get('NAME'):surfaces.add(attrs['NAME'].casefold())
                if keyword=='SURFACE INTERACTION':
                    current_si=attribute(attrs,'NAME')
                elif keyword not in SURFACE_INTERACTION_SUBKEYWORDS:
                    current_si=None
                if keyword in interesting:
                    end=matches[index+1].start() if index+1<len(matches) else len(data)
                    entry={'keyword':keyword,'attributes':attrs,'rows':rows(data,match.end(),end)}
                    if keyword in SURFACE_INTERACTION_SUBKEYWORDS and current_si is not None:
                        entry['surface_interaction']=current_si
                    blocks.append(entry)
        stream.seek(0)
        after=hashlib.file_digest(stream,'sha256').hexdigest()
    if before!=after:raise InpError('INP changed while inspecting')
    return {'sha256':after,'keyword_counts':dict(counts),'element_block_types':dict(types),
            'nsets':sorted(sets),'surfaces':sorted(surfaces),'blocks':blocks,
            'scope':'case_parameters_only','solver_ready':False}


def _surface_matches_component(surface_name, component_name, *, allow_bare=False):
    surf=surface_name.casefold()
    comp=component_name.casefold()
    if allow_bare and surf==comp:
        return True
    base='csurf_'+comp
    if surf==base:
        return True
    return surf.startswith(base+'_') and surf[len(base)+1:].isdigit()


def _match_cohesive_assignment_pairs(actual_rows, expected_pairs, *, allow_bare=False):
    if len(actual_rows)!=len(expected_pairs):
        return False
    used=[False]*len(actual_rows)
    def backtrack(idx):
        if idx==len(expected_pairs):
            return True
        comp_a,comp_b=expected_pairs[idx]
        for row_idx,(surf_a,surf_b) in enumerate(actual_rows):
            if used[row_idx]:
                continue
            direct=(_surface_matches_component(surf_a,comp_a,allow_bare=allow_bare)
                    and _surface_matches_component(surf_b,comp_b,allow_bare=allow_bare))
            swapped=(_surface_matches_component(surf_a,comp_b,allow_bare=allow_bare)
                     and _surface_matches_component(surf_b,comp_a,allow_bare=allow_bare))
            if direct or swapped:
                used[row_idx]=True
                if backtrack(idx+1):
                    return True
                used[row_idx]=False
        return False
    return backtrack(0)


def _validate_cohesive(blocks, parameters, require, *, surfaces=None, cohesive_pairs=None):
    criterion=' '.join(str(parameters.get('cohesive_criterion','QUADS')).upper().split())
    mixed_mode=' '.join(str(parameters.get('cohesive_mixed_mode','BK')).upper().split())
    expected_strengths=(
        parameters.get('cohesive_normal_stress',50),
        parameters.get('cohesive_shear_stress_1',60),
        parameters.get('cohesive_shear_stress_2',60),
    )
    cohesive_sis=[b for b in blocks if b['keyword']=='SURFACE INTERACTION'
                  and attribute(b['attributes'],'NAME').casefold()=='cohesive']
    require(len(cohesive_sis)==1,'Exactly one COHESIVE surface interaction is required')
    cohesive_blocks=[b for b in blocks if b.get('surface_interaction','').casefold()=='cohesive']
    behaviors=[b for b in cohesive_blocks if b['keyword']=='COHESIVE BEHAVIOR']
    initiations=[b for b in cohesive_blocks if b['keyword']=='DAMAGE INITIATION']
    evolutions=[b for b in cohesive_blocks if b['keyword']=='DAMAGE EVOLUTION']
    require(len(behaviors)==1,'COHESIVE behavior definition is missing or duplicated')
    require(len(initiations)==1,'COHESIVE damage initiation definition is missing or duplicated')
    require(len(evolutions)==1,'COHESIVE damage evolution definition is missing or duplicated')
    if len(initiations)==1:
        init_attrs=initiations[0]['attributes']
        actual_criterion=' '.join(attribute(init_attrs,'CRITERION').upper().split())
        require(actual_criterion==criterion,'COHESIVE damage initiation CRITERION differs from the plan')
        init_rows=initiations[0]['rows']
        if len(init_rows)==1 and len(init_rows[0])>=3:
            actual_strengths=[number(init_rows[0][i]) for i in range(3)]
            require(all(same(a,e) for a,e in zip(actual_strengths,expected_strengths)),
                    'COHESIVE damage initiation stresses differ from the plan')
        else:
            require(False,'COHESIVE damage initiation data row is missing or invalid')
    result={'criterion':criterion,'mixed_mode':mixed_mode,'strengths':list(expected_strengths)}
    if len(evolutions)==1:
        evo_attrs=evolutions[0]['attributes']
        require(attribute(evo_attrs,'TYPE').upper()=='ENERGY',
                'COHESIVE damage evolution TYPE must be ENERGY')
        actual_mixed=' '.join(attribute(evo_attrs,'MIXED MODE BEHAVIOR').upper().split())
        evo_rows=evolutions[0]['rows']
        if mixed_mode=='NONE':
            require(not actual_mixed and 'MIXED MODE BEHAVIOR' not in evo_attrs and 'POWER' not in evo_attrs,
                    'COHESIVE mixed mode attributes must be absent when cohesive_mixed_mode is NONE')
            expected_energy=parameters.get('cohesive_fracture_energy',0.01)
            if len(evo_rows)==1 and len(evo_rows[0])>=1:
                require(same(number(evo_rows[0][0]),expected_energy),
                        'COHESIVE fracture energy differs from the plan')
            else:
                require(False,'COHESIVE fracture energy row is missing or invalid')
            result['fracture_energy']=expected_energy
        else:
            require(actual_mixed==mixed_mode,'COHESIVE MIXED MODE BEHAVIOR differs from the plan')
            expected_power=parameters.get('cohesive_power',2.0)
            require('POWER' in evo_attrs and expected_power is not None
                    and same(number(attribute(evo_attrs,'POWER')),expected_power),
                    'COHESIVE damage evolution POWER differs from the plan')
            expected_energies=(
                parameters.get('cohesive_normal_fracture_energy',0.1),
                parameters.get('cohesive_shear_fracture_energy_1',0.15),
                parameters.get('cohesive_shear_fracture_energy_2',0.15),
            )
            if (len(evo_rows)==1 and len(evo_rows[0])>=3
                    and all(v is not None for v in expected_energies)):
                actual_energies=[number(evo_rows[0][i]) for i in range(3)]
                require(all(same(a,e) for a,e in zip(actual_energies,expected_energies)),
                        'COHESIVE mixed-mode fracture energies differ from the plan')
            else:
                require(False,'COHESIVE mixed-mode fracture energy row is missing or invalid')
            result['power']=expected_power
            result['fracture_energies']=list(expected_energies)
    assignments=[b for b in blocks if b['keyword']=='CONTACT PROPERTY ASSIGNMENT']
    if cohesive_pairs is not None:
        require(len(assignments)==1,'Exactly one CONTACT PROPERTY ASSIGNMENT block is required')
        if len(assignments)==1:
            rows_data=assignments[0]['rows']
            global_friction=[r for r in rows_data if len(r)>=3 and not r[0] and not r[1]
                             and r[2].casefold()=='friction_001']
            require(len(global_friction)==1,'Global Friction_001 assignment row is missing or duplicated')
            cohesive_rows=[(r[0],r[1]) for r in rows_data if len(r)>=3 and r[2].casefold()=='cohesive']
            require(len(cohesive_rows)==len(cohesive_pairs),
                    'COHESIVE contact property assignment pair count differs from the plan')
            require(all(s1 and s2 and s1.casefold()!=s2.casefold() for s1,s2 in cohesive_rows),
                    'COHESIVE contact property assignment row has missing or identical surfaces')
            if surfaces is not None:
                surf_set={s.casefold() for s in surfaces}
                require(all(s1.casefold() in surf_set and s2.casefold() in surf_set for s1,s2 in cohesive_rows),
                        'COHESIVE contact property assignment references undefined SURFACE')
            all_surfs=[s.casefold() for pair in cohesive_rows for s in pair]
            require(len(all_surfs)==len(set(all_surfs)),
                    'COHESIVE contact property assignment reuses a surface across pairs')
            require(_match_cohesive_assignment_pairs(
                cohesive_rows,cohesive_pairs,allow_bare=(len(cohesive_pairs)==1)
            ),'COHESIVE contact property assignment pairs differ from the plan')
            result['pair_count']=len(cohesive_rows)
            result['pairs']=[[s1,s2] for s1,s2 in cohesive_rows]
    elif len(assignments)==1:
        cohesive_rows=[(r[0],r[1]) for r in assignments[0]['rows'] if len(r)>=3 and r[2].casefold()=='cohesive']
        result['pair_count']=len(cohesive_rows)
        result['pairs']=[[s1,s2] for s1,s2 in cohesive_rows]
    return result


def validate_export(path, parameters, direction, *, cohesive_pairs=None):
    summary=inspect_inp(path);blocks=summary['blocks'];counts=summary['keyword_counts']
    errors=[]
    def require(condition,message):
        if not condition:errors.append(message)
    select=lambda key:[b for b in blocks if b['keyword']==key]
    require(counts.get('STEP')==1 and counts.get('END STEP')==1,'Exactly one complete analysis step is required')
    require(not counts.get('INCLUDE'),'Unresolved INCLUDE dependencies need explicit inspection')
    require(not counts.get('PART') and not counts.get('INSTANCE'),'Assembly-scoped INP needs a dedicated parameter validator')
    steps=select('STEP');dynamics=select('DYNAMIC')
    require(bool(steps) and attribute(steps[0]['attributes'],'NLGEOM').upper()=='YES','NLGEOM must match the case')
    require(len(dynamics)==1 and 'EXPLICIT' in dynamics[0]['attributes'] and dynamics[0]['attributes']['EXPLICIT'] is None,'Explicit analysis is required')
    time=parameters['calculation_time']
    if dynamics and dynamics[0]['rows']:
        row=dynamics[0]['rows'][0]
        require(len(row)>1 and same(number(row[1]),time),'Analysis duration differs from the plan')
    else:require(False,'Analysis duration is missing')
    roles={}
    for block in select('RIGID BODY'):
        attrs=block['attributes'];elset=attribute(attrs,'ELSET').casefold()
        if elset in {'loadrod','supportrod'}:
            if elset in roles:errors.append('Ambiguous rod reference identity')
            roles[elset]=attribute(attrs,'REF NODE').casefold()
    load=roles.get('loadrod','');support=roles.get('supportrod','')
    require(bool(load) and bool(support) and load!=support,'Both distinct rigid rod references are required')
    require(load in summary['nsets'] and support in summary['nsets'],'Named reference sets are missing')
    dofs={};loading=[]
    for block in select('BOUNDARY'):
        for row in block['rows']:
            if not row or row[0].casefold() not in {load,support}:continue
            if len(row)<4:raise InpError('Incomplete reference boundary row')
            start=number(row[1]);end=number(row[2]) if row[2] else start
            if start!=int(start) or end!=int(end) or not 1<=start<=end<=6:raise InpError('Invalid boundary DOF range')
            value=number(row[3])
            for dof in range(int(start),int(end)+1):
                key=(row[0].casefold(),dof)
                if key in dofs:errors.append('Duplicate reference boundary DOF')
                dofs[key]=value
                if row[0].casefold()==load and dof==3:loading.append((value,block['attributes']))
    require(all((support,dof) in dofs and same(dofs[(support,dof)],0) for dof in range(1,7)),'Support reference must constrain all six DOFs')
    require(all((load,dof) in dofs and same(dofs[(load,dof)],0) for dof in (1,2,4,5,6)),'Non-loading rod DOFs must be constrained')
    expected=(-1 if direction=='FRONT' else 1)*parameters['load_value']
    require(direction in {'FRONT','BACK'},'Unknown direction')
    if parameters['load_type']=='加载力':
        require((load,3) not in dofs,'Force-controlled loading DOF must not be fixed')
        loading=[]
        for block in select('CLOAD'):
            for row in block['rows']:
                if len(row)>=3 and row[0].casefold()==load and same(number(row[1]),3):loading.append((number(row[2]),block['attributes']))
    require(len(loading)==1 and same(loading[0][0],expected),'Loading magnitude/sign differs from the plan')
    amplitude=attribute(loading[0][1],'AMPLITUDE').casefold() if loading else ''
    curves=[b for b in select('AMPLITUDE') if attribute(b['attributes'],'NAME').casefold()==amplitude]
    require(len(curves)==1 and attribute(curves[0]['attributes'],'DEFINITION').upper()=='SMOOTH STEP','Loading amplitude must be a unique SMOOTH STEP')
    if curves:
        values=[number(value) for row in curves[0]['rows'] for value in row if value]
        require(len(values)>=4 and len(values)%2==0 and same(values[0],0) and same(values[1],0)
                and same(values[-2],time) and same(values[-1],1),'Amplitude endpoints differ from the plan')
        require(len(values)%2==0 and all(a<b for a,b in zip(values[::2],values[2::2]))
                and all(0<=a<=b<=1 for a,b in zip(values[1::2],values[3::2])),'Amplitude timing/shape is inconsistent')
    mass=select('VARIABLE MASS SCALING')
    require(len(mass)==1 and not counts.get('FIXED MASS SCALING'),'Variable mass scaling definition is inconsistent')
    if mass:
        attrs=mass[0]['attributes']
        require(same(number(attrs.get('DT','')),parameters['mass_scale']),'Mass scaling DT differs from the plan')
        require(attribute(attrs,'TYPE').upper()=='BELOW MIN','Mass scaling TYPE is inconsistent')
        require(same(number(attrs.get('FREQUENCY','')),parameters.get('mass_scaling_frequency',1)),'Mass scaling FREQUENCY differs from the plan')
    context=None;history=set();field=set();history_interval=None
    for block in blocks:
        if block['keyword']=='OUTPUT':context=block['attributes']
        elif block['keyword'] in {'NODE OUTPUT','ELEMENT OUTPUT'} and context:
            variables={value.upper() for row in block['rows'] for value in row if value}
            if 'HISTORY' in context and block['keyword']=='NODE OUTPUT' and attribute(block['attributes'],'NSET').casefold()==load:
                history.update(variables);history_interval=context.get('TIME INTERVAL')
            elif 'FIELD' in context:
                field.update(variables)
                require(same(number(context.get('TIME INTERVAL','')),parameters['output_field_interval']),'Field sampling interval differs from the plan')
    require(('U3' in history or 'U' in history) and ('RF3' in history or 'RF' in history),'Reference displacement/reaction history is missing')
    require(history_interval is not None and same(number(history_interval),parameters['output_history_interval']),'History interval differs from the plan')
    if parameters.get('output_stress_strain', True):
        require({'U','S','LE','PEEQ'}<=field,'Required field output variables are missing')
    else:
        require({'U','PEEQ'}<=field,'Required field output variables are missing')
        require(not ({'S','LE'}&field),'Stress/strain field outputs must be absent when output_stress_strain is false')
    cohesive=_validate_cohesive(blocks,parameters,require,surfaces=summary['surfaces'],cohesive_pairs=cohesive_pairs)
    if errors:raise InpError('; '.join(dict.fromkeys(errors)))
    return {'status':'passed','scope':summary['scope'],'solver_ready':False,'sha256':summary['sha256'],
            'direction':direction,'loading_value':expected,'reference_sets':{'load':load,'support':support},
            'cohesive':cohesive}

