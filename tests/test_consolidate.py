import os
import shutil
import sys
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

from catalog import json_bytes, read_json
from consolidate import CATALOG, MUSCLES, build_definitions, load_curation, read_curated, write_curated
from final_review import approve_final, final_state, save_draft, validate_draft
from identity import REPORT
from owner_review import EditConflict


class ConsolidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = read_curated(ROOT)
        cls.directory = TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.root = Path(cls.directory.name)
        for directory in ('reports', 'curated_catalog'):
            (cls.root / directory).mkdir()
        shutil.copytree(ROOT / 'curation', cls.root / 'curation',
                        ignore=shutil.ignore_patterns('*_review.json', 'final_review.json'))
        shutil.copyfile(ROOT / 'curation/visual_review.json', cls.root / 'curation/visual_review.json')
        shutil.copytree(ROOT / 'images', cls.root / 'images', copy_function=os.link)
        for relative in read_json(ROOT / 'curation/source.json')['sha256']:
            if not relative.startswith('images/'):
                shutil.copyfile(ROOT / relative, cls.root / relative)
        shutil.copyfile(ROOT / REPORT, cls.root / REPORT)

        source_map = cls.snapshot['sourceIdMap']
        owner = {'decisions': {key: row['previousDecision'] for key, row in source_map.items()
                               if row['previousDecision'] is not None}, 'media': {}}
        audit = read_json(cls.root / REPORT)
        historical = {'groups': {}, 'records': {}}
        for row in source_map.values():
            group = row['identityGroup']
            if group:
                historical['groups'][group] = {
                    'fingerprint': audit['groups'][group]['fingerprint'],
                    'decision': {'action': 'merge', 'canonicalId': row['mergeTarget'], 'note': ''},
                }
        for name, value in [('owner_review', owner), ('identity_review', historical)]:
            (cls.root / f'curation/{name}.json').write_bytes(json_bytes(value))
        cls.materials = load_curation(cls.root)
        cls.baseline = build_definitions(*cls.materials)

    def test_snapshot_is_complete_and_preserves_keys(self):
        rebuilt = build_definitions(*self.materials, approvals=self.snapshot['appliedCorrections'])
        self.assertEqual(self.snapshot, dict(rebuilt, approval=self.snapshot['approval']))
        records = self.baseline['exercises']
        ids = {row['exerciseId'] for row in records}
        self.assertEqual(len(records), len(ids))
        self.assertEqual(len(self.snapshot['sourceIdMap']), 459)
        self.assertEqual(len(MUSCLES), 17)
        for row in records:
            self.assertTrue(row['nameAr'] and row['nameEn'])
            self.assertTrue(row['aliases']['ar'] and row['aliases']['en'], row['sourceId'])
            self.assertNotIn('descriptionAr', row)
            self.assertNotIn('instructionsAr', row)
            if row['activity'] == 'cardio':
                self.assertIsNone(row['trackingType'])
                self.assertIsNone(row['primaryMuscle'])
            else:
                self.assertIn(row['primaryMuscle'], MUSCLES)
        for lang in ('nameAr', 'nameEn'):
            self.assertEqual(len({row[lang].casefold() for row in records}), len(records))
        map_ = self.baseline['sourceIdMap']
        self.assertEqual(map_['flat-bench-press']['canonicalId'], 'builtin:barbell_bench_press')
        self.assertEqual(map_['cable-fly-high-to-low']['status'], 'merged_definition')
        self.assertEqual(map_['monster-walk']['decidedBy'], 'owner_identity')
        self.assertEqual(map_['stiff-leg-deadlift']['canonicalId'], 'builtin:stiff_leg_deadlift')
        self.assertIsNone(map_['romanian-deadlift']['canonicalId'])
        self.assertEqual(self.baseline['legacyAppIdMap']['builtin:alternating_dumbbell_curl']['canonicalId'],
                         'builtin:biceps_curl')

    def test_seven_equipment_categories_cover_every_definition(self):
        rows = {row['sourceId']: row for row in self.baseline['exercises']}
        counts = Counter(row['equipment'] for row in rows.values())
        self.assertEqual(counts, {
            'machines': 76, 'noEquipment': 35, 'dumbbell': 36, 'barbell': 28,
            'resistanceBand': 15, 'kettlebell': 9, 'other': 11,
        })
        self.assertEqual(set(counts), set(self.baseline['taxonomy']['equipment']))
        self.assertEqual(self.baseline['summary']['activities'], {'strength': 196, 'cardio': 14})
        for key in ('air-bike', 'exercise-bike', 'treadmill-run', 'elliptical', 'rowing-machine', 'stair-climber'):
            self.assertEqual(rows[key]['equipment'], 'machines')
        for key in ('cable-crossover', 'smith-machine-bench-press'):
            self.assertEqual(rows[key]['equipment'], 'machines')
        for key in ('bench-dip', 'decline-push-up', 'deficit-push-up', 'incline-push-up', 'bodyweight-hip-thrust',
                    'table-inverted-row', 'calf-raises', 'sliding-hamstring-curl'):
            self.assertEqual(rows[key]['equipment'], 'noEquipment')
        for key in ('pull-up', 'dips', 'back-extensions', 'captains-chair-knee-raise', 'box-jump',
                    'plate-front-raise', 'jump-rope', 'battle-rope-alternating-waves'):
            self.assertEqual(rows[key]['equipment'], 'other')
        self.assertEqual(rows['single-leg-calf-raise']['equipment'], 'dumbbell')
        self.assertEqual(rows['suspension-biceps-curl']['equipment'], 'resistanceBand')
        self.assertEqual(rows['suspension-biceps-curl']['equipmentDetail']['en'], 'Suspension Trainer')
        self.assertEqual(rows['smith-machine-bench-press']['equipmentDetail']['ar'], 'جهاز سميث ومقعد')

    def test_new_equipment_corrections_accept_only_seven_categories(self):
        row = next(row for row in self.baseline['exercises'] if row['sourceId'] == 'air-bike')
        entry = dict(issue='classification', value={'equipment': 'machines'}, exclude=False,
                     image=False, splitSources=[], note='')
        validate_draft(row, entry)
        for old in ('cable', 'smith', 'pullupBar', 'TRX', None):
            with self.subTest(old=old), self.assertRaisesRegex(ValueError, 'invalid equipment category'):
                validate_draft(row, dict(entry, value={'equipment': old}))
        with self.assertRaisesRegex(ValueError, 'primary muscle'):
            validate_draft(row, dict(entry, value={'muscle': 'quads'}))

    def test_final_media_buckets_hold_safe_references(self):
        rows = {row['sourceId']: row for row in self.baseline['exercises']}
        counts = Counter(row['media']['status'] for row in rows.values())
        self.assertEqual(dict(counts), self.baseline['summary']['images'])
        self.assertEqual(rows['air-bike']['media']['status'], 'single_frame')
        self.assertFalse(rows['air-bike']['media']['animationCandidate'])
        self.assertEqual(rows['exercise-bike']['media']['sourceId'], 'stationary-bike')
        wrong = rows['cable-lying-leg-curl']['media']
        self.assertIsNone(wrong['card'])
        self.assertEqual(wrong['referenceSourceId'], 'leg-curl')
        self.assertEqual(wrong['status'], 'needs_media')
        evidence = rows['leg-raises']['media']
        self.assertEqual(evidence['card']['role'], 'end')
        self.assertEqual(evidence['status'], 'needs_media')
        assets = [frame['path'] for row in rows.values() for frame in row['media']['frames']]
        self.assertEqual(len(assets), len(set(assets)))
        self.assertTrue(all((ROOT / asset).is_file() for asset in assets))

    def test_approval_applies_drafts_and_keeps_historical_files(self):
        root = self.root
        write_curated(root, self.baseline)
        private = [root / 'curation/owner_review.json', root / 'curation/identity_review.json',
                   root / 'exercises.json', root / 'exercises.csv', root / 'images/bench-press/start.webp']
        before = [path.read_bytes() for path in private]
        catalog_before = (root / CATALOG).read_bytes()

        def save(key, issue='general', **kwargs):
            state = final_state(root)
            entry = dict(issue=issue, value={}, exclude=False, image=False, splitSources=[], note='')
            entry.update(kwargs)
            return save_draft(root, {'id': key, 'previous': state['drafts'].get(key),
                                     'revision': state['revision'], 'entry': entry})

        stale_token = final_state(root)['token']
        save('bench-press', 'name', note='اسم أفضّل تعديله')
        with self.assertRaisesRegex(ValueError, 'تصحيح محدد'):
            approve_final(root, {'token': final_state(root)['token']})
        save('bench-press', 'name', value={'nameAr': 'ضغط البنش — بار — مستوٍ', 'muscle': 'chest'})
        save('bodyweight-squat', 'exclude', exclude=True)
        save('biceps-curl', 'merge', splitSources=['alternating-dumbbell-curl'])
        state = save('air-bike', 'image', image=True, value={'equipment': 'machines'})
        draft_file = root / 'curation/final_review.json'
        older = read_json(draft_file)
        older['entries']['lat-pulldown'] = dict(issue='classification', value={'equipment': 'cable'},
                                               exclude=False, image=False, splitSources=[], note='')
        draft_file.write_bytes(json_bytes(older))
        saved_drafts = draft_file.read_bytes()
        state = final_state(root)
        self.assertEqual(state['draftEquipment']['lat-pulldown'], 'machines')
        self.assertEqual((root / CATALOG).read_bytes(), catalog_before)
        with self.assertRaises(EditConflict):
            approve_final(root, {'token': stale_token})

        result = approve_final(root, {'token': state['token']})
        self.assertEqual(result['pending'], [])
        self.assertEqual(result['catalog']['approval']['by'], 'owner')
        rows = {row['sourceId']: row for row in result['catalog']['exercises']}
        self.assertEqual(rows['bench-press']['nameAr'], 'ضغط البنش — بار — مستوٍ')
        self.assertEqual(rows['bench-press']['exerciseId'], 'builtin:barbell_bench_press')
        self.assertNotIn('bodyweight-squat', rows)
        self.assertIn('alternating-dumbbell-curl', rows)
        self.assertEqual(rows['alternating-dumbbell-curl']['exerciseId'], 'builtin:alternating_dumbbell_curl')
        self.assertEqual(rows['air-bike']['media']['status'], 'needs_media')
        self.assertEqual(rows['air-bike']['equipmentDetail']['en'], 'Fan bike')
        self.assertIsNone(rows['air-bike']['trackingType'])
        self.assertEqual(result['catalog']['appliedCorrections']['lat-pulldown']['value']['equipment'], 'machines')
        self.assertEqual(draft_file.read_bytes(), saved_drafts)
        self.assertEqual([path.read_bytes() for path in private], before)
        replayed = build_definitions(*self.materials, approvals=result['catalog']['appliedCorrections'])
        self.assertEqual(dict(replayed, approval=result['catalog']['approval']), read_curated(root))


if __name__ == '__main__':
    unittest.main()
