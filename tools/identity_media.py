"""Compare original frames for byte duplicates and near-identical artwork on macOS."""
import ctypes as ct
from itertools import combinations

from media import image_functions, source_path

SIZE = 32
HASH_DISTANCE = 14
FOREGROUND_ERROR = 16
ASPECT_TOLERANCE = 0.08


class Rect(ct.Structure):
    _fields_ = [(name, ct.c_double) for name in ('x', 'y', 'width', 'height')]


def signature_functions():
    cf, io, cg, bind = image_functions()
    pointer = ct.c_void_p
    bind(cg, 'CGColorSpaceCreateDeviceGray', pointer)
    bind(cg, 'CGBitmapContextCreate', pointer, pointer, ct.c_size_t, ct.c_size_t,
         ct.c_size_t, ct.c_size_t, pointer, ct.c_uint32)
    bind(cg, 'CGContextSetInterpolationQuality', None, pointer, ct.c_int)
    bind(cg, 'CGContextDrawImage', None, pointer, Rect, pointer)
    bind(cg, 'CGContextRelease', None, pointer)
    bind(cg, 'CGColorSpaceRelease', None, pointer)
    return cf, io, cg


def thumbnail(raw, functions):
    cf, io, cg = functions
    pixels = (ct.c_ubyte * (SIZE * SIZE))()
    data = cf.CFDataCreate(None, raw, len(raw))
    source = image = gray = context = None
    try:
        source = io.CGImageSourceCreateWithData(data, None) if data else None
        image = io.CGImageSourceCreateImageAtIndex(source, 0, None) if source else None
        gray = cg.CGColorSpaceCreateDeviceGray()
        context = cg.CGBitmapContextCreate(pixels, SIZE, SIZE, 8, SIZE, gray, 0) if gray else None
        if not image or not context:
            raise ValueError('could not sample image luminance')
        cg.CGContextSetInterpolationQuality(context, 3)
        cg.CGContextDrawImage(context, Rect(0, 0, SIZE, SIZE), image)
        return bytes(pixels)
    finally:
        if context:
            cg.CGContextRelease(context)
        if gray:
            cg.CGColorSpaceRelease(gray)
        for part in (image, source, data):
            if part:
                cf.CFRelease(part)


def gradient_hash(pixels):
    step = SIZE // 8
    blocks = [
        sum(pixels[y * SIZE + x] for y in range(row, row + step) for x in range(col, col + step))
        for row in range(0, SIZE, step) for col in range(0, SIZE, step)
    ]
    bits = 0
    for i, value in enumerate(blocks):
        if i % 8 < 7:
            bits = (bits << 1) | (value > blocks[i + 1])
        if i < 56:
            bits = (bits << 1) | (value > blocks[i + 8])
    return bits


def difference(left, right):
    """Use foreground error so a shared dark background cannot dominate the score."""
    foreground = [abs(a - b) for a, b in zip(left, right) if max(a, b) >= 64]
    return sum(foreground) / len(foreground) if foreground else None


def compare_signatures(left, right):
    """Return evidence for a duplicate candidate or None. Scores are not identity decisions."""
    if left['sha256'] == right['sha256']:
        return {'kind': 'exact'}
    if max(left['aspect'], right['aspect']) / min(left['aspect'], right['aspect']) - 1 > ASPECT_TOLERANCE:
        return None
    distance = (left['gradient'] ^ right['gradient']).bit_count()
    if distance > HASH_DISTANCE:
        return None
    error = difference(left['pixels'], right['pixels'])
    if error is not None and error <= FOREGROUND_ERROR:
        return {'kind': 'near', 'hashDistance': distance, 'foregroundError': round(error, 2)}
    return None


def match_frames(root, media):
    functions = signature_functions()
    signatures = []
    for source_id, frames in sorted(media['exercises'].items()):
        for frame in frames:
            if frame['status'] != 'decoded':
                continue
            pixels = thumbnail(source_path(root, frame['path']).read_bytes(), functions)
            signatures.append({
                'id': source_id, 'role': frame['role'], 'sha256': frame['sha256'],
                'aspect': frame['width'] / frame['height'], 'pixels': pixels, 'gradient': gradient_hash(pixels),
            })
    matches = []
    for left, right in combinations(signatures, 2):
        evidence = compare_signatures(left, right)
        if evidence:
            matches.append(dict(evidence, frames=[
                {key: frame[key] for key in ('id', 'role')} for frame in (left, right)
            ]))
    return matches
