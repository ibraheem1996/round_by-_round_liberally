"""Build an identity audit from the full source, the first review and editorial findings."""
import argparse
import hashlib
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
from tempfile import NamedTemporaryFile

from catalog import ROOT, build_id_map, json_bytes, read_inputs, read_json, validate_inputs, validate_pinned_source
from identity_media import match_frames
from media import inspect_media

FINDINGS = 'curation/identity_findings.json'
REPORT = 'reports/identity_audit.json'
RECOMMENDATIONS = ('merge', 'keep_separate', 'rename', 'needs_more_review')
CARDIO_REASONS = {
    'cardio_or_conditioning_without_clear_resistance_progression',
    'conditioning_out_of_scope',
}


def fingerprint(value):
    return hashlib.sha256(json_bytes(value)).hexdigest()


def names(row):
    return {
        ' '.join(re.findall(r'[a-z0-9]+', value.casefold()))
        for value in (row['name'], *row.get('aliases', ()))
    }


def candidate_links(raw, proposals, scope):
    """Find source-name, alias and explicit relationships across both inventories."""
    all_names = {key: names(row) for key, row in raw.items()}
    name_index = defaultdict(set)
    for key, labels in all_names.items():
        for label in labels:
            if label:
                name_index[label].add(key)
    links = defaultdict(set)
    for label, keys in name_index.items():
        for pair in combinations(sorted(keys), 2):
            if scope.intersection(pair):
                links[pair].add(f'تطابق الاسم أو المرادف «{label}»')
    for key, row in raw.items():
        related = list(proposals[key].get('compareSourceIds', ()))
        if row.get('imageOf'):
            related.append(row['imageOf'])
        for other in related:
            if other in raw and other != key and scope.intersection((key, other)):
                links[tuple(sorted((key, other)))].add(
                    'رابط الصورة في سجل المصدر' if other == row.get('imageOf') else 'مقارنة مسجّلة في المراجعة الأولى'
                )
    base_names = {key: ' '.join(re.findall(r'[a-z0-9]+', row['name'].casefold())) for key, row in raw.items()}
    for first, second in combinations(sorted(raw), 2):
        if not scope.intersection((first, second)):
            continue
        left, right = base_names[first], base_names[second]
        if min(len(left), len(right)) < 10 or abs(len(left) - len(right)) > 4 or left == right:
            continue
        if SequenceMatcher(None, left, right, autojunk=False).ratio() >= 0.92:
            links[first, second].add('تشابه قوي في الاسم الإنجليزي')
    return links


def proposals_for(inputs):
    return inputs['decisions']['exercises'] | inputs['decisions']['variants']


def cardio_followup(raw, proposals, reviewed, curated):
    result = {}
    for key, row in sorted(raw.items()):
        parent = row.get('imageOf')
        old = proposals[key]
        scoped_out = old['reason'] in CARDIO_REASONS or (
            old['reason'] == 'parent_out_of_scope' and parent and proposals[parent]['reason'] in CARDIO_REASONS
        )
        if key in curated or scoped_out or row.get('movementPattern') == 'cardio' or 'cardio-machine' in row.get('equipment', []):
            accepted = reviewed.get(key) == 'include'
            result[key] = {
                'activity': 'cardio', 'ownerDecision': reviewed.get(key), 'previousRecommendation': old['decision'],
                'previousReason': old['reason'], 'scopeConflict': bool(scoped_out and old['decision'] == 'exclude'),
                'status': 'pending_cardio_contract' if accepted else 'followup_only',
                'reason': curated.get(key, 'نشاط من المصدر للمقارنة والمراجعة المستقبلية ضمن نطاق الكارديو في V1.'),
            }
    return result


def member_mapping(group, raw, ids):
    canonical = group.get('canonical')
    if not canonical or group['recommendation'] != 'merge':
        return []
    return [{
        'oldSourceId': key, 'oldAppId': ids[key]['exerciseId'] or ids[key].get('proposedSplitId'),
        'canonicalSourceId': canonical,
        'canonicalAppId': ids[canonical]['exerciseId'] or ids[canonical].get('proposedSplitId'),
        'name': raw[key]['name'],
        'aliases': group.get('aliasOverrides', {}).get(key, [raw[key]['name'], *raw[key].get('aliases', [])]),
    } for key in group['members'] if key != canonical]


def build_audit(inputs, findings, media, matches):
    raw = {row['id']: row for row in inputs['raw']['exercises'] + inputs['raw']['variants']}
    proposals = proposals_for(inputs)
    ids = build_id_map(inputs)
    reviewed = inputs['owner_review']['decisions']
    approved = {key for key, decision in reviewed.items() if decision == 'include'}
    screened = set(findings['screened'])
    if (screened | findings['records'].keys() | findings['cardio'].keys()) - raw.keys():
        raise ValueError('identity findings refer to unknown records')
    scope = approved | {raw[key]['imageOf'] for key in approved if raw[key].get('imageOf')}
    cardio = cardio_followup(raw, proposals, reviewed, findings['cardio'])
    candidates = candidate_links(raw, proposals, scope)
    frame_matches = defaultdict(list)
    for match in matches:
        first, second = (frame['id'] for frame in match['frames'])
        if scope.intersection((first, second)):
            frame_matches[tuple(sorted((first, second)))].append(match)
    groups = {}
    covered = set()
    aliases = set()
    for group in findings['groups']:
        key, members = group['id'], group['members']
        if (key in groups or len(set(members)) < 2 or len(set(members)) != len(members)
                or set(members) - raw.keys() or group.get('canonical') not in [None, *members]
                or group['recommendation'] not in RECOMMENDATIONS
                or (group['recommendation'] == 'merge' and not group.get('canonical'))):
            raise ValueError(f'invalid identity group: {key}')
        if not approved.intersection(members):
            continue
        groups[key] = dict(group)
        covered.update(combinations(sorted(members), 2))
        if group['recommendation'] == 'merge':
            aliases.update(set(members) - {group['canonical']})
    for pair in sorted(candidates.keys() | frame_matches.keys()):
        if pair[0] == pair[1] or pair in covered or not approved.intersection(pair):
            continue
        key = 'candidate-' + fingerprint(pair)[:16]
        groups[key] = {
            'id': key, 'title': ' · '.join(raw[source_id]['name'] for source_id in pair),
            'members': list(pair), 'recommendation': 'needs_more_review', 'canonical': None,
            'reason': 'إشارة من الأسماء أو الإطارات تحتاج تحققًا من التكافؤ والمعدة قبل اقتراح دمج.',
            'nextStep': 'قارن الأوضاع والمعدة ومدى الحركة ومدى الحاجة إلى سجل تقدم مستقل.',
        }

    related_by_record = defaultdict(list)
    for key, group in groups.items():
        members = group['members']
        comparisons = list(combinations(sorted(members), 2))
        group['nameEvidence'] = [
            {'members': list(pair), 'notes': sorted(candidates[pair])} for pair in comparisons if pair in candidates
        ]
        group['imageEvidence'] = [match for pair in comparisons for match in frame_matches.get(pair, [])]
        group['mappings'] = member_mapping(group, raw, ids)
        group['fingerprint'] = fingerprint([group, [reviewed.get(source_id) for source_id in members]])
        for source_id in members:
            related_by_record[source_id].append(key)

    records = {}
    for key in sorted(approved):
        src, proposal = raw[key], proposals[key]
        issues = dict(findings['records'].get(key, {}))
        photo = inputs['visual_review'].get(key, {})
        if 'media' not in issues and photo.get('pair') in ('reject', 'needs_review'):
            issues['media'] = {
                'action': 'replace_image' if photo.get('replaceRoles') else 'needs_more_review',
                'reason': photo['note'], 'roles': photo.get('replaceRoles', []),
            }
        if 'media' not in issues and key not in aliases:
            frames = media['exercises'].get(key, [])
            unavailable = [frame['role'] for frame in frames if frame['status'] != 'decoded']
            same_record = frame_matches.get((key, key), [])
            if not frames or unavailable or same_record:
                action = 'separate_image' if not frames else 'replace_image' if unavailable else 'needs_more_review'
                reason = (
                    'السجل المستقل يحتاج إطاراته الخاصة.' if not frames else
                    'إطار أصلي غير متاح أو غير قابل للقراءة.' if unavailable else
                    'تشابه قوي بين وضعيات السجل. تحقق من أن فرق الحركة ظاهر في الإطارات.'
                )
                issues['media'] = {'action': action, 'reason': reason, 'roles': unavailable}
        if 'classification' not in issues and key not in cardio and key not in aliases and (
            not proposal['primaryMuscles'] or proposal.get('equipmentNeedsDecision') or not proposal.get('trackingType')
        ):
            issues['classification'] = {'reason': 'تصنيف العضلة أو المعدة أو نوع التتبع غير محسوم في بيانات المراجعة الأولى.'}
        activity = 'cardio' if key in cardio else 'other' if 'scope' in issues else 'strength'
        pending_group = any(groups[group]['recommendation'] in ('merge', 'needs_more_review')
                            for group in related_by_record[key])
        status = ('pending_cardio_contract' if activity == 'cardio' else 'unreviewed' if key not in screened else
                  'needs_more_review' if issues or pending_group else 'audit_clear')
        record = {
            'id': key, 'activity': activity, 'status': status, 'issues': issues, 'groups': related_by_record[key],
            'cardio': cardio.get(key),
            'imageEvidence': frame_matches.get((key, key), []), 'sourceParentId': src.get('imageOf'),
        }
        record['fingerprint'] = fingerprint(record)
        records[key] = record

    summary = {
        'approved': len(approved), 'screened': len(approved & screened),
        'groupCounts': dict(Counter(group['recommendation'] for group in groups.values())),
        'statusCounts': dict(Counter(record['status'] for record in records.values())),
        'mediaIssues': sum('media' in row['issues'] for row in records.values()),
        'nameIssues': sum('name' in row['issues'] for row in records.values()),
        'classificationIssues': sum('classification' in row['issues'] for row in records.values()),
        'nameOrClassificationIssues': sum(bool(row['issues'].keys() & {'name', 'classification'}) for row in records.values()),
        'cardioScopeConflicts': sum(row['scopeConflict'] for row in cardio.values()),
        'frameMatchCounts': {kind: sum(match['kind'] == kind for match in matches) for kind in ('exact', 'near')},
        'comparedRecords': len(raw), 'comparedFrames': media['frameCounts'].get('decoded', 0),
    }
    return {
        'reviewDate': findings['reviewDate'], 'firstReviewFingerprint': fingerprint(inputs['owner_review']),
        'summary': summary, 'groups': groups, 'records': records, 'cardio': cardio,
        'frameMatches': matches,
    }


def write_json_report(path, data):
    with NamedTemporaryFile(dir=path.parent, prefix='.identity-audit-', delete=False) as file:
        pending = Path(file.name)
        try:
            file.write(json_bytes(data))
            file.close()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


def write_followups(root, report, raw):
    from identity_review import read_review
    from report import REASONS, md_table

    labels = {'include': 'معتمد للترشيح', 'exclude': 'مستبعد', 'review': 'قيد المراجعة', None: 'بلا قرار'}
    cardio = report['cardio']
    header = [
        '# متابعة الكارديو في V1', '',
        'اعتمد نطاق المنتج إدراج الكارديو. الأنشطة المعتمدة هنا تنتظر عقد التتبع. تظهر بقية الحالات للمقارنة فقط.', '',
    ]
    for title, predicate in (
        ('المعتمد بانتظار عقد الكارديو', lambda row: row['status'] == 'pending_cardio_contract'),
        ('تعارضات الاستبعاد السابق مع نطاق V1', lambda row: row['scopeConflict']),
        ('تعريفات مرتبطة للمقارنة', lambda row: row['status'] == 'followup_only' and not row['scopeConflict']),
    ):
        header.extend([
            f'## {title}', '',
            md_table(['الاسم', 'معرّف المصدر', 'قرار الجولة الأولى', 'السبب السابق', 'ملاحظة التدقيق'], (
                (raw[key]['name'], key, labels[row['ownerDecision']], REASONS[row['previousReason']], row['reason'])
                for key, row in cardio.items() if predicate(row)
            )), '',
        ])
    (root / 'reports/cardio_followup.md').write_text('\n'.join(header), encoding='utf-8')
    backlog = [
        '# قائمة استكمال صور الهوية', '',
        'صور مستقلة أو بدائل تُراجع بعد حسم الهوية. [مكان تجهيز البدائل](../replacement_media/README.md).', '',
        md_table(['التمرين', 'المطلوب', 'الأدوار', 'السبب'], (
            (f"{raw[key]['name']} (`{key}`)", issue['action'], '، '.join(issue.get('roles', [])) or '—', issue['reason'])
            for key, row in report['records'].items() if (issue := row['issues'].get('media'))
        )), '',
    ]
    owner_requests = []
    for key, entry in read_review(root)['records'].items():
        decision = entry['decision'].get('media')
        if decision in ('separate_image', 'replace_image', 'needs_more_review') and key in report['records']:
            current = entry['fingerprint'] == report['records'][key]['fingerprint']
            owner_requests.append((raw[key]['name'], key, decision, 'محفوظ' if current else 'تغيرت أدلة التدقيق'))
    if owner_requests:
        backlog.extend(['## طلبات الجولة الثانية المحفوظة', '',
                        md_table(['التمرين', 'معرّف المصدر', 'قرار المالك', 'حالة الأدلة'], owner_requests), ''])
    (root / 'reports/identity_media_backlog.md').write_text('\n'.join(backlog), encoding='utf-8')


def write_audit(root=ROOT):
    inputs = read_inputs(root)
    errors = validate_inputs(inputs)
    if errors:
        raise ValueError('\n'.join(errors))
    validate_pinned_source(root, inputs['source'])
    findings = read_json(root / FINDINGS)
    media = inspect_media(root, inputs['raw']['exercises'], inputs['source']['sha256'])
    report = build_audit(inputs, findings, media, match_frames(root, media))
    write_json_report(root / REPORT, report)
    raw = {row['id']: row for row in inputs['raw']['exercises'] + inputs['raw']['variants']}
    write_followups(root, report, raw)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json_bytes(write_audit()['summary']).decode().strip())
