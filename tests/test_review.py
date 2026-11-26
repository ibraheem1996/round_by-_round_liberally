import copy
import csv
import os
import shutil
import sys
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

from catalog import read_inputs, read_json  # noqa: E402
from media import inspect_media  # noqa: E402
from owner_review import EditConflict, read_owner_review, save_edit  # noqa: E402
from report import write_reports  # noqa: E402
from review import review_catalog  # noqa: E402


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = read_inputs(ROOT)
        cls.raw = cls.inputs['raw']
        cls.media = inspect_media(ROOT, cls.raw['exercises'], cls.inputs['source']['sha256'])

    def test_catalog_covers_prior_groups_and_preserves_variant_provenance(self):
        records = review_catalog(self.inputs, self.media)
        self.assertEqual(len(records), 459)
        counts = Counter(row['proposal']['decision'] for row in records.values())
        self.assertEqual(counts, {'exclude': 76, 'review': 106, 'include': 277})
        self.assertEqual(len([row for row in records.values() if row['parentSource']]), 44)
        for row in self.raw['variants']:
            with self.subTest(variant=row['id']):
                variant = records[row['id']]
                self.assertEqual(variant['parentSource']['id'], row['imageOf'])
                self.assertEqual(variant['parentSource']['frames'], records[row['imageOf']]['frames'])
                self.assertFalse(variant['frames'])
        self.assertIn('flat bench press', records['bench-press']['aliases'])
        self.assertTrue(records['cable-lying-leg-curl']['proposal']['inheritedMediaMismatch'])

    def test_frame_counts_and_unavailable_originals(self):
        media = copy.deepcopy(self.media)
        bench = media['exercises']['bench-press']
        for frame in bench:
            frame['status'] = 'missing'
        records = review_catalog(self.inputs, media)
        self.assertEqual(records['bench-press']['media']['status'], 'media_missing')
        for key, roles in (
            ('plank', ['hold']), ('leg-press', ['start', 'end']), ('power-clean', ['start', 'mid', 'end']),
        ):
            self.assertEqual([frame['role'] for frame in records[key]['frames']], roles)

    def test_saved_edits_are_independent_and_survive_report_regeneration(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / 'curation', root / 'curation', ignore=shutil.ignore_patterns('owner_review.json'))
            shutil.copytree(ROOT / 'images', root / 'images', copy_function=os.link)
            for relative in self.inputs['source']['sha256']:
                if not relative.startswith('images/'):
                    shutil.copyfile(ROOT / relative, root / relative)
            (root / 'reports').mkdir()
            key = 'bench-press'
            roles = ['start', 'end']
            photo = {'status': 'static', 'replaceRoles': ['start'], 'cardRole': 'end'}
            save_edit(root, self.raw, 'media', key, None, photo, roles, roles)
            self.assertEqual(read_owner_review(root, self.raw), {'decisions': {}, 'media': {key: photo}})
            save_edit(root, self.raw, 'decisions', key, None, 'exclude', roles, roles)
            save_edit(root, self.raw, 'decisions', key, 'exclude', 'review', roles, roles)
            with self.assertRaises(EditConflict):
                save_edit(root, self.raw, 'decisions', key, 'exclude', 'include', roles, roles)
            with self.assertRaisesRegex(ValueError, 'approved frame'):
                save_edit(root, self.raw, 'media', key, photo, dict(photo, cardRole='start'), roles, roles)
            file = root / 'curation' / 'owner_review.json'
            saved = file.read_bytes()
            write_reports(root)
            self.assertEqual(file.read_bytes(), saved)
            self.assertEqual(read_inputs(root)['owner_review'], {'decisions': {key: 'review'}, 'media': {key: photo}})
            self.assertEqual(read_json(root / 'curation' / 'decisions.json'), self.inputs['decisions'])
            with (root / 'reports' / 'exercise_audit.csv').open(encoding='utf-8-sig') as stream:
                rows = {row['sourceId']: row for row in csv.DictReader(stream)}
            self.assertEqual((rows[key]['decision'], rows[key]['ownerDecision'], rows[key]['effectiveDecision']),
                             ('include', 'review', 'review'))
            self.assertEqual((rows['plank']['ownerDecision'], rows['plank']['effectiveDecision']), ('', 'review'))

    def test_owner_store_rejects_symlink(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'curation').mkdir()
            target = root / 'other.json'
            target.write_text('{}', encoding='utf-8')
            (root / 'curation' / 'owner_review.json').symlink_to(target)
            with self.assertRaisesRegex(ValueError, 'regular file'):
                read_owner_review(root, self.raw)


if __name__ == '__main__':
    unittest.main()
