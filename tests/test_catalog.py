import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

from catalog import (  # noqa: E402
    EQUIPMENT, MUSCLES, TRACKING, build_id_map, build_payload, json_bytes,
    read_inputs, read_json, unique_object, validate_inputs, validate_pinned_source,
)
from media import inspect_media, review_status, source_path  # noqa: E402


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = read_inputs(ROOT)
        cls.media = inspect_media(ROOT, cls.inputs['raw']['exercises'], cls.inputs['source']['sha256'])

    def test_input_coverage_and_pinned_originals(self):
        self.assertEqual(validate_inputs(self.inputs), [])
        validate_pinned_source(ROOT, self.inputs['source'])
        self.assertEqual(len(self.inputs['decisions']['exercises']), 415)
        self.assertEqual(len(self.inputs['decisions']['variants']), 44)
        self.assertEqual(self.media['frameCounts'], {'decoded': 796})
        self.assertFalse(self.media['orphanedPaths'])

    def test_id_map_matches_and_covers_all_records(self):
        ids = build_id_map(self.inputs)
        self.assertEqual(ids, read_json(ROOT / 'curation' / 'id_map.json'))
        self.assertEqual(len(ids), 459)
        self.assertEqual(ids['flat-bench-press']['exerciseId'], ids['bench-press']['exerciseId'])
        self.assertEqual(ids['bench-press']['exerciseId'], 'builtin:barbell_bench_press')
        self.assertIn('flat bench press', ids['bench-press']['searchAliasesEn'])
        self.assertNotIn('stiff-leg deadlift', ids['romanian-deadlift']['searchAliasesEn'])

    def test_variants_that_change_the_media(self):
        variant = self.inputs['decisions']['variants']['cable-lying-leg-curl']
        self.assertTrue(variant['inheritedMediaMismatch'])
        self.assertIsNone(variant['appId'])
        self.assertEqual(variant['parentSourceId'], 'leg-curl')
        self.assertEqual(variant['equipment'], 'cable')
        self.assertEqual(variant['action'], 'compare_split')

    def test_real_muscle_and_tracking_examples(self):
        rows = self.inputs['decisions']['exercises']
        self.assertEqual(rows['bench-press']['primaryMuscles'], ['chest'])
        self.assertEqual(rows['overhead-press']['primaryMuscles'], ['shoulders'])
        self.assertEqual(rows['plank']['trackingType'], 'durationOptionalWeight')
        self.assertEqual(rows['plank']['equipment'], 'noEquipment')
        self.assertEqual(rows['romanian-deadlift']['primaryMuscles'], ['hamstrings'])
        self.assertEqual(rows['romanian-deadlift']['secondPrimaryProposal']['muscle'], 'glutesAndHips')
        self.assertEqual(rows['dips']['trackingType'], 'bodyweightAddedReps')
        self.assertIsNone(rows['dips']['equipment'])
        self.assertEqual(rows['assisted-pull-up']['trackingType'], 'assistedReps')

    def test_real_frame_order_and_visual_distinction(self):
        frames = self.media['exercises']
        self.assertEqual([r['role'] for r in frames['power-clean']], ['start', 'mid', 'end'])
        self.assertEqual([r['role'] for r in frames['plank']], ['hold'])
        reviews = self.inputs['visual_review']
        self.assertEqual(review_status(frames['plank'], reviews['plank']), ('media_single', 'static_only_or_missing'))
        self.assertEqual(review_status(frames['bench-press'], reviews['bench-press']), ('media_complete', 'animation_ready'))
        self.assertEqual(review_status(frames['leg-press'], reviews['leg-press']),
                         ('media_needs_review', 'animation_needs_review'))
        self.assertEqual(review_status([], {}), ('media_missing', 'static_only_or_missing'))

    def test_source_definition_can_have_no_original_images(self):
        source = {'id': 'unillustrated', 'frames': [], 'images': {}}
        result = inspect_media(ROOT, [source], {})
        self.assertEqual(result['exercises'], {'unillustrated': []})
        self.assertEqual(review_status(result['exercises']['unillustrated'], {}),
                         ('media_missing', 'static_only_or_missing'))

    def test_invalid_enum_duplicate_id_and_broken_variant_are_rejected(self):
        data = copy.deepcopy(self.inputs)
        rows = data['decisions']['exercises']
        rows['plank'].update(appId='builtin:barbell_bench_press', trackingType='distance', equipment='step')
        data['decisions']['variants']['flat-bench-press']['parentSourceId'] = 'missing'
        errors = '\n'.join(validate_inputs(data))
        for expected in ('duplicate app ID', 'invalid tracking type', 'invalid equipment', 'invalid variant parent'):
            self.assertIn(expected, errors)

    def test_primary_count_and_evidence_gate(self):
        data = copy.deepcopy(self.inputs)
        rows = data['decisions']['exercises']
        rows['plank']['primaryMuscles'] = ['abs', 'back', 'forearms']
        rows['leg-press']['primaryMuscles'] = ['quads', 'glutesAndHips']
        errors = '\n'.join(validate_inputs(data))
        self.assertIn('invalid primaryMuscles', errors)
        self.assertIn('approved second primary requires reason, reviewer and evidence', errors)

    def test_paths_reject_escape(self):
        for value in ('../start.webp', '/images/x/start.webp', 'images//x/start.webp', 'images/x/../start.webp'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                source_path(ROOT, value)
        with self.assertRaises(ValueError):
            json.loads('{"x": 1, "x": 2}', object_pairs_hook=unique_object)

    def test_release_refuses_live_pending_review(self):
        with self.assertRaisesRegex(ValueError, 'owner review pending'):
            build_payload(self.inputs, self.media, '1.0.0')

    def approved_fixture(self):
        fixture = copy.deepcopy(self.inputs)
        subset = {'bench-press', 'plank', 'romanian-deadlift'}
        fixture['raw']['exercises'] = [e for e in fixture['raw']['exercises'] if e['id'] in subset]
        fixture['raw']['variants'] = [
            e for e in fixture['raw']['variants'] if e['id'] in {'flat-bench-press', 'stiff-leg-deadlift'}
        ]
        fixture['raw']['count'] = len(subset)
        decisions = fixture['decisions']
        decisions['reviewState'] = 'approved'
        decisions['exercises'] = {k: decisions['exercises'][k] for k in subset}
        for row in decisions['exercises'].values():
            row['contentStatus'] = 'content_ready'
        decisions['variants'] = {
            k: decisions['variants'][k] for k in ('flat-bench-press', 'stiff-leg-deadlift')
        }
        decisions['variants']['stiff-leg-deadlift'].update(decision='exclude', action='exclude')
        fixture['visual_review'] = {k: fixture['visual_review'][k] for k in ('bench-press', 'plank')}
        fixture['owner_review'] = {
            'decisions': dict.fromkeys([*subset, 'flat-bench-press'], 'include') | {'stiff-leg-deadlift': 'exclude'},
            'media': {
                key: {'status': 'accepted', 'replaceRoles': [], 'cardRole': None}
                for key in ('bench-press', 'plank')
            },
        }
        return fixture

    def test_catalog_schema_matches_supported_enums(self):
        schema = read_json(ROOT / 'curation' / 'catalog.schema.json')
        fields = schema['properties']['exercises']['items']['properties']
        self.assertEqual(set(fields['primaryMuscles']['items']['enum']), MUSCLES)
        self.assertEqual(set(fields['equipment']['enum']), EQUIPMENT | {None})
        self.assertEqual(set(fields['trackingType']['enum']), TRACKING)

    def test_export_deterministic_with_hold_and_missing_media(self):
        fixture = self.approved_fixture()
        output, assets = build_payload(fixture, self.media, 'test-1')
        again, assets_again = build_payload(copy.deepcopy(fixture), self.media, 'test-1')
        self.assertEqual(json_bytes(output), json_bytes(again))
        self.assertEqual(json_bytes(assets), json_bytes(assets_again))
        self.assertEqual(len(assets), 3)
        rows = {row['exerciseId']: row for row in output['exercises']}
        schema = read_json(ROOT / 'curation' / 'catalog.schema.json')
        contract_keys = set(schema['properties']['exercises']['items']['required'])
        for row in rows.values():
            self.assertEqual(set(row), contract_keys)
        self.assertEqual(rows['builtin:plank']['imageRef'], 'images/plank/hold.webp')
        self.assertEqual(rows['builtin:barbell_bench_press']['frames'][0]['role'], 'start')
        self.assertIsNone(rows['builtin:romanian_deadlift']['imageRef'])
        self.assertEqual(rows['builtin:romanian_deadlift']['frames'], [])
        self.assertNotIn('stiff-leg deadlift', rows['builtin:romanian_deadlift']['aliases']['en'])

    def test_release_rejects_missing_text_and_unresolved_decisions(self):
        fixture = self.approved_fixture()
        fixture['content_drafts']['plank']['instructionsAr'] = []
        with self.assertRaisesRegex(ValueError, 'instructionsAr'):
            build_payload(fixture, self.media, 'test-1')
        fixture = self.approved_fixture()
        fixture['owner_review']['decisions']['plank'] = 'review'
        with self.assertRaisesRegex(ValueError, 'still under review'):
            build_payload(fixture, self.media, 'test-1')

    def test_release_uses_explicit_owner_decisions_and_card_choice(self):
        fixture = self.approved_fixture()
        fixture['owner_review']['decisions']['flat-bench-press'] = 'exclude'
        fixture['owner_review']['media']['bench-press'] = {
            'status': 'static', 'replaceRoles': ['start'], 'cardRole': 'end',
        }
        output, assets = build_payload(fixture, self.media, 'test-1')
        bench = next(row for row in output['exercises'] if row['exerciseId'] == 'builtin:barbell_bench_press')
        self.assertNotIn('flat bench press', [name.casefold() for name in bench['aliases']['en']])
        self.assertEqual(bench['imageRef'], 'images/bench-press/end.webp')
        self.assertEqual(bench['animationStatus'], 'static_only_or_missing')
        self.assertNotIn('images/bench-press/start.webp', assets)
        del fixture['owner_review']['decisions']['plank']
        with self.assertRaisesRegex(ValueError, 'plank: decision is still under review'):
            build_payload(fixture, self.media, 'test-1')


if __name__ == '__main__':
    unittest.main()
