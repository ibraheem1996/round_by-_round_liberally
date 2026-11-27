import hashlib
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

from catalog import json_bytes, read_inputs, read_json
from identity import FINDINGS, REPORT, build_audit, write_audit
from identity_media import compare_signatures, gradient_hash, match_frames, signature_functions, thumbnail
from identity_review import read_identity, read_review, save_decision
from media import inspect_media
from owner_review import EditConflict


class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = inputs = read_inputs(ROOT)
        cls.findings = read_json(ROOT / FINDINGS)
        inputs['owner_review'] = {
            'decisions': dict.fromkeys(cls.findings['screened'], 'include') | {
                'stationary-bike': 'exclude', 'marching-in-place': 'exclude',
            },
            'media': {},
        }
        cls.media = inspect_media(ROOT, inputs['raw']['exercises'], inputs['source']['sha256'])
        cls.matches = match_frames(ROOT, cls.media)
        cls.audit = build_audit(inputs, cls.findings, cls.media, cls.matches)

    def test_exact_resize_and_different_frame(self):
        source = ROOT / 'images/bench-press/start.webp'
        functions = signature_functions()

        def signature(path):
            data = path.read_bytes()
            pixels = thumbnail(data, functions)
            return dict(sha256=hashlib.sha256(data).hexdigest(), gradient=gradient_hash(pixels),
                        pixels=pixels, aspect=3)

        with TemporaryDirectory() as folder:
            result = Path(folder) / 'recompressed.jpg'
            subprocess.run(['/usr/bin/sips', '-s', 'format', 'jpeg', '-s', 'formatOptions', '65',
                            '--resampleWidth', '384', str(source), '--out', str(result)],
                           check=True, capture_output=True)
            first = signature(source)
            self.assertEqual(compare_signatures(first, first), {'kind': 'exact'})
            self.assertEqual(compare_signatures(first, signature(result))['kind'], 'near')
            self.assertIsNone(compare_signatures(first, signature(ROOT / 'images/bench-press/end.webp')))

    def test_cross_catalog_evidence_and_cardio(self):
        summary = self.audit['summary']
        self.assertEqual((summary['approved'], summary['screened'], summary['comparedRecords'], summary['comparedFrames']),
                         (234, 234, 459, 796))
        high_knees = self.audit['groups']['high-knees-march-jog']
        self.assertEqual(high_knees['recommendation'], 'needs_more_review')
        self.assertEqual(len(high_knees['imageEvidence']), 2)
        cardio = self.audit['cardio']
        self.assertEqual(cardio['air-bike']['status'], 'pending_cardio_contract')
        self.assertEqual(cardio['stationary-bike']['ownerDecision'], 'exclude')
        self.assertTrue(cardio['stationary-bike']['scopeConflict'])
        self.assertNotIn('stationary-bike', self.audit['records'])
        self.assertNotIn('trackingType', cardio['air-bike'])

    def test_variant_mapping_and_readiness(self):
        mapping, = self.audit['groups']['flat-barbell-bench']['mappings']
        self.assertEqual((mapping['oldSourceId'], mapping['canonicalSourceId'], mapping['canonicalAppId']),
                         ('flat-bench-press', 'bench-press', 'builtin:barbell_bench_press'))
        records = self.audit['records']
        self.assertEqual(records['cable-lying-leg-curl']['sourceParentId'], 'leg-curl')
        self.assertEqual(records['cable-lying-leg-curl']['issues']['media']['action'], 'separate_image')
        self.assertEqual(records['leg-raises']['issues']['media']['roles'], ['start'])
        self.assertEqual(records['arnold-press']['status'], 'audit_clear')

    def test_save_regenerate_and_preserve_first_review_and_sources(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'reports').mkdir()
            shutil.copytree(ROOT / 'curation', root / 'curation',
                            ignore=shutil.ignore_patterns('owner_review.json', 'identity_review.json'))
            shutil.copytree(ROOT / 'images', root / 'images', copy_function=os.link)
            for relative in self.inputs['source']['sha256']:
                if not relative.startswith('images/'):
                    shutil.copyfile(ROOT / relative, root / relative)

            owner_file = root / 'curation/owner_review.json'
            owner_file.write_bytes(json_bytes(self.inputs['owner_review']))
            (root / REPORT).write_bytes(json_bytes(self.audit))
            protected = [owner_file, root / 'exercises.json', root / 'exercises.csv',
                         root / 'curation/decisions.json', root / 'curation/id_map.json']
            before = [file.read_bytes() for file in protected]
            raw = self.inputs['raw']

            group = self.audit['groups']['flat-barbell-bench']
            payload = dict(section='groups', id=group['id'], fingerprint=group['fingerprint'], previous=None,
                           decision=dict(action='merge', canonicalId='flat-bench-press', note='اختبار'))
            with self.assertRaisesRegex(ValueError, 'accepted original'):
                save_decision(root, raw, payload)
            payload['decision']['canonicalId'] = 'bench-press'
            saved = save_decision(root, raw, payload)
            self.assertEqual(saved['groups'][group['id']]['decision']['canonicalId'], 'bench-press')
            with self.assertRaises(EditConflict):
                save_decision(root, raw, payload)

            record = self.audit['records']['kettlebell-press']
            choice = dict(name='approve', classification='approve', media='replace_image', note='اختبار التصنيف')
            save_decision(root, raw, dict(section='records', id=record['id'], fingerprint=record['fingerprint'],
                                         previous=None, decision=choice))
            persisted = (root / 'curation/identity_review.json').read_bytes()
            regenerated = write_audit(root)
            self.assertEqual(regenerated, self.audit)
            self.assertEqual(read_identity(root, raw)['review']['records'][record['id']]['decision'], choice)
            self.assertEqual((root / 'curation/identity_review.json').read_bytes(), persisted)
            self.assertIn('طلبات الجولة الثانية المحفوظة', (root / 'reports/identity_media_backlog.md').read_text())
            self.assertEqual([file.read_bytes() for file in protected], before)

            changed = read_json(owner_file)
            changed['decisions']['bench-press'] = 'exclude'
            owner_file.write_bytes(json_bytes(changed))
            self.assertTrue(read_identity(root, raw)['stale'])
            with self.assertRaisesRegex(EditConflict, 'first review changed'):
                save_decision(root, raw, payload)
            self.assertIn(group['id'], read_review(root)['groups'])


if __name__ == '__main__':
    unittest.main()
