"""Persist the owner's second-round review separately from catalog and media approvals."""
from catalog import read_json
from identity import REPORT, fingerprint
from owner_review import EditConflict, read_owner_review, save_review_entry

GROUP_DECISIONS = ('merge', 'keep_separate', 'needs_more_review')
PROPOSAL_DECISIONS = ('approve', 'reject', 'needs_more_review')
MEDIA_DECISIONS = ('separate_image', 'replace_image', 'needs_more_review', 'no_action')


def review_path(root):
    path = root / 'curation' / 'identity_review.json'
    if path.parent.is_symlink() or path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('identity review must be a regular file in curation/')
    return path


def read_review(root):
    path = review_path(root)
    if not path.exists():
        return {'groups': {}, 'records': {}}
    value = read_json(path)
    if not isinstance(value, dict) or set(value) != {'groups', 'records'}:
        raise ValueError('invalid identity review sections')
    for entries in value.values():
        if not isinstance(entries, dict):
            raise ValueError('invalid identity review entries')
        for item in entries.values():
            if (not isinstance(item, dict) or set(item) != {'fingerprint', 'decision'}
                    or not isinstance(item['fingerprint'], str) or not isinstance(item['decision'], dict)):
                raise ValueError('invalid saved identity review')
    return value


def read_identity(root, raw):
    path = root / REPORT
    if not path.exists():
        return {'audit': None, 'review': read_review(root), 'stale': False}
    audit = read_json(path)
    owner = read_owner_review(root, raw)
    return {
        'audit': audit, 'review': read_review(root), 'ownerDecisions': owner['decisions'],
        'stale': audit['firstReviewFingerprint'] != fingerprint(owner),
    }


def validate_decision(section, target, decision, approved_bases):
    if not isinstance(decision, dict) or not isinstance(decision.get('note'), str) or len(decision['note']) > 1500:
        raise ValueError('invalid identity review note')
    if section == 'groups':
        if set(decision) != {'action', 'canonicalId', 'note'} or decision['action'] not in GROUP_DECISIONS:
            raise ValueError('invalid identity group decision')
        canonical = decision['canonicalId']
        if decision['action'] == 'merge':
            if not isinstance(canonical, str) or canonical not in target['members'] or canonical not in approved_bases:
                raise ValueError('merging requires an already accepted original in the group')
        elif canonical is not None:
            raise ValueError('only a merge can specify a canonical ID')
        return

    fields = {'name', 'classification', 'media', 'note'}
    if set(decision) != fields:
        raise ValueError('invalid identity record decision')
    for key, valid in (('name', PROPOSAL_DECISIONS), ('classification', PROPOSAL_DECISIONS), ('media', MEDIA_DECISIONS)):
        if decision[key] is not None and decision[key] not in valid:
            raise ValueError(f'invalid identity {key} decision')
    issues = target['issues']
    if decision['name'] is not None and not issues.get('name', {}).get('proposed'):
        raise ValueError('this record has no proposed name')
    classification = issues.get('classification', {})
    if decision['classification'] == 'approve' and not classification.keys() & {'primaryMuscles', 'equipment'}:
        raise ValueError('this record has no concrete classification correction')
    if decision['classification'] is not None and not classification:
        raise ValueError('this record has no proposed classification')
    if not any(decision.values()):
        raise ValueError('choose a review decision or add a note')


def save_decision(root, raw, payload):
    if not isinstance(payload, dict) or set(payload) != {'section', 'id', 'fingerprint', 'previous', 'decision'}:
        raise ValueError('invalid identity review request')
    section, key = payload['section'], payload['id']
    if section not in ('groups', 'records') or not isinstance(key, str):
        raise ValueError('unknown identity review section or record')
    data = read_identity(root, raw)
    audit = data['audit']
    if not audit or data['stale']:
        raise EditConflict('the first review changed; regenerate the identity report')
    target = audit[section].get(key)
    if not target or payload['fingerprint'] != target['fingerprint']:
        raise EditConflict('the identity finding changed; reload the report')
    approved_bases = {
        row['id'] for row in raw['exercises'] if data['ownerDecisions'].get(row['id']) == 'include'
    }
    validate_decision(section, target, payload['decision'], approved_bases)
    path = review_path(root)

    def read_current():
        # Check the first review again while holding the same lock used by its writer.
        current = read_identity(root, raw)
        if current['stale'] or not current['audit'] or current['audit'][section].get(key, {}).get('fingerprint') != target['fingerprint']:
            raise EditConflict('the identity evidence changed; reload or regenerate the report')
        return current['review']

    entry = {'fingerprint': target['fingerprint'], 'decision': payload['decision']}
    return save_review_entry(path, read_current, section, key, payload['previous'], entry)
