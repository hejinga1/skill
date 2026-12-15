"""Read-only consistency checks for the internal modeling knowledge, not CAE validation."""
import ast
import json
from pathlib import Path
import re
import sys
import tomllib
import runpy


ROOT = Path(__file__).resolve().parent
SUPPORTED_THREEBAR_VERSIONS = {'0.3.3'}
LOAD_DIMENSION = {'selector': 'load_type', 'cases': {'加载位移': 'length', '加载力': 'force'}}

# Reviewed semantic contracts, independent of the editable knowledge catalog.
FAMILY_CONTRACTS = {
    'units_frame': ('model', 'consistent_units_and_coordinate_frame'),
    'mesh_policy': ('component_or_region', 'length_and_element_formulation'),
    'density': ('material.<id>', 'mass/length^3'),
    'elastic': ('material.<id>', 'stress_and_dimensionless'),
    'plastic': ('material.<id>', 'stress_plastic_strain_and_optional_inverse_time'),
    'ductile_damage': ('material.<id>.damage', 'strain_triaxiality_inverse_time_and_evolution_definition'),
    'tie_pair': ('connection.<id>', 'surface_identity_length_and_boolean'),
    'cohesive_law': ('interaction.<id>', 'surface_traction_separation_stiffness_stress_energy_per_area'),
    'contact_law': ('contact.<id>', 'surface_domain_dimensionless_friction_and_normal_behavior'),
    'rigid_reference': ('rigid_body.<id>', 'entity_scope_position_mass_inertia_and_dof'),
    'fixture_placement': ('fixture.<id>', 'length_position_and_coordinate_frame'),
    'loading_control': ('load.<id>', 'force_or_length_dof_and_time_curve'),
    'analysis_form': ('step.<id>', 'time_and_solver_formulation'),
    'mass_scaling': ('step.<id>.mass_scaling', 'target_time_increment_increment_count_and_region'),
    'output_selection': ('output.<id>', 'field_or_history_entity_variable_component_and_step'),
    'sampling': ('output.<id>', 'time_interval_or_interval_count'),
}
# name -> family, canonical Tcl binding, object scope, physical dimension/rule.
PUBLIC_CONTRACTS = {
    'rod_mode': ('fixture_placement', 'ThreeRodBendStep1::RodMode', 'fixture_layout', 'categorical'),
    'rod_distance': ('fixture_placement', 'ThreeRodBendStep1::RodDistance', 'fixture_layout', 'length'),
    'rod_diameter': ('fixture_placement', 'ThreeRodBendStep1::RodDiameter', 'fixture.<id>', 'length'),
    'load_type': ('loading_control', 'ThreeRodBendStep1::LoadType', 'load.<id>', 'categorical'),
    'load_value': ('loading_control', 'ThreeRodBendStep1::LoadValue', 'load.<id>', LOAD_DIMENSION),
    'calculation_time': ('analysis_form', 'ThreeRodBendStep1::CalculationTime', 'step.<id>', 'time'),
    'mass_scale': ('mass_scaling', 'ThreeRodBendStep1::MassScale', 'step.<id>.mass_scaling', 'time'),
    'mass_scaling_frequency': ('mass_scaling', 'ThreeRodBend::MassFrequence', 'step.<id>.mass_scaling', 'increment_count'),
    'output_field_interval': ('sampling', 'ThreeRodBendStep1::OutputSInterval/OutputUInterval/OutputMIDInterval/OutputCOHESIVEInterval', 'output.<id>', 'time'),
    'output_history_interval': ('sampling', 'ThreeRodBendStep1::OutputHistoryInterval', 'output.<id>', 'time'),
}


class KnowledgeValidationError(ValueError):
    """A knowledge consistency rule failed."""


def require(condition, field, reason):
    if not condition:
        raise KnowledgeValidationError(f'{field}: {reason}')


def resolve_dimension(name, values):
    require(name in PUBLIC_CONTRACTS, 'public_parameters', 'unknown parameter')
    dimension = PUBLIC_CONTRACTS[name][3]
    if isinstance(dimension, dict):
        selector = dimension['selector']
        choice = values.get(selector)
        require(isinstance(choice, str) and choice in dimension['cases'],
                f'public_parameters.{name}.dimension', f'invalid or missing {selector}')
        return dimension['cases'][choice]
    return dimension


def _literal_assignment(tree, name):
    return next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == name for target in node.targets))


def _binding_targets(binding):
    parts = binding.split('/')
    namespace = parts[0].rsplit('::', 1)[0]
    return [part if '::' in part else namespace + '::' + part for part in parts]


def check_parameter_semantics(data, families, defaults):
    require(data.get('schema_version') == '1.2-knowledge', 'schema_version', 'unsupported knowledge contract')
    require(families.keys() == FAMILY_CONTRACTS.keys(), 'parameter_families.id', 'unknown or missing family')
    for name, (scope, dimensions) in FAMILY_CONTRACTS.items():
        require(families[name].get('scope') == scope, f'parameter_families.{name}.scope', 'incorrect object scope')
        require(families[name].get('dimensions') == dimensions,
                f'parameter_families.{name}.dimensions', 'incorrect physical dimension contract')
    workflow_path = ROOT / data['sources']['workflow']['path']
    metadata = tomllib.loads((workflow_path.parents[2] / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    version_tree = ast.parse((workflow_path.parent / '__init__.py').read_text(encoding='utf-8'))
    module_version = _literal_assignment(version_tree, '__version__')
    batch = (ROOT / data['sources']['batch']['path']).read_text(encoding='utf-8')
    body = re.search(r'^proc ::Batch::ApplyCaseParams \{\} \{\r?\n(.*?)^\}', batch, re.M | re.S)
    require(body is not None, 'sources.batch.ApplyCaseParams', 'unsupported or missing parameter forwarding')
    assignments = re.findall(r'^[ \t]*set[ \t]+::([\w:]+)[ \t]+\[::Batch::Get[ \t]+([a-z_]+)[ \t]+"[^"\r\n]*"\][ \t]*$', body.group(1), re.M)
    forwarded = {}
    for target, name in assignments:
        forwarded.setdefault(name, []).append(target)
    require(defaults.keys() == PUBLIC_CONTRACTS.keys(), 'sources.workflow.DEFAULT_PARAMETERS', 'unsupported parameter set')
    require(forwarded.keys() == PUBLIC_CONTRACTS.keys(), 'sources.batch.ApplyCaseParams', 'forwarded parameter set differs')
    for name, (_, binding, _, _) in PUBLIC_CONTRACTS.items():
        require(sorted(forwarded[name]) == sorted(_binding_targets(binding)),
                f'sources.batch.{name}.binding', 'actual Tcl forwarding differs from reviewed contract')
    for profile in data['scenario_profiles']:
        require(profile.get('id') == 'three_point_bending', 'scenario_profiles.id', 'unsupported scenario contract')
        backend = profile['backend']
        require(backend.get('name') == 'threebar' and backend.get('entry') == 'execute_case',
                'scenario_profiles.backend', 'unsupported backend or entry')
        version = backend.get('version')
        require(isinstance(version, str) and version in SUPPORTED_THREEBAR_VERSIONS,
                'scenario_profiles.backend.version', 'version has no reviewed semantic contract')
        require(metadata.get('name') == 'threebar-assistant' and version == metadata.get('version') == module_version,
                'scenario_profiles.backend.version', 'declared, package and module versions differ')
        params = profile['public_parameters']
        require(params.keys() == PUBLIC_CONTRACTS.keys(), 'scenario_profiles.public_parameters', 'unknown or missing parameter')
        values = {name: row['default'] for name, row in params.items()}
        for name, (family, binding, scope, dimension) in PUBLIC_CONTRACTS.items():
            row = params[name]
            for field, expected in (('family', family), ('binding', binding), ('scope', scope), ('dimension', dimension)):
                require(row.get(field) == expected, f'public_parameters.{name}.{field}', 'differs from reviewed semantic contract')
            require(type(row['default']) is type(defaults[name]), f'public_parameters.{name}.default', 'default type differs from source')
            resolve_dimension(name, values)


def check(data):
    require(data['execution_allowed'] is False, 'execution_allowed', 'must be false')
    require(data['learning_policy']['learn_methods_and_parameter_settings'] is True,
            'learning_policy.learn_methods_and_parameter_settings', 'must be true')
    require(data['learning_policy']['methods_may_transfer_between_scenarios'] is True,
            'learning_policy.methods_may_transfer_between_scenarios', 'must be true')
    require(data['learning_policy']['example_values_are_universal_defaults'] is False,
            'learning_policy.example_values_are_universal_defaults', 'must be false')
    require(data['learning_policy']['knowledge_is_tool_capability'] is False,
            'learning_policy.knowledge_is_tool_capability', 'must be false')
    require(data['learning_policy']['other_scenarios_validated'] is False,
            'learning_policy.other_scenarios_validated', 'must be false')
    sources = data['sources']
    for source_id, row in sources.items():
        if source_id != 'reference_inps':
            require((ROOT / row['path']).exists(), f'sources.{source_id}.path', 'source does not exist')
    families = {row['id']: row for row in data['parameter_families']}
    operations = {row['id']: row for row in data['operations']}
    require(len(families) == len(data['parameter_families']), 'parameter_families.id', 'duplicate ID')
    require(len(operations) == len(data['operations']), 'operations.id', 'duplicate ID')
    used = set()
    for row in [*families.values(), *operations.values()]:
        require(row['sources'] and set(row['sources']) <= sources.keys(),
                'parameter_families/operations.sources', 'empty or unknown source reference')
    for row in operations.values():
        require(row['independent_tool_available'] is False,
                'operations.independent_tool_available', 'must be false')
        require(set(row['parameters']) <= families.keys(), 'operations.parameters', 'unknown family')
        require(set(row['requires']) <= operations.keys(), 'operations.requires', 'unknown operation')
        require(row['id'] not in row['requires'], 'operations.requires', 'self dependency')
        used.update(row['parameters'])
    require(used == families.keys(), 'parameter_families', 'unlinked parameter family')
    def visit(key, ancestors):
        require(key not in ancestors, 'operations.requires', 'operation dependency cycle')
        for parent in operations[key]['requires']:
            visit(parent, ancestors | {key})
    for key in operations:
        visit(key, set())
    require(families['ductile_damage']['scope'] != families['cohesive_law']['scope'],
            'parameter_families.scope', 'bulk damage and cohesive law scopes must differ')
    require('solver_default_not_zero' in families['cohesive_law']['unknown_policy'],
            'cohesive_law.unknown_policy', 'implicit stiffness must not mean zero')
    tree = ast.parse((ROOT / sources['workflow']['path']).read_text(encoding='utf-8'))
    defaults = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == 'DEFAULT_PARAMETERS' for t in n.targets))
    check_parameter_semantics(data, families, defaults)
    for profile in data['scenario_profiles']:
        order = profile['suggested_operation_order']
        require(len(order) == len(set(order)) and set(order) <= operations.keys(),
                'scenario_profiles.suggested_operation_order', 'duplicate or unknown operation')
        for index, key in enumerate(order):
            require(set(operations[key]['requires']) <= set(order[:index]),
                    'scenario_profiles.suggested_operation_order', 'dependency missing or ordered too late')
        require(set(profile['optional_by_physics']) <= set(order),
                'scenario_profiles.optional_by_physics', 'operation absent from order')
        params = profile['public_parameters']
        require({key: row['default'] for key, row in params.items()} == defaults,
                'scenario_profiles.public_parameters', 'defaults differ from workflow.DEFAULT_PARAMETERS')
        require(all(row['family'] in families and row['binding'] for row in params.values()),
                'scenario_profiles.public_parameters', 'unknown family or empty binding')
        require(profile['coordinate_convention']['universal'] is False,
                'scenario_profiles.coordinate_convention.universal', 'must be false')
        require(profile['backend']['independent_primitive_api'] is False,
                'scenario_profiles.backend.independent_primitive_api', 'must be false')
        require(profile['export_validator']['general_scenario_validator'] is False,
                'scenario_profiles.export_validator.general_scenario_validator', 'must be false')
        require(profile['export_validator']['solver_ready'] is False,
                'scenario_profiles.export_validator.solver_ready', 'must be false')
        require((ROOT / profile['export_validator']['source']).is_file(),
                'scenario_profiles.export_validator.source', 'validator file does not exist')
    for candidate in data['cross_scenario_reuse_candidates']:
        require(set(candidate['operations']) <= operations.keys(),
                'cross_scenario_reuse_candidates.operations', 'unknown operation')
        require(candidate['execution_supported_by_this_catalog'] is False,
                'cross_scenario_reuse_candidates.execution_supported_by_this_catalog', 'must be false')
        require(candidate['additional_design_needed'],
                'cross_scenario_reuse_candidates.additional_design_needed', 'must not be empty')
    for name in data['guides']:
        path = ROOT / name
        text = path.read_text(encoding='utf-8')
        require(text.count('```') % 2 == 0, 'guides.code_fences', 'unclosed code fence')
        for link in re.findall(r'\]\(([^)]+)\)', text):
            target = link.split('#')[0]
            if target and '://' not in target:
                require((path.parent / target).is_file(), 'guides.links', 'linked file does not exist')
    try:
        provenance = runpy.run_path(str(ROOT / 'reference_provenance.py'))
        manifest_path = ROOT / sources['reference_inps']['manifest']
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        reference_result = provenance['verify_reference'](data, manifest)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        error = KnowledgeValidationError(str(exc) if hasattr(exc, 'affected_knowledge') else
                                        'reference_inps: needs_review; affected=sources.reference_inps.collection; manifest cannot be checked')
        error.affected_knowledge = getattr(exc, 'affected_knowledge', ['sources.reference_inps.collection'])
        raise error from exc
    print(f"PASS: {len(operations)} reusable operations, {len(families)} linked parameter families, "
          f"{len(defaults)} public parameter defaults; "
          f"{reference_result['files']} reference files/{reference_result['evidence']} evidence verified.")


def main():
    try:
        data = json.loads((ROOT / 'MODELING_KNOWLEDGE.json').read_text(encoding='utf-8'))
        check(data)
    except KnowledgeValidationError as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1
    except KeyError as exc:
        print(f'FAIL: missing required field {exc.args[0]!r}', file=sys.stderr)
        return 1
    except (TypeError, AttributeError, ValueError, OSError, SyntaxError, StopIteration, RecursionError) as exc:
        print(f'FAIL: knowledge input or referenced source cannot be checked ({type(exc).__name__})',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
