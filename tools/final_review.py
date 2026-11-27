"""Save final feedback and apply structured corrections only on explicit approval."""
import fcntl
import os

from catalog import read_json
from consolidate import EQUIPMENT_LABELS, MUSCLES, build_definitions, equipment_category, load_curation, read_curated, write_curated
from identity import fingerprint
from owner_review import EditConflict, save_review_entry

ISSUES = ('general', 'name', 'classification', 'merge', 'image', 'exclude')


def draft_path(root):
    path = root / 'curation' / 'final_review.json'
    if path.parent.is_symlink() or path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('final review must be a regular curation file')
    return path


def read_drafts(root):
    path = draft_path(root)
    if not path.exists():
        return {'entries': {}}
    drafts = read_json(path)
    if not isinstance(drafts, dict) or set(drafts) != {'entries'} or not isinstance(drafts['entries'], dict):
        raise ValueError('invalid final review file')
    return drafts


def final_state(root):
    catalog = read_curated(root)
    drafts = read_drafts(root)['entries']
    applied = ((catalog or {}).get('approval') or {}).get('reviewed', {})
    pending = sorted(key for key, entry in drafts.items() if fingerprint(entry) != applied.get(key))
    unresolved = [key for key in pending if needs_resolution(drafts[key])]
    draft_equipment = {
        row['sourceId']: saved_draft_equipment(row, drafts[row['sourceId']])
        for row in (catalog or {}).get('exercises', [])
        if 'equipment' in drafts.get(row['sourceId'], {}).get('value', {})
    }
    revision = fingerprint(catalog) if catalog else None
    return {'catalog': catalog, 'drafts': drafts, 'pending': pending, 'unresolved': unresolved, 'revision': revision,
            'draftEquipment': draft_equipment,
            'token': fingerprint([revision, drafts])}


def saved_draft_equipment(row, draft):
    value = draft['value']['equipment']
    return row['equipment'] if value is None else equipment_category(value)


def needs_resolution(entry):
    issue = entry['issue']
    return (
        issue == 'name' and not entry['value'].keys() & {'nameAr', 'nameEn'}
        or issue == 'classification' and not entry['value'].keys() & {'muscle', 'equipment'}
        or issue == 'merge' and not entry['splitSources']
    )


def validate_draft(row, entry):
    if not isinstance(entry, dict) or set(entry) != {'value', 'exclude', 'image', 'splitSources', 'issue', 'note'}:
        raise ValueError('invalid final correction')
    if (not isinstance(entry['note'], str) or len(entry['note']) > 1500
            or type(entry['exclude']) is not bool or type(entry['image']) is not bool or entry['issue'] not in ISSUES):
        raise ValueError('invalid final review note or flags')
    value = entry['value']
    if not isinstance(value, dict) or value.keys() - {'nameAr', 'nameEn', 'muscle', 'equipment'}:
        raise ValueError('invalid final correction fields')
    for field in ('nameAr', 'nameEn'):
        if field not in value:
            continue
        name = value[field]
        if not isinstance(name, str) or not name.strip() or len(name) > 150:
            raise ValueError('invalid final display name')
        if field == 'nameAr' and not any('\u0600' <= char <= '\u06ff' and char.isalpha() for char in name):
            raise ValueError('the Arabic display name needs Arabic text')
        if field == 'nameEn' and not any(char.isascii() and char.isalpha() for char in name):
            raise ValueError('the English display name needs English text')
    if row['activity'] == 'cardio' and 'muscle' in value:
        raise ValueError('cardio does not use a primary muscle')
    if 'muscle' in value and (not isinstance(value['muscle'], str) or value['muscle'] not in MUSCLES):
        raise ValueError('invalid primary muscle')
    if 'equipment' in value:
        if not isinstance(value['equipment'], str) or value['equipment'] not in EQUIPMENT_LABELS:
            raise ValueError('invalid equipment category')
    splits = entry['splitSources']
    available = {item['sourceId'] for item in row['merged'] if item['canRestore']}
    if (not isinstance(splits, list) or any(not isinstance(key, str) or key not in available for key in splits)
            or len(splits) != len(set(splits))):
        raise ValueError('this merged source has no independent definition to restore')
    if not any((value, splits, entry['exclude'], entry['image'], entry['note'].strip())):
        raise ValueError('choose a correction or write a note')


def save_draft(root, payload):
    if not isinstance(payload, dict) or set(payload) != {'id', 'previous', 'revision', 'entry'}:
        raise ValueError('invalid final review request')
    state = final_state(root)
    key = payload['id']
    if not isinstance(key, str) or not state['catalog'] or payload['revision'] != state['revision']:
        raise EditConflict('the curated catalog changed; reload the gallery')
    row = next((item for item in state['catalog']['exercises'] if item['sourceId'] == key), None)
    if not row:
        raise ValueError('unknown curated definition')
    if payload['entry'] is not None:
        validate_draft(row, payload['entry'])

    def read_current():
        if fingerprint(read_curated(root)) != state['revision']:
            raise EditConflict('the curated catalog changed; reload the gallery')
        return read_drafts(root)

    save_review_entry(draft_path(root), read_current, 'entries', key, payload['previous'], payload['entry'])
    return final_state(root)


def approve_final(root, payload):
    if not isinstance(payload, dict) or set(payload) != {'token'}:
        raise ValueError('invalid final approval request')
    directory = os.open(draft_path(root).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        state = final_state(root)
        previous = state['catalog']
        if not previous or payload['token'] != state['token']:
            raise EditConflict('the gallery review changed; reload before approval')
        if state['unresolved']:
            raise ValueError('تحتاج بعض الملاحظات إلى تصحيح محدد قبل الاعتماد النهائي.')
        if not state['pending'] and previous.get('approval'):
            return state
        rows = {row['sourceId']: row for row in previous['exercises']}
        applied = dict(previous['appliedCorrections'])
        for key in state['pending']:
            draft = state['drafts'][key]
            if key not in rows:
                raise EditConflict('the target of a final correction is no longer in the gallery')
            if key in state['draftEquipment']:
                draft = dict(draft, value=dict(draft['value'], equipment=state['draftEquipment'][key]))
            validate_draft(rows[key], draft)
            prior = applied.get(key, {})
            patch = {
                'value': dict(prior.get('value', {}), **draft['value']),
                'exclude': draft['exclude'] or prior.get('exclude', False),
                'image': draft['image'] or prior.get('image', False),
                'splitSources': list(dict.fromkeys([*prior.get('splitSources', []), *draft['splitSources']])),
            }
            if any(patch.values()):
                applied[key] = patch
        candidate = build_definitions(*load_curation(root), approvals=applied)
        approval = {'by': 'owner', 'reviewed': {key: fingerprint(entry) for key, entry in state['drafts'].items()}}
        write_curated(root, candidate, approval)
        return final_state(root)
    finally:
        os.close(directory)
