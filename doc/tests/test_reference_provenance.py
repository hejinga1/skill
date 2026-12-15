"""Reference provenance checks use small synthetic INPs, never production writes."""
import unittest
import copy
import json
from pathlib import Path
import test_check_modeling_knowledge as optimization


class ReferenceChecks(unittest.TestCase):
    setUp = optimization.OptimizationChecks.setUp
    tearDown = optimization.OptimizationChecks.tearDown
    run_checker = optimization.OptimizationChecks.run_checker
    assert_rejected = optimization.OptimizationChecks.assert_rejected

    def test_wrong_reference_directory_is_rejected(self):
        self.data['sources']['reference_inps']['path'] = '.'
        self.assert_rejected(self.data, 'reference_inps')

    def test_wrong_reference_count_is_rejected(self):
        self.data['sources']['reference_inps']['file_count'] = 999
        self.assert_rejected(self.data, 'reference_inps')
    def save_manifest(self):
        self.manifest_path.write_text(json.dumps(self.manifest), encoding='utf-8')

    def test_missing_reference_file_is_rejected(self):
        (Path(self.temp.name) / 'model.inp').unlink()
        self.assert_rejected(self.data, 'needs_review')

    def test_file_size_and_sha_are_rejected(self):
        for key, value in (('bytes', 1), ('sha256', '0' * 64)):
            manifest = copy.deepcopy(self.manifest)
            manifest['files'][0][key] = value
            self.manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
            self.assert_rejected(self.data, 'needs_review')

    def test_same_size_content_change_is_rejected_without_refresh(self):
        path = Path(self.temp.name) / 'model.inp'
        before = self.manifest_path.read_bytes()
        raw = path.read_bytes(); changed = raw.replace(b'0.1,', b'0.2,')
        self.assertEqual(len(raw), len(changed)); self.assertNotEqual(raw, changed)
        path.write_bytes(changed)
        self.assert_rejected(self.data, 'SHA differs')
        self.assertEqual(self.manifest_path.read_bytes(), before)

    def test_evidence_location_object_and_digest_are_rejected(self):
        for field, value in (('offset', 1), ('keyword', 'NO_SUCH_KEYWORD'),
                             ('owner', {'kind': 'material', 'name': 'wrong'}), ('block_sha256', '0' * 64)):
            manifest = copy.deepcopy(self.manifest)
            manifest['evidence'][0][field] = value
            self.manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
            self.assert_rejected(self.data, 'needs_review')

    def test_surface_pair_reference_change_is_rejected(self):
        record = next(item for item in self.manifest['evidence'] if item['keyword'] == 'TIE')
        record['references'] = [['wrong', 'wrong']]
        self.save_manifest()
        self.assert_rejected(self.data, 'referenced surfaces/law differ')

    def test_knowledge_binding_swap_is_rejected(self):
        self.data['reference_bindings']['operations.tie'] = ['evidence_01']
        self.assert_rejected(self.data, 'operations.tie')

    def test_affected_knowledge_is_specific_and_readonly(self):
        record = next(item for item in self.manifest['evidence'] if item['keyword'] == 'TIE')
        record['block_sha256'] = '0' * 64
        before = copy.deepcopy(self.data)
        with self.assertRaises(self.provenance['ReferenceValidationError']) as caught:
            self.provenance['verify_reference'](self.data, self.manifest)
        self.assertEqual(caught.exception.affected_knowledge,
                         ['operations.tie', 'parameter_families.tie_pair'])
        self.assertEqual(self.data, before)

    def test_new_task_file_outside_reference_collection_is_not_constrained(self):
        path = Path(self.temp.name).parent / (Path(self.temp.name).name + '-new-task.inp')
        path.write_text('*HEADING\nnew unrelated task\n', encoding='utf-8')
        self.addCleanup(path.unlink)
        result = self.provenance['verify_reference'](self.data, self.manifest)
        self.assertEqual(result['status'], 'reference_verified')
        self.assertFalse(result['execution_allowed'])


if __name__ == '__main__':
    unittest.main()
