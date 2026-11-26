"""Read-only audit of source WebP media using macOS ImageIO."""
import ctypes as ct
import hashlib
from collections import Counter
from pathlib import Path, PurePosixPath

FRAME_ROLES = ('start', 'mid', 'end', 'hold')


def image_functions():
    frameworks = '/System/Library/Frameworks/'
    cf = ct.CDLL(frameworks + 'CoreFoundation.framework/CoreFoundation')
    io = ct.CDLL(frameworks + 'ImageIO.framework/ImageIO')
    cg = ct.CDLL(frameworks + 'CoreGraphics.framework/CoreGraphics')

    def bind(lib, name, result, *args):
        function = getattr(lib, name)
        function.restype = result
        function.argtypes = args
        return function

    pointer = ct.c_void_p
    bind(cf, 'CFDataCreate', pointer, pointer, ct.c_char_p, ct.c_long)
    bind(cf, 'CFRelease', None, pointer)
    bind(io, 'CGImageSourceCreateWithData', pointer, pointer, pointer)
    bind(io, 'CGImageSourceCreateImageAtIndex', pointer, pointer, ct.c_size_t, pointer)
    bind(io, 'CGImageSourceGetStatusAtIndex', ct.c_int, pointer, ct.c_size_t)
    bind(cg, 'CGImageGetDataProvider', pointer, pointer)
    bind(cg, 'CGDataProviderCopyData', pointer, pointer)
    bind(cg, 'CGImageGetWidth', ct.c_size_t, pointer)
    bind(cg, 'CGImageGetHeight', ct.c_size_t, pointer)
    return cf, io, cg, bind


def pixel_size(raw, functions):
    if raw[:4] != b'RIFF' or raw[8:12] != b'WEBP':
        raise ValueError('invalid WebP signature')
    if len(raw) != int.from_bytes(raw[4:8], 'little') + 8:
        raise ValueError('invalid WebP length')
    if raw[12:16] == b'VP8X' and raw[20:21] and raw[20] & 2:
        raise ValueError('animated WebP is outside the frame format')
    cf, io, cg, _ = functions
    data = cf.CFDataCreate(None, raw, len(raw))
    source = image = pixels = None
    try:
        source = io.CGImageSourceCreateWithData(data, None) if data else None
        image = io.CGImageSourceCreateImageAtIndex(source, 0, None) if source else None
        provider = cg.CGImageGetDataProvider(image) if image else None
        pixels = cg.CGDataProviderCopyData(provider) if provider else None
        if not pixels or io.CGImageSourceGetStatusAtIndex(source, 0) != 0:
            raise ValueError('ImageIO could not read image pixels')
        return cg.CGImageGetWidth(image), cg.CGImageGetHeight(image)
    finally:
        for value in (pixels, image, source, data):
            if value:
                cf.CFRelease(value)


def source_path(root, relative):
    if not isinstance(relative, str) or '\\' in relative:
        raise ValueError(f'invalid media path: {relative}')
    path = PurePosixPath(relative)
    if path.as_posix() != relative or path.is_absolute() or '..' in path.parts:
        raise ValueError(f'invalid media path: {relative}')
    if len(path.parts) != 3 or path.parts[0] != 'images' or path.suffix != '.webp':
        raise ValueError(f'invalid media path: {relative}')
    target = root.joinpath(*path.parts)
    if not target.resolve().is_relative_to((root / 'images').resolve()):
        raise ValueError(f'media path escapes the image directory: {relative}')
    if any(root.joinpath(*path.parts[:n]).is_symlink() for n in (1, 2, 3)):
        raise ValueError(f'symbolic link is not an original media file: {relative}')
    return target


def inspect_media(root, exercises, expected_hashes):
    functions = image_functions()
    result = {}
    referenced = set()
    totals = Counter()
    for exercise in exercises:
        source_id = exercise['id']
        frames = exercise['frames']
        ordered_roles = [role for role in FRAME_ROLES if role in frames]
        if (frames != ordered_roles or ('hold' in frames and frames != ['hold'])
                or list(exercise['images']) != frames):
            raise ValueError(f'{source_id}: inconsistent source frame order')
        inspected = []
        for role in frames:
            relative = exercise['images'][role]
            if relative != f'images/{source_id}/{role}.webp':
                raise ValueError(f'{source_id}: unexpected source path {relative}')
            if relative in referenced:
                raise ValueError(f'shared path in original definitions: {relative}')
            referenced.add(relative)
            file = source_path(root, relative)
            record = {'role': role, 'path': relative}
            try:
                raw = file.read_bytes()
                digest = hashlib.sha256(raw).hexdigest()
                if digest != expected_hashes.get(relative):
                    raise ValueError('file differs from the pinned snapshot')
                width, height = pixel_size(raw, functions)
                if (width, height) != (exercise['width'], exercise['height']):
                    raise ValueError('pixel dimensions differ from JSON')
                record.update(status='decoded', width=width, height=height, bytes=len(raw), sha256=digest)
            except (OSError, ValueError) as error:
                record.update(status='missing' if not file.exists() else 'invalid', issue=str(error))
            totals[record['status']] += 1
            inspected.append(record)
        result[source_id] = inspected
    actual = {str(path.relative_to(root)) for path in (root / 'images').rglob('*.webp')}
    return {
        'frameCounts': dict(totals),
        'decodedBytes': sum(frame.get('bytes', 0) for frames in result.values() for frame in frames),
        'orphanedPaths': sorted(actual - referenced),
        'exercises': result,
    }


def review_status(frames, review):
    usable = [frame for frame in frames if frame.get('status') == 'decoded']
    roles = {frame['role'] for frame in usable}
    accepted = set(review.get('acceptedRoles', []))
    if not accepted <= roles:
        raise ValueError('a visually accepted role must be a decoded original frame')
    has_motion = {'start', 'end'} <= roles
    if review.get('pair') == 'consistent':
        if not has_motion or accepted != roles or len(usable) != len(frames):
            raise ValueError('consistent motion requires all original frames to be accepted')
        return 'media_complete', 'animation_ready'
    if not usable:
        return 'media_missing', 'static_only_or_missing'
    if review.get('pair') == 'reject' or review.get('replaceRoles'):
        return ('media_needs_review' if accepted else 'media_missing', 'animation_needs_review')
    if len(usable) == 1:
        return 'media_single', 'static_only_or_missing'
    return 'media_needs_review', 'animation_needs_review'
