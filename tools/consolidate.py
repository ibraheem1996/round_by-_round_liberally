"""Apply the final curation decisions to a standalone bilingual definition catalog."""
import argparse
import csv
import sys
from collections import Counter, defaultdict
from itertools import combinations

from catalog import APP_ID, ROOT, TRACKING, build_id_map, read_inputs, read_json, validate_inputs, validate_pinned_source
from identity import REPORT, fingerprint, proposals_for, write_json_report
from identity_review import read_review as identity_choices
from media import inspect_media
from report import md_table

CATALOG = 'curated_catalog/catalog.json'
NAMES = 'curation/final_names.psv'
PLAN = 'curation/final_plan.json'
MUSCLES = {
    'chest': 'الصدر', 'back': 'الظهر', 'shoulders': 'الأكتاف', 'traps': 'الترابيس',
    'biceps': 'البايسبس', 'triceps': 'الترايسبس', 'forearms': 'السواعد', 'quads': 'الفخذ الأمامي',
    'hamstrings': 'الفخذ الخلفي', 'glutes': 'الأرداف', 'adductors': 'الفخذ الداخلي',
    'hipAbductors': 'مبعدات الورك', 'calves': 'السمانة', 'abs': 'البطن', 'lowerBack': 'أسفل الظهر',
    'neck': 'الرقبة', 'other': 'أخرى',
}
MUSCLE_MAP = {
    'chest': ['chest'], 'back': ['back', 'traps', 'lowerBack'], 'shoulders': ['shoulders'],
    'biceps': ['biceps'], 'triceps': ['triceps'], 'forearms': ['forearms'],
    'quads': ['quads'], 'hamstrings': ['hamstrings'], 'glutesAndHips': ['glutes', 'adductors', 'hipAbductors'],
    'calves': ['calves'], 'abs': ['abs'], 'other': ['other', 'neck'],
}
EQUIPMENT_LABELS = {
    'machines': ('Machines', 'أجهزة'),
    'noEquipment': ('Bodyweight / No Equipment', 'بدون أدوات'),
    'dumbbell': ('Dumbbell', 'دمبل'),
    'barbell': ('Barbell', 'بار'),
    'resistanceBand': ('Bands & Suspension', 'أشرطة مقاومة وحبال تعليق'),
    'kettlebell': ('Kettlebell', 'كيتل بيل'),
    'other': ('Other', 'أخرى'),
}
LEGACY_EQUIPMENT = {'cable': 'machines', 'smith': 'machines', 'pullupBar': 'other', 'TRX': 'resistanceBand'}
EQUIPMENT_DETAILS = {
    'noEquipment': ('Bodyweight', 'وزن الجسم'), 'dumbbell': ('Dumbbell', 'دمبل'),
    'barbell': ('Barbell', 'بار'), 'machines': ('Resistance machine', 'جهاز مقاومة'),
    'cable': ('Cable', 'كيبل'), 'smith': ('Smith machine', 'جهاز سميث'),
    'kettlebell': ('Kettlebell', 'كيتل بيل'), 'resistanceBand': ('Resistance band', 'شريط مقاومة'),
    'pullupBar': ('Pull-up bar', 'بار العقلة'), 'TRX': ('Suspension trainer', 'حبال تعليق'),
}
CARDIO_EQUIPMENT = {
    'air-bike': ('machines', 'Fan bike', 'دراجة بمروحة'),
    'exercise-bike': ('machines', 'Stationary bike', 'دراجة ثابتة'),
    'elliptical': ('machines', 'Elliptical', 'جهاز إليبتيكال'),
    'rowing-machine': ('machines', 'Rowing ergometer', 'جهاز تجديف'),
    'stair-climber': ('machines', 'Stair climber', 'جهاز صعود الدرج'),
    'treadmill-run': ('machines', 'Treadmill', 'سير كهربائي'),
    'jump-rope': ('other', 'Jump rope', 'حبل قفز'),
    'battle-rope-alternating-waves': ('other', 'Battle ropes', 'حبال قتالية'),
}
DIFFICULTIES = ('beginner', 'intermediate', 'advanced')


def display_key(value):
    return ' '.join(value.casefold().split())


def distinct(values):
    unique = {}
    for value in values:
        if value.strip():
            unique.setdefault(display_key(value), value.strip())
    return list(unique.values())


def equipment_category(value):
    """Translate categories from historical decisions into the final filter taxonomy."""
    if isinstance(value, str):
        category = LEGACY_EQUIPMENT.get(value, value)
        if category in EQUIPMENT_LABELS:
            return category
    raise ValueError(f'invalid final equipment category: {value}')


def exercise_equipment(src, proposal, plan, activity, reviewed, correction):
    key = src['id']
    original = proposal['equipment']
    if key in plan['equipmentOverrides']:
        category, english, arabic = plan['equipmentOverrides'][key]
    elif activity == 'cardio' and key in CARDIO_EQUIPMENT:
        category, english, arabic = CARDIO_EQUIPMENT[key]
    elif activity == 'cardio' and src.get('equipment') == []:
        category, (english, arabic) = 'noEquipment', EQUIPMENT_DETAILS['noEquipment']
    else:
        category = original
        english, arabic = EQUIPMENT_DETAILS.get(original, (None, None))
        english = src.get('equipmentLabel') or english

    # An equipment correction changes the filter category. The apparatus labels
    # still describe the source exercise, such as a Smith machine or a cable.
    category = correction.get('equipment', reviewed.get('equipment') or category)
    if category is None or not english or not arabic:
        raise ValueError(f'unresolved equipment or missing evidence: {key}')
    return equipment_category(category), {'en': english, 'ar': arabic}


def read_names(path):
    names = {}
    with path.open(encoding='utf-8', newline='') as handle:
        for row in csv.DictReader(handle, delimiter='|'):
            key = row['sourceId']
            if key in names or not row['nameEn'] or not row['nameAr'] or None in row:
                raise ValueError(f'invalid name definition for {key}')
            names[key] = {
                'nameEn': row['nameEn'], 'nameAr': row['nameAr'],
                'aliases': {'en': distinct(row['aliasesEn'].split(';')), 'ar': distinct(row['aliasesAr'].split(';'))},
            }
    return names


def legacy_id(identity):
    return identity['exerciseId'] or identity.get('proposedSplitId')


def original_split_id(key, identity):
    if identity.get('action') == 'merge':
        return None
    return legacy_id(identity) or 'builtin:' + key.replace('-', '_')


def choose_resolutions(raw, approved, rejected, audit, historical, plan):
    resolutions = {}
    protected = set()
    for key, decision in historical['groups'].items():
        group = audit['groups'].get(key)
        if not group:
            raise ValueError(f'owner identity decision refers to unavailable group: {key}')
        if decision['fingerprint'] != group['fingerprint']:
            raise ValueError(f'owner identity decision conflicts with current group evidence: {key}')
        choice = decision['decision']
        if choice['action'] == 'merge':
            target = choice['canonicalId']
            if target not in approved or target not in group['members']:
                raise ValueError(f'owner canonical is outside the approved catalog: {key}')
            for source in group['members']:
                if source == target:
                    continue
                entry = {'target': target, 'reason': group['reason'], 'by': 'owner_identity', 'group': key}
                if source in resolutions and resolutions[source]['target'] != target:
                    raise ValueError(f'conflicting owner merge targets for {source}')
                resolutions[source] = entry
        else:
            protected.update(frozenset(pair) for pair in combinations(group['members'], 2))

    for item in plan['editorialMerges']:
        target = item['target']
        if target not in approved:
            continue
        for key in item['sources']:
            if key in rejected or key not in approved or key in resolutions or frozenset((key, target)) in protected:
                continue
            resolutions[key] = {'target': target, 'reason': item['reason'], 'by': 'editorial', 'group': None}
    for member, resolution in resolutions.items():
        if (member not in raw or member == resolution['target'] or resolution['target'] in resolutions
                or frozenset((member, resolution['target'])) in protected):
            raise ValueError(f'conflicting merge or preserved separation: {member}')
    return resolutions, {key for pair in protected for key in pair}


def select_images(key, src, frames, visual, issue, matching, owner_photo, prior_media, preferred):
    parent = src.get('imageOf')
    image_source = parent if parent and matching else key
    candidates = [
        {field: img[field] for field in ('role', 'path', 'width', 'height')}
        for img in frames.get(image_source if matching else parent or key, []) if img['status'] == 'decoded'
    ]
    usable = candidates if not parent or matching else []
    if parent and not matching and not issue:
        issue = {'action': 'separate_image', 'roles': [], 'reason': 'تحتاج هذه النسخة المستقلة إطارات تناسب معداتها وتنفيذها.'}
    if prior_media in ('separate_image', 'replace_image', 'needs_more_review'):
        issue = {'action': prior_media, 'roles': [], 'reason': 'قرار المالك في تدقيق الهوية يطلب مراجعة الصور أو استبدالها.'}
    if owner_photo.get('status') in ('replace', 'review'):
        issue = {'action': 'replace_image' if owner_photo['status'] == 'replace' else 'needs_more_review',
                 'roles': owner_photo['replaceRoles'], 'reason': 'قرار المالك في الجولة الأولى يطلب إعادة النظر في الصور.'}
    if owner_photo.get('status') == 'static' and not issue:
        role = owner_photo['cardRole'] or next((frame['role'] for frame in usable if frame['role'] not in owner_photo['replaceRoles']), None)
        issue = {'action': 'static', 'roles': [role], 'reason': 'اختار المالك العرض بصورة ثابتة.'}
    if len(usable) < len(frames.get(image_source, [])) and not issue:
        issue = {'action': 'replace_image', 'roles': [], 'reason': 'بعض الإطارات الأصلية غير قابلة للعرض.'}
    if not usable and not issue:
        issue = {'action': 'separate_image', 'roles': [], 'reason': 'لا يوجد إطار أصلي صالح لهذا التعريف.'}
    chosen = list(usable)
    if issue:
        if issue['action'] == 'static':
            chosen = [frame for frame in usable if frame['role'] in issue['roles']][:1]
        elif issue['action'] == 'replace_image' and issue['roles']:
            chosen = [frame for frame in usable if frame['role'] not in issue['roles']]
        else:
            chosen = []
    card_role = owner_photo.get('cardRole') or preferred
    card = next((frame for frame in chosen if frame['role'] == card_role), None)
    card = card or next(iter(chosen), None)
    status = ('needs_media' if issue and (issue['action'] != 'static' or not chosen)
              else 'single_frame' if len(chosen) == 1 else 'suitable')
    return {
        'status': status, 'card': card, 'frames': chosen, 'references': candidates,
        'animationCandidate': status == 'suitable' and {'start', 'end'} <= {frame['role'] for frame in chosen}
        and visual.get('pair') not in ('needs_review', 'reject'),
        'sourceId': image_source if chosen else None, 'referenceSourceId': parent if parent and not matching else image_source,
        'matchingReason': matching, 'issue': issue,
    }


def build_definitions(inputs, audit, historical, media, names, plan, approvals=None):
    raw = {row['id']: row for row in inputs['raw']['exercises'] + inputs['raw']['variants']}
    ids = build_id_map(inputs)
    proposals = proposals_for(inputs)
    prior = inputs['owner_review']
    approved = {key for key, value in prior['decisions'].items() if value == 'include'}
    rejected = {key for key, value in prior['decisions'].items() if value == 'exclude'}
    resolutions, protected = choose_resolutions(raw, approved, rejected, audit, historical, plan)
    exclusions = {key: reason for key, reason in plan['exclusions'].items() if key in approved and key not in protected}
    approvals = {key: dict(patch, value=dict(patch.get('value', {}))) for key, patch in (approvals or {}).items()}
    for key, patch in approvals.items():
        if key not in raw:
            raise ValueError(f'unknown final correction target: {key}')
        value = patch['value']
        if 'equipment' in value:
            if value['equipment'] is None:
                del value['equipment']
            else:
                value['equipment'] = equipment_category(value['equipment'])
        if patch.get('exclude'):
            exclusions[key] = 'استبعاد اعتمده المالك من المعرض النهائي.'
        for member in patch.get('splitSources', []):
            if member not in resolutions or resolutions[member]['target'] != key or member not in approved or member not in names:
                raise ValueError(f'cannot restore {member} as an independent definition')
            del resolutions[member]

    kept = approved - resolutions.keys() - exclusions.keys()
    if not kept or not kept <= names.keys():
        raise ValueError('missing bilingual definitions: ' + ', '.join(sorted(kept - names.keys())))
    app_ids = {key: legacy_id(ids[key]) or 'builtin:' + key.replace('-', '_') for key in kept}
    if len(set(app_ids.values())) != len(app_ids) or any(not APP_ID.fullmatch(value) for value in app_ids.values()):
        raise ValueError('canonical app IDs must be unique and stable')

    aliases_by_target = defaultdict(list)
    source_map = {}
    for key, src in raw.items():
        resolution = resolutions.get(key)
        linked = resolution['target'] if resolution else key if key in kept else None
        linked = linked if linked in kept else None
        reason = resolution['reason'] if resolution else exclusions.get(key)
        if resolution and not linked:
            reason = f"المعرّف مرتبط بتعريف مستبعد من النتيجة الحالية. {resolution['reason']}"
        state = (
            'merged_alias' if resolution and 'imageOf' in src and linked else
            'merged_definition' if resolution and linked else 'kept' if linked else
            'excluded' if key in exclusions or resolution or key in rejected else 'out_of_scope'
        )
        source_map[key] = {
            'sourceName': src['name'], 'previousDecision': prior['decisions'].get(key),
            'status': state, 'canonicalSourceId': linked, 'canonicalId': app_ids.get(linked),
            'legacyId': legacy_id(ids[key]), 'reason': reason or (
                'استبعاد محفوظ في مراجعة المالك.' if key in rejected else None
            ),
            'identityGroup': resolution['group'] if resolution else None,
            'mergeTarget': resolution['target'] if resolution else None,
            'decidedBy': resolution['by'] if resolution else 'owner_final' if key in approvals and key in exclusions
            else 'editorial' if key in exclusions else None,
        }
        if resolution and linked:
            authored = names.get(key, {}).get('aliases', {})
            english = plan['mergeAliases'].get(key, distinct([src['name'], *authored.get('en', [])]))
            aliases_by_target[linked].append({
                'sourceId': key, 'sourceName': src['name'], 'kind': state, 'legacyId': legacy_id(ids[key]),
                'reason': reason, 'decidedBy': resolution['by'], 'previousDecision': prior['decisions'].get(key),
                'aliases': {'en': english, 'ar': authored.get('ar', [])},
                'canRestore': key in approved and key in names and original_split_id(key, ids[key]) is not None,
            })

    exercise_rows = []
    for key in sorted(kept):
        src, proposal, name = raw[key], proposals[key], names[key]
        activity = 'cardio' if key in audit['cardio'] else 'strength'
        patch = approvals.get(key, {})
        correction = patch.get('value', {})
        reviewed = historical['records'].get(key, {})
        if reviewed and reviewed['fingerprint'] != audit['records'].get(key, {}).get('fingerprint'):
            raise ValueError(f'owner record decision conflicts with current evidence: {key}')
        review = reviewed.get('decision', {})
        issues = audit['records'].get(key, {}).get('issues', {})
        merged = aliases_by_target[key]
        name_ar = correction.get('nameAr', name['nameAr'])
        name_en = correction.get('nameEn', name['nameEn'])
        if review.get('name') == 'reject' and not correction.get('nameEn'):
            if display_key(name_en) == display_key(issues['name']['proposed']):
                name_en = src['name']
        if review.get('name') == 'approve' and display_key(name_en) != display_key(issues['name']['proposed']):
            if not correction.get('nameEn'):
                name_en = issues['name']['proposed']
        approved_fields = issues['classification'] if review.get('classification') == 'approve' else {}
        equipment, equipment_detail = exercise_equipment(src, proposal, plan, activity, approved_fields, correction)
        muscle_reason = None
        if activity == 'cardio':
            muscle = tracking = None
        else:
            old_muscle = next(iter(proposal['primaryMuscles']), None)
            fallback = MUSCLE_MAP.get(old_muscle, [None])[0]
            muscle, muscle_reason = plan['muscleOverrides'].get(key, [fallback, None])
            if 'primaryMuscles' in approved_fields:
                owner_muscle = approved_fields['primaryMuscles'][0]
                if not muscle_reason or owner_muscle != old_muscle:
                    muscle = MUSCLE_MAP[owner_muscle][0]
                muscle_reason = 'اعتماد صريح من المالك في تدقيق الهوية.'
            if review.get('classification') == 'reject' and key in plan['muscleOverrides']:
                raise ValueError(f'curated classification for {key} conflicts with rejected owner proposal')
            if 'muscle' in correction:
                muscle, muscle_reason = correction['muscle'], 'تصحيح المالك بعد المراجعة النهائية.'
            tracking = plan['trackingOverrides'].get(key, proposal['trackingType'])
            if muscle not in MUSCLES or tracking not in TRACKING:
                raise ValueError(f'unresolved strength classification: {key}')
        prior_issue = issues.get('media')
        matching = plan['matchingVariantImages'].get(key)
        issue = plan['mediaOverrides'].get(key) or (None if matching else prior_issue)
        if patch.get('image'):
            issue = {'action': 'needs_more_review', 'roles': [], 'reason': 'الصورة لا تمثّل التمرين وفق المراجعة النهائية.'}
        level, citation = plan['difficulty'].get(key, [None, None])
        proposed_media = select_images(
            key, src, media['exercises'], inputs['visual_review'].get(key, {}), issue, matching,
            prior['media'].get(key, {}), review.get('media'), plan['preferredRoles'].get(key),
        )
        active_aliases = {
            lang: distinct([*name['aliases'][lang], *(value for row in merged for value in row['aliases'][lang])])
            for lang in ('ar', 'en')
        }
        if name_ar != name['nameAr']:
            active_aliases['ar'] = distinct([*active_aliases['ar'], name['nameAr']])
        if name_en != name['nameEn']:
            active_aliases['en'] = distinct([*active_aliases['en'], name['nameEn']])
        exercise_rows.append({
            'sourceId': key, 'exerciseId': app_ids[key], 'nameAr': name_ar, 'nameEn': name_en,
            'aliases': {lang: [item for item in values if display_key(item) != display_key(name_ar if lang == 'ar' else name_en)]
                        for lang, values in active_aliases.items()},
            'activity': activity, 'cardioStatus': 'pending_cardio_contract' if activity == 'cardio' else None,
            'primaryMuscle': muscle, 'muscleRationale': muscle_reason, 'equipment': equipment,
            'equipmentDetail': equipment_detail,
            'trackingType': tracking, 'difficulty': level, 'difficultyReference': citation,
            'sourceDifficulty': src.get('level'), 'media': proposed_media, 'merged': merged,
        })

    for field in ('nameAr', 'nameEn'):
        by_name = {display_key(row[field]): row['sourceId'] for row in exercise_rows}
        if len(by_name) != len(exercise_rows):
            duplicates = Counter(display_key(row[field]) for row in exercise_rows)
            raise ValueError(f'duplicate {field}: ' + ', '.join(key for key, n in duplicates.items() if n > 1))
        lang = 'ar' if field == 'nameAr' else 'en'
        # A search alias must never consume a different exercise's canonical display name.
        for row in exercise_rows:
            row['aliases'][lang] = [
                alias for alias in row['aliases'][lang]
                if by_name.get(display_key(alias), row['sourceId']) == row['sourceId']
            ]

    app_map = {}
    for key, row in source_map.items():
        old_id = row['legacyId']
        new_id = row['canonicalId']
        if not old_id:
            continue
        existing = app_map.setdefault(old_id, {'canonicalId': None, 'sourceIds': []})
        existing['sourceIds'].append(key)
        if new_id:
            if existing['canonicalId'] not in (None, new_id):
                raise ValueError(f'ambiguous app ID redirect: {old_id}')
            existing['canonicalId'] = new_id
    exercise_rows.sort(key=lambda row: (display_key(row['nameEn']), row['exerciseId']))
    summary = {
        'startedFrom': len(approved), 'definitions': len(exercise_rows),
        'mergedAliases': sum(row['status'] == 'merged_alias' for row in source_map.values()),
        'mergedDefinitions': sum(row['status'] == 'merged_definition' for row in source_map.values()),
        'mergedFromApproved': sum(key in approved and row['status'].startswith('merged_') for key, row in source_map.items()),
        'editorialExclusions': len(exclusions),
        'images': dict(Counter(row['media']['status'] for row in exercise_rows)),
        'activities': dict(Counter(row['activity'] for row in exercise_rows)),
        'verifiedDifficulty': sum(row['difficulty'] is not None for row in exercise_rows),
    }
    return {
        'schemaVersion': 1, 'catalogStage': 'curated_definitions', 'educationalContent': 'deferred',
        'summary': summary, 'taxonomy': {'muscles': MUSCLES, 'previousMuscleMap': MUSCLE_MAP,
                                        'equipment': {key: list(labels) for key, labels in EQUIPMENT_LABELS.items()}},
        'exercises': exercise_rows, 'sourceIdMap': source_map, 'legacyAppIdMap': app_map,
        'exclusions': exclusions, 'references': plan['references'], 'appliedCorrections': approvals,
    }


def load_curation(root):
    inputs = read_inputs(root)
    errors = validate_inputs(inputs)
    if errors:
        raise ValueError('\n'.join(errors))
    validate_pinned_source(root, inputs['source'])
    audit = read_json(root / REPORT)
    if audit['firstReviewFingerprint'] != fingerprint(inputs['owner_review']):
        raise ValueError('regenerate the identity audit after changing the first review')
    media = inspect_media(root, inputs['raw']['exercises'], inputs['source']['sha256'])
    return inputs, audit, identity_choices(root), media, read_names(root / NAMES), read_json(root / PLAN)


def read_curated(root):
    path = root / CATALOG
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError('the curated catalog must be inside curated_catalog/')
    return read_json(path) if path.is_file() else None


def write_curated(root, catalog, approval=None):
    current = dict(catalog, approval=approval)
    outputs = {
        'final_single_frame.md': ('التمارين ذات الصورة الثابتة', 'single_frame'),
        'final_image_backlog.md': ('التمارين التي تحتاج معالجة الصور', 'needs_media'),
    }
    for file, (heading, status) in outputs.items():
        rows = []
        for exercise in current['exercises']:
            media = exercise['media']
            if media['status'] == status:
                issue = media['issue'] or {}
                card = media['card']
                rows.append((exercise['nameAr'], exercise['sourceId'], card['path'] if card else '—',
                             '، '.join(issue.get('roles', [])) or '—', issue.get('reason', 'إطار صالح للبطاقة.')))
        table = md_table(['التمرين', 'المصدر', 'البطاقة الحالية', 'الإطارات المطلوبة', 'السبب'], rows)
        (root / 'reports' / file).write_text(f'# {heading}\n\n{len(rows)} سجلًا.\n\n{table}\n', encoding='utf-8')
    edits = [
        (key, value['sourceName'], value['status'], value['canonicalSourceId'], value['reason'])
        for key, value in current['sourceIdMap'].items() if value['status'].startswith('merged_') or key in current['exclusions']
    ]
    table = md_table(['المصدر', 'الاسم الأصلي', 'العملية', 'التعريف الأساسي', 'السبب'], edits)
    (root / 'reports/final_consolidation.md').write_text(f'# تطبيق تنظيف الكتالوج\n\n{table}\n', encoding='utf-8')
    write_json_report(root / CATALOG, current)
    return current


def main(root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    existing = read_curated(root) or {}
    catalog = build_definitions(*load_curation(root), approvals=existing.get('appliedCorrections'))
    current = write_curated(root, catalog, existing.get('approval'))
    for key, value in current['summary'].items():
        print(f'{key}: {value}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(str(error))
