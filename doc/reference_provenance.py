"""Read-only reference snapshots; provenance evidence is not execution approval."""
import hashlib
from itertools import islice
import json
import mmap
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent


class ReferenceValidationError(ValueError):
    def __init__(self, issues, affected):
        self.issues = issues
        self.affected_knowledge = sorted(affected)
        super().__init__('reference_inps: needs_review; affected=' + ','.join(self.affected_knowledge)
                         + '; ' + '; '.join(issues))


def _header(raw):
    try: value = raw.decode('utf-8-sig')
    except UnicodeDecodeError: value = raw.decode('gb18030')
    parts = [part.strip().strip('"') for part in re.split(r',(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)', value)]
    attrs = {}
    for part in parts[1:]:
        key, sep, val = part.partition('=')
        key = ' '.join(key.upper().split())
        if key:
            if key in attrs: raise ValueError('duplicate keyword attribute')
            attrs[key] = val.strip().strip('"') if sep else None
    return ' '.join(parts[0].upper().split()), attrs


def _blocks(data):
    matches = list(islice(re.finditer(rb'^[ \t]*\*(?!\*)([^\r\n]*)', data, re.M), 100001))
    if len(matches) > 100000: raise ValueError('keyword budget exceeded')
    context = None
    material_children = {'DENSITY', 'ELASTIC', 'PLASTIC', 'DAMAGE INITIATION', 'DAMAGE EVOLUTION'}
    interaction_children = {'COHESIVE BEHAVIOR', 'FRICTION', 'SURFACE BEHAVIOR', 'DAMAGE INITIATION', 'DAMAGE EVOLUTION'}
    for index, match in enumerate(matches):
        if len(match.group(1)) > 65536: raise ValueError('keyword header budget exceeded')
        keyword, attrs = _header(match.group(1))
        if keyword == 'MATERIAL': context = {'kind': 'material', 'name': attrs.get('NAME', '')}
        elif keyword == 'SURFACE INTERACTION': context = {'kind': 'interaction', 'name': attrs.get('NAME', '')}
        elif context and keyword not in (material_children if context['kind'] == 'material' else interaction_children): context = None
        owner = context
        for key, kind, field in [('TIE', 'connection', 'NAME'), ('RIGID BODY', 'rigid_body', 'ELSET'),
                                 ('SOLID SECTION', 'section', 'ELSET'), ('ELEMENT', 'element_region', 'ELSET'),
                                 ('AMPLITUDE', 'amplitude', 'NAME'), ('STEP', 'step', 'NAME')]:
            if keyword == key: owner = {'kind': kind, 'name': attrs.get(field, '')}
        end = matches[index + 1].start() if index + 1 < len(matches) else len(data)
        yield {'offset': match.start(), 'length': end - match.start(), 'keyword': keyword,
               'attributes': attrs, 'owner': owner}, end


# Evidence for an observation, not a claim that case values are universally correct.
TOPICS = {
    'ELEMENT': ['operations.mesh', 'parameter_families.mesh_policy'],
    'SOLID SECTION': ['operations.scope', 'operations.material'],
    'DENSITY': ['parameter_families.density', 'operations.material'],
    'ELASTIC': ['parameter_families.elastic'], 'PLASTIC': ['parameter_families.plastic'],
    'TIE': ['operations.tie', 'parameter_families.tie_pair'],
    'RIGID BODY': ['operations.rigid', 'parameter_families.rigid_reference'],
    'COHESIVE BEHAVIOR': ['operations.cohesive', 'parameter_families.cohesive_law'],
    'FRICTION': ['operations.contact', 'parameter_families.contact_law'],
    'CONTACT PROPERTY ASSIGNMENT': ['operations.contact', 'parameter_families.contact_law', 'parameter_families.cohesive_law'],
    'AMPLITUDE': ['operations.loading', 'parameter_families.loading_control'],
    'VARIABLE MASS SCALING': ['operations.analysis', 'parameter_families.mass_scaling'],
    'DYNAMIC': ['operations.analysis', 'parameter_families.analysis_form'],
    'OUTPUT': ['operations.output', 'parameter_families.sampling'],
    'NODE OUTPUT': ['operations.output', 'parameter_families.output_selection'],
}


def _data_references(data, block):
    if block['keyword'] not in {'TIE', 'CONTACT PROPERTY ASSIGNMENT'}: return []
    start = data.find(b'\n', block['offset'], block['offset'] + block['length']) + 1
    raw = data[start:block['offset'] + block['length']]
    result = []
    for line in raw.splitlines()[:8]:
        if len(line) > 65536: raise ValueError('reference row budget exceeded')
        value = line.decode('utf-8-sig').strip()
        if value and not value.startswith('**'): result.append([part.strip() for part in value.split(',')])
    return result


def build_manifest(source_root, selected_files=None):
    """Explicit capture returns data only; never updates the catalog or input files."""
    source_root = Path(source_root).resolve()
    paths = sorted(source_root.glob('*.inp'))
    selected = set(selected_files if selected_files is not None else [p.name for p in paths])
    files, evidence, seen = [], [], set()
    for index, path in enumerate(paths, 1):
        file_id = f'inp_{index:02d}'
        with path.open('rb') as stream:
            before = hashlib.file_digest(stream, 'sha256').hexdigest()
            if path.name in selected:
                with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                    for block, end in _blocks(data):
                        key = block['keyword']; refs = TOPICS.get(key, [])
                        if key in {'DAMAGE INITIATION', 'DAMAGE EVOLUTION'} and block['owner']:
                            refs = (['operations.bulk_damage', 'parameter_families.ductile_damage']
                                    if block['owner']['kind'] == 'material' else ['operations.cohesive', 'parameter_families.cohesive_law'])
                        topic = (key, (block['owner'] or {}).get('kind'))
                        if key in {'OUTPUT', 'NODE OUTPUT'}:
                            topic += ('history' if 'HISTORY' in block['attributes'] or block['attributes'].get('NSET') else 'field',)
                        if key in {'TIE', 'CONTACT PROPERTY ASSIGNMENT'}: topic += (file_id,)
                        if not refs or topic in seen: continue
                        seen.add(topic)
                        block.update(id=f'evidence_{len(evidence)+1:02d}', file_id=file_id,
                                     block_sha256=hashlib.sha256(data[block['offset']:end]).hexdigest(),
                                     references=_data_references(data, block), knowledge_refs=refs)
                        evidence.append(block)
            stream.seek(0)
            if hashlib.file_digest(stream, 'sha256').hexdigest() != before: raise ValueError('reference changed during capture')
            files.append({'id': file_id, 'path': path.name, 'bytes': path.stat().st_size, 'sha256': before})
    return {'schema_version': '1.0-reference', 'source_root': str(source_root), 'files': files,
            'evidence': evidence, 'status': 'captured_reference_not_solver_validation'}


def verify_reference(data, manifest, base=ROOT):
    issues, affected = [], set()
    collection = 'sources.reference_inps.collection'
    def fail(reason, refs=()):
        issues.append(reason); affected.update(refs or [collection])
    source = data['sources']['reference_inps']
    root = (base / source['path']).resolve()
    if manifest.get('schema_version') != '1.0-reference': fail('unsupported manifest schema')
    if root != (base / manifest['source_root']).resolve(): fail('reference directory identity differs')
    files, evidence = manifest['files'], manifest['evidence']
    if type(source['file_count']) is not int or source['file_count'] != len(files): fail('file_count differs from captured manifest')
    by_file = {item['id']: item for item in files}
    by_evidence = {item['id']: item for item in evidence}
    if not files or len(by_file) != len(files): fail('empty files or duplicate file IDs')
    if not evidence or len(by_evidence) != len(evidence): fail('empty evidence or duplicate evidence IDs')
    names = [item['path'] for item in files]
    if len(set(names)) != len(names) or any(Path(name).name != name or '/' in name or '\\' in name or name in {'.', '..'} for name in names):
        fail('invalid or duplicate relative file identities')
    if not root.is_dir(): fail('reference directory missing')
    elif {p.name for p in root.glob('*.inp')} != set(names):
        missing = set(names) - {p.name for p in root.glob('*.inp')}
        refs = {ref for record in evidence if by_file.get(record['file_id'], {}).get('path') in missing
                for ref in record['knowledge_refs']} | {collection}
        fail('reference file set/count changed', refs)
    entries = {group + '.' + row['id']: row for group in ('operations', 'parameter_families') for row in data[group]}
    reverse = {key: set() for key in entries}
    for item in evidence:
        refs = item['knowledge_refs']
        safe_refs = set(refs) & entries.keys() if isinstance(refs, list) else set()
        if type(item.get('offset')) is not int or type(item.get('length')) is not int or item['offset'] < 0 or item['length'] <= 0:
            fail('invalid evidence byte location', safe_refs); continue
        expected_refs = TOPICS.get(item['keyword'], [])
        if item['keyword'] in {'DAMAGE INITIATION', 'DAMAGE EVOLUTION'} and item['owner']:
            expected_refs = (['operations.bulk_damage', 'parameter_families.ductile_damage']
                             if item['owner']['kind'] == 'material' else ['operations.cohesive', 'parameter_families.cohesive_law'])
        if not isinstance(refs, list) or set(refs) != set(expected_refs):
            fail('evidence keyword does not support declared knowledge', safe_refs); continue
        if item['file_id'] not in by_file or not refs or not set(refs) <= entries.keys():
            fail('evidence has missing file or unknown knowledge reference'); continue
        for ref in refs:
            if 'reference_inps' not in entries[ref]['sources']: fail('evidence points to non-reference knowledge', [ref])
            reverse[ref].add(item['id'])
    bindings = data.get('reference_bindings', {})
    if not isinstance(bindings, dict) or not set(bindings) <= entries.keys():
        fail('invalid knowledge evidence binding table')
        bindings = {}
    for key, row in entries.items():
        if set(bindings.get(key, [])) != reverse[key]: fail('knowledge/evidence binding differs: ' + key, [key])
    if issues: raise ReferenceValidationError(issues, affected)
    for item in files:
        file_id = item['id']; path = root / item['path']
        records = [record for record in evidence if record['file_id'] == file_id]
        refs = {ref for record in records for ref in record['knowledge_refs']} | {collection}
        if not path.is_file() or path.is_symlink(): fail(file_id + ': missing/unsafe file', refs); continue
        if type(item['bytes']) is not int or item['bytes'] <= 0 or path.stat().st_size != item['bytes']:
            fail(file_id + ': byte size differs', refs); continue
        if not isinstance(item['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', item['sha256']):
            fail(file_id + ': invalid file SHA', refs); continue
        with path.open('rb') as stream:
            before = hashlib.file_digest(stream, 'sha256').hexdigest()
            if before != item['sha256']: fail(file_id + ': SHA differs', refs); continue
            if records:
                with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as raw:
                    blocks = {block['offset']: block for block, _ in _blocks(raw)}
                    for record in records:
                        block = blocks.get(record['offset'])
                        if not block or any(record[key] != block[key] for key in ('length', 'keyword', 'attributes', 'owner')):
                            fail(record['id'] + ': keyword location/object differs', record['knowledge_refs']); continue
                        end = block['offset'] + block['length']
                        if hashlib.sha256(raw[block['offset']:end]).hexdigest() != record['block_sha256']:
                            fail(record['id'] + ': block SHA differs', record['knowledge_refs'])
                        if _data_references(raw, block) != record['references']:
                            fail(record['id'] + ': referenced surfaces/law differ', record['knowledge_refs'])
            stream.seek(0)
            if hashlib.file_digest(stream, 'sha256').hexdigest() != before: fail(file_id + ': changed during inspection', refs)
    if issues: raise ReferenceValidationError(issues, affected)
    return {'status': 'reference_verified', 'files': len(files), 'evidence': len(evidence),
            'execution_allowed': False, 'solver_ready': False}

