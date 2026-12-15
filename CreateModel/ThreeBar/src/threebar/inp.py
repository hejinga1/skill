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


def inspect_inp(path):
    path=Path(path)
    if not path.is_file() or path.suffix.lower()!='.inp' or not path.stat().st_size:
        raise InpError('INP must be a nonempty regular file')
    interesting={'STEP','END STEP','DYNAMIC','AMPLITUDE','BOUNDARY','CLOAD',
                 'VARIABLE MASS SCALING','FIXED MASS SCALING','OUTPUT','NODE OUTPUT','ELEMENT OUTPUT','RIGID BODY','INCLUDE'}
    counts=Counter();types=Counter();blocks=[];sets=set()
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
                if keyword in interesting:
                    end=matches[index+1].start() if index+1<len(matches) else len(data)
                    blocks.append({'keyword':keyword,'attributes':attrs,'rows':rows(data,match.end(),end)})
        stream.seek(0)
        after=hashlib.file_digest(stream,'sha256').hexdigest()
    if before!=after:raise InpError('INP changed while inspecting')
    return {'sha256':after,'keyword_counts':dict(counts),'element_block_types':dict(types),
            'nsets':sorted(sets),'blocks':blocks,'scope':'case_parameters_only','solver_ready':False}


def validate_export(path, parameters, direction):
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
    require({'U','S','LE','PEEQ'}<=field,'Required field output variables are missing')
    if errors:raise InpError('; '.join(dict.fromkeys(errors)))
    return {'status':'passed','scope':summary['scope'],'solver_ready':False,'sha256':summary['sha256'],
            'direction':direction,'loading_value':expected,'reference_sets':{'load':load,'support':support}}

