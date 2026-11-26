"""Validate the review inputs and build the approved app-only catalog payload."""
import argparse
import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory

from media import FRAME_ROLES, inspect_media, review_status, source_path
from owner_review import DECISIONS, effective_decision, owner_photo_selection, read_owner_review

ROOT = Path(__file__).resolve().parents[1]
MUSCLES = frozenset(
    'chest back shoulders biceps triceps forearms quads hamstrings glutesAndHips calves abs other'.split()
)
EQUIPMENT = frozenset(
    'noEquipment dumbbell barbell machines cable smith kettlebell resistanceBand pullupBar TRX'.split()
)
TRACKING = frozenset('weightReps repsOnly bodyweightAddedReps assistedReps durationOptionalWeight'.split())
CONTENT_STATES = frozenset('content_ready content_needs_review content_missing_source out_of_scope inherits_canonical'.split())
VARIANT_ACTIONS = frozenset('merge split compare_split compare_alias exclude'.split())
APP_ID = re.compile(r'builtin:[a-z0-9]+(?:_[a-z0-9]+)*\Z')
TEXT_FIELDS = ('nameAr', 'nameEn', 'descriptionAr', 'descriptionEn')
STEP_FIELDS = ('instructionsAr', 'instructionsEn')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON key: {key}')
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_object)


def json_bytes(document):
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode()


def normalize(text):
    folded = unicodedata.normalize('NFC', text).casefold()
    return ' '.join(folded.split())


def unique_names(values):
    seen = set()
    result = []
    for value in values:
        key = normalize(value)
        if key not in seen:
            result.append(value)
            seen.add(key)
    return result


def index_sources(records):
    index = {row['id']: row for row in records}
    if len(index) != len(records):
        raise ValueError('duplicate original ID')
    return index


def read_inputs(root=ROOT):
    paths = ['decisions', 'content_drafts', 'references', 'source', 'visual_review']
    inputs = {key: read_json(root / 'curation' / f'{key}.json') for key in paths}
    inputs['raw'] = read_json(root / 'exercises.json')
    inputs['owner_review'] = read_owner_review(root, inputs['raw'])
    return inputs


def validate_content(draft):
    def present(value):
        return isinstance(value, str) and bool(value.strip())

    for key in TEXT_FIELDS:
        if not present(draft.get(key)):
            raise ValueError(f'missing {key}')
    for key in STEP_FIELDS:
        steps = draft.get(key)
        if not isinstance(steps, list) or not steps or not all(map(present, steps)):
            raise ValueError(f'missing or invalid {key}')
    if len(draft['instructionsAr']) != len(draft['instructionsEn']):
        raise ValueError('instruction arrays must align in both languages')
    aliases = draft.get('aliases')
    if not isinstance(aliases, dict) or set(aliases) != {'ar', 'en'}:
        raise ValueError('missing bilingual aliases')
    for locale in ('ar', 'en'):
        if not isinstance(aliases[locale], list) or not all(map(present, aliases[locale])):
            raise ValueError(f'invalid aliases for {locale}')


def validate_inputs(inputs):
    raw = inputs['raw']
    bases = index_sources(raw['exercises'])
    variants = index_sources(raw['variants'])
    decisions = inputs['decisions']
    errors = []
    owner_state = decisions.get('reviewState')
    if owner_state not in {'pending_owner_review', 'approved'}:
        errors.append('invalid owner review state')
    if len(bases) != raw['count'] or bases.keys() & variants.keys():
        errors.append('source count or ID namespaces disagree')
    if decisions['exercises'].keys() != bases.keys() or decisions['variants'].keys() != variants.keys():
        return errors + ['curation IDs must cover exactly all source records']
    used_ids = set()
    refs = inputs['references']
    for collection in ('exercises', 'variants'):
        for key, row in decisions[collection].items():
            if row['decision'] not in DECISIONS or not row['reason']:
                errors.append(f'{key}: invalid decision or missing reason')
            muscles = row['primaryMuscles']
            if len(muscles) > 2 or len(muscles) != len(set(muscles)) or set(muscles) - MUSCLES:
                errors.append(f'{key}: invalid primaryMuscles')
            if len(muscles) == 2:
                approval = row.get('secondPrimaryApproval', {})
                if not approval.get('approvedBy') or not approval.get('reason') or not approval.get('referenceIds'):
                    errors.append(f'{key}: approved second primary requires reason, reviewer and evidence')
                if set(approval.get('referenceIds', [])) - refs.keys():
                    errors.append(f'{key}: unknown second-primary reference')
            if row['equipment'] is not None and row['equipment'] not in EQUIPMENT:
                errors.append(f'{key}: invalid equipment')
            if row['trackingType'] is not None and row['trackingType'] not in TRACKING:
                errors.append(f'{key}: invalid tracking type')
            if row['contentStatus'] not in CONTENT_STATES:
                errors.append(f'{key}: invalid content state')
            if set(row.get('referenceIds', [])) - refs.keys():
                errors.append(f'{key}: unknown content reference')
            proposal = row.get('secondPrimaryProposal')
            if proposal:
                if proposal['muscle'] not in MUSCLES or proposal['muscle'] in muscles or not proposal['reason']:
                    errors.append(f'{key}: invalid second-primary proposal')
                if set(proposal.get('referenceIds', [])) - refs.keys():
                    errors.append(f'{key}: unknown second-primary proposal reference')
            alias = collection == 'variants' and row['action'] == 'merge'
            if not alias:
                for app_id in filter(None, (row.get('appId'), row.get('proposedSplitId'))):
                    if not APP_ID.fullmatch(app_id) or app_id in used_ids:
                        errors.append(f'{key}: invalid or duplicate app ID {app_id}')
                    used_ids.add(app_id)
            if row['decision'] == 'include' and not alias:
                if not row.get('appId') or not muscles or not row['trackingType'] or row.get('equipmentNeedsDecision'):
                    errors.append(f'{key}: included entry has unresolved classification')
            if row['contentStatus'] == 'content_ready' and (not row.get('referenceIds') or key not in inputs['content_drafts']):
                errors.append(f'{key}: ready content needs documented evidence and text')
            if collection == 'variants':
                parent = row.get('parentSourceId')
                if parent not in bases or parent != variants[key].get('imageOf'):
                    errors.append(f'{key}: invalid variant parent')
                elif alias:
                    canonical = decisions['exercises'][parent]
                    if row['appId'] != canonical['appId'] or row['decision'] != canonical['decision']:
                        errors.append(f'{key}: alias must resolve to its canonical source ID and decision')
                    if variants[key].get('equipment') and variants[key]['equipment'] != bases[parent]['equipment']:
                        errors.append(f'{key}: an equipment-changing variant cannot inherit the canonical ID')
                elif row['action'] not in VARIANT_ACTIONS:
                    errors.append(f'{key}: unsupported variant action')
                elif row['action'] in {'compare_split', 'compare_alias'} and row['decision'] != 'review':
                    errors.append(f'{key}: unresolved variant must remain in review')
    if inputs['visual_review'].keys() - bases.keys():
        errors.append('visual review refers to an unknown base ID')
    for key, review in inputs['visual_review'].items():
        if key not in bases:
            continue
        original_roles = set(bases[key]['frames'])
        accepted = review.get('acceptedRoles', [])
        replacements = review.get('replaceRoles', [])
        if len(accepted) != len(set(accepted)) or (set(accepted) | set(replacements)) - original_roles:
            errors.append(f'{key}: visual review references invalid roles')
        if set(accepted) & set(replacements) or not review.get('note'):
            errors.append(f'{key}: visual review accepts an item marked for replacement or lacks a note')
        if review.get('pair') not in {'consistent', 'static', 'reject', 'needs_review'}:
            errors.append(f'{key}: invalid visual pair status')
    for key, draft in inputs['content_drafts'].items():
        if key not in bases and key not in variants:
            errors.append(f'{key}: content without a source')
        try:
            validate_content(draft)
        except ValueError as error:
            errors.append(f'{key}: {error}')
    return errors


def validate_pinned_source(root, snapshot):
    for relative, expected in snapshot['sha256'].items():
        if relative.startswith('images/'):
            path = source_path(root, relative)
        elif relative in {'.gitignore', 'LICENSE', 'README.md', 'exercises.csv', 'exercises.json', 'preview.jpg'}:
            path = root / relative
        else:
            raise ValueError(f'unexpected source path in snapshot: {relative}')
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f'original differs from pinned snapshot: {relative}')


def build_id_map(inputs):
    raw = inputs['raw']
    review = inputs['decisions']
    variants_by_parent = {}
    for variant in raw['variants']:
        row = review['variants'][variant['id']]
        variants_by_parent.setdefault(variant['imageOf'], []).append((variant, row))
    records = {}
    for src in raw['exercises']:
        key = src['id']
        row = review['exercises'][key]
        matches = variants_by_parent.get(key, [])
        suppressed = {
            normalize(variant['name']) for variant, vr in matches
            if vr['action'] in {'split', 'compare_split', 'compare_alias', 'exclude'}
        }
        merged = [variant['name'] for variant, vr in matches if vr['action'] == 'merge']
        aliases = [a for a in src['aliases'] if normalize(a) not in suppressed]
        aliases.extend(merged)
        aliases.extend(inputs['content_drafts'].get(key, {}).get('aliases', {}).get('en', []))
        aliases = unique_names(aliases)
        records[key] = {
            'exerciseId': row['appId'], 'decision': row['decision'],
            'sourceName': src['name'], 'sourceAliases': src['aliases'],
            'searchAliasesEn': [name for name in aliases if normalize(name) not in suppressed],
            'searchAliasesAr': inputs['content_drafts'].get(key, {}).get('aliases', {}).get('ar', []),
        }
    for variant in raw['variants']:
        key = variant['id']
        row = review['variants'][key]
        records[key] = {
            'exerciseId': row['appId'], 'decision': row['decision'], 'sourceName': variant['name'],
            'parentSourceId': row['parentSourceId'], 'action': row['action'],
            'proposedSplitId': row.get('proposedSplitId'),
        }
    return records


def inclusion_issue(row, owner):
    if row.get('action') == 'merge':
        if effective_decision(owner, row['parentSourceId']) != 'include':
            return 'canonical exercise needs explicit acceptance'
        return None
    if row.get('parentSourceId') and row['action'] != 'split':
        return 'variant identity is unresolved'
    if not row.get('appId') or not row['primaryMuscles'] or not row['trackingType'] or row.get('equipmentNeedsDecision'):
        return 'included entry has unresolved classification'
    return None


def release_decisions(inputs):
    """Resolve explicit owner decisions without overwriting the recommendation rows."""
    owner = inputs['owner_review']
    resolved = {'reviewState': inputs['decisions']['reviewState']}
    for collection in ('exercises', 'variants'):
        rows = resolved[collection] = {}
        for key, recommendation in inputs['decisions'][collection].items():
            decision = effective_decision(owner, key)
            if decision == 'review':
                raise ValueError(f'{key}: decision is still under review')
            row = rows[key] = dict(recommendation, decision=decision)
            if decision == 'include':
                issue = inclusion_issue(row, owner)
                if issue:
                    raise ValueError(f'{key}: {issue}')
            elif row.get('parentSourceId'):
                row.update(action='exclude', appId=None)
    return resolved


def build_payload(inputs, media, version):
    """Return release JSON and its deduplicated original frame provenance."""
    if inputs['decisions']['reviewState'] != 'approved':
        raise ValueError('owner review pending; release is blocked')
    errors = validate_inputs(inputs)
    if errors:
        raise ValueError('\n'.join(errors))
    if not version or not version.strip():
        raise ValueError('catalog version required')
    inputs = dict(inputs, decisions=release_decisions(inputs))
    ids = build_id_map(inputs)
    drafts = inputs['content_drafts']
    decisions = inputs['decisions']
    snapshot = inputs['source']
    assets = {}
    entries = []
    display_names = {'ar': set(), 'en': set()}
    for collection in ('exercises', 'variants'):
        for key, row in decisions[collection].items():
            if row['decision'] == 'review':
                raise ValueError(f'{key}: decision is still under review')
            if row['decision'] == 'exclude' or row.get('action') == 'merge':
                continue
            if row['contentStatus'] != 'content_ready':
                raise ValueError(f'{key}: approved bilingual content is required')
            draft = drafts[key]
            validate_content(draft)
            entry = {field: draft[field] for field in (*TEXT_FIELDS, *STEP_FIELDS)}
            for lang, names in display_names.items():
                name = normalize(entry['name' + lang.title()])
                if name in names:
                    raise ValueError(f'{key}: duplicate basic name for {lang}')
                names.add(name)
            record = ids[key]
            entry.update(
                exerciseId=row['appId'], source='builtIn', trackingType=row['trackingType'],
                primaryMuscles=row['primaryMuscles'], equipment=row['equipment'],
                aliases={
                    'ar': unique_names(record.get('searchAliasesAr', draft['aliases']['ar'])),
                    'en': unique_names(record.get('searchAliasesEn', draft['aliases']['en'])),
                },
                imageRef=None, frames=[],
            )
            visual = inputs['owner_review']['media'].get(key, {})
            frames = media['exercises'].get(key, [])
            selected_roles, animation = owner_photo_selection(frames, visual)
            for frame in frames:
                if frame['role'] not in selected_roles:
                    continue
                path = frame['path']
                if frame['role'] not in FRAME_ROLES or frame['sha256'] != snapshot['sha256'].get(path):
                    raise ValueError(f'{key}: asset lacks valid original provenance')
                assets[path] = {
                    'sourceId': key, 'originPath': path, 'license': snapshot['declaredLicense'],
                    **{k: frame[k] for k in ('role', 'sha256', 'width', 'height')},
                }
                entry['frames'].append({'role': frame['role'], 'path': path})
            entry['animationStatus'] = animation
            if entry['frames']:
                card = visual.get('cardRole') or entry['frames'][0]['role']
                entry['imageRef'] = next(frame['path'] for frame in entry['frames'] if frame['role'] == card)
            entries.append(entry)
    if not entries:
        raise ValueError('empty release catalog')
    entries.sort(key=lambda entry: entry['exerciseId'])
    return {'schemaVersion': 1, 'catalogVersion': version, 'exercises': entries}, assets


def command():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('check', 'release'))
    parser.add_argument('--version')
    args = parser.parse_args()
    inputs = read_inputs()
    errors = validate_inputs(inputs)
    if errors:
        raise ValueError('\n'.join(errors))
    if args.mode == 'release' and inputs['decisions']['reviewState'] != 'approved':
        raise ValueError('owner review pending; release is blocked')
    validate_pinned_source(ROOT, inputs['source'])
    media = inspect_media(ROOT, inputs['raw']['exercises'], inputs['source']['sha256'])
    if args.mode == 'check':
        for key, frames in media['exercises'].items():
            review_status(frames, inputs['visual_review'].get(key, {}))
        print(f"{inputs['raw']['count']} exercises, {len(inputs['raw']['variants'])} variants; {media['frameCounts']}")
        return
    payload, assets = build_payload(inputs, media, args.version)
    dist = ROOT / 'dist'
    if dist.is_symlink() or (dist.exists() and (not dist.is_dir() or any(dist.iterdir()))):
        raise ValueError('release requires an empty output tree; existing files were preserved')
    parts = {
        'catalog.json': json_bytes(payload),
        'asset_provenance.json': json_bytes({
            'source': inputs['source']['repository'], 'upstreamCommit': inputs['source']['upstreamCommit'],
            'sourceSnapshotVersion': inputs['source']['snapshotVersion'],
            'sourceJsonSha256': inputs['source']['sha256']['exercises.json'], 'assets': assets,
        }),
        'SOURCE_LICENSE.txt': (ROOT / 'LICENSE').read_bytes(),
    }
    for name, asset in assets.items():
        file = source_path(ROOT, name)
        raw = file.read_bytes()
        if hashlib.sha256(raw).hexdigest() != asset['sha256']:
            raise ValueError(f'asset changed during release: {name}')
        parts[name] = raw
    with TemporaryDirectory(prefix='.catalog-build-', dir=ROOT) as staging:
        package = Path(staging) / 'dist'
        package.mkdir()
        for name, data in parts.items():
            target = package / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        package.rename(dist)
    print(f"{len(payload['exercises'])} exercises; {len(assets)} original frames")


if __name__ == '__main__':
    try:
        command()
    except (OSError, ValueError) as error:
        sys.exit(str(error))
