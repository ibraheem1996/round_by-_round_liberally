"""Read explicit owner reviews and persist individual edits atomically."""
import fcntl
import json
import os
from tempfile import NamedTemporaryFile

DECISIONS = ('include', 'exclude', 'review')
PHOTO_STATUSES = ('accepted', 'replace', 'static', 'review')


def owner_path(root):
    path = root / 'curation' / 'owner_review.json'
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError('owner review must be a regular file in curation/')
    return path


def read_owner_review(root, raw):
    path = owner_path(root)
    if not path.exists():
        return {'decisions': {}, 'media': {}}
    # Keep the same duplicate-key checks used for the other curation inputs.
    from catalog import read_json
    review = read_json(path)
    if not isinstance(review, dict) or set(review) != {'decisions', 'media'}:
        raise ValueError('owner review must contain decisions and media')
    roles = {row['id']: row['frames'] for row in raw['exercises']}
    roles.update({row['id']: [] for row in raw['variants']})
    for section, entries in review.items():
        if not isinstance(entries, dict) or entries.keys() - roles.keys():
            raise ValueError(f'unknown records in owner {section}')
        for key, entry in entries.items():
            validate_edit(section, entry, roles[key])
    return review


def validate_edit(section, entry, roles, decoded=None):
    if section == 'decisions':
        if entry not in DECISIONS:
            raise ValueError('invalid owner decision')
        return
    if section != 'media' or not isinstance(entry, dict) or set(entry) != {
        'status', 'replaceRoles', 'cardRole',
    }:
        raise ValueError('invalid owner photo review')
    status, replacements, card = entry['status'], entry['replaceRoles'], entry['cardRole']
    if status not in PHOTO_STATUSES:
        raise ValueError('invalid owner photo status')
    if (not isinstance(replacements, list) or any(role not in roles for role in replacements)
            or len(replacements) != len(set(replacements))):
        raise ValueError('invalid replacement roles')
    if replacements and status == 'accepted':
        raise ValueError('accepting all frames cannot mark a replacement')
    if status == 'replace' and roles and not replacements:
        raise ValueError('select at least one frame to replace')
    available = set(decoded if decoded is not None else roles) - set(replacements)
    if status == 'accepted' and (not roles or available != set(roles)):
        raise ValueError('accepting all frames requires every original frame to be available')
    if status == 'static' and not available:
        raise ValueError('static approval requires an available frame')
    if card is not None and (
        not isinstance(card, str) or status not in ('accepted', 'static') or card not in available
    ):
        raise ValueError('the card frame must be an available, approved frame')


class EditConflict(ValueError):
    """The owner review changed after the browser loaded it."""


def save_edit(root, raw, section, key, previous, entry, roles, decoded):
    validate_edit(section, entry, roles, decoded)
    path = owner_path(root)
    return save_review_entry(path, lambda: read_owner_review(root, raw), section, key, previous, entry)


def save_review_entry(path, read_review, section, key, previous, entry):
    """Update one entry under the curation lock and preserve other saved reviews."""
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        review = read_review()
        if review[section].get(key) != previous:
            raise EditConflict('this review changed in another tab')
        if entry is None:
            review[section].pop(key, None)
        else:
            review[section][key] = entry
        temporary = None
        try:
            with NamedTemporaryFile(dir=path.parent, prefix='.owner-review-', delete=False) as file:
                temporary = file.name
                file.write((json.dumps(review, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode())
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, path)
        finally:
            if temporary is not None and os.path.exists(temporary):
                os.unlink(temporary)
        return review
    finally:
        os.close(directory)


def effective_decision(owner, key):
    return owner['decisions'].get(key, 'review')


def owner_photo_selection(frames, review):
    """Return roles eligible for export and the animation status from owner review."""
    if not review or review['status'] not in ('accepted', 'static'):
        return set(), 'static_only_or_missing'
    decoded = [frame['role'] for frame in frames if frame['status'] == 'decoded']
    validate_edit('media', review, [frame['role'] for frame in frames], decoded)
    roles = set(decoded) - set(review['replaceRoles'])
    motion = review['status'] == 'accepted' and {'start', 'end'} <= roles
    return roles, 'animation_ready' if motion else 'static_only_or_missing'
