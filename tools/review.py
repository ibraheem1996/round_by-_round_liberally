"""Serve the Round by Round visual review tool on the IPv4 loopback interface."""
import argparse
import json
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from catalog import EQUIPMENT, MUSCLES, ROOT, build_id_map, index_sources, read_inputs, unique_names, unique_object, validate_inputs
from final_review import approve_final, final_state, save_draft
from identity_review import read_identity, save_decision
from media import inspect_media, review_status, source_path
from owner_review import EditConflict, read_owner_review, save_edit
from report import REASONS

UI = Path(__file__).resolve().with_name('review_ui')
ASSETS = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/review.css': ('review.css', 'text/css; charset=utf-8'),
    '/review.js': ('review.js', 'text/javascript; charset=utf-8'),
    '/identity.js': ('identity.js', 'text/javascript; charset=utf-8'),
    '/final.js': ('final.js', 'text/javascript; charset=utf-8'),
}


def previous_media(frames, visual):
    # A missing or damaged local file must not prevent reviewing the exercise.
    decoded = {frame['role'] for frame in frames if frame['status'] == 'decoded'}
    visual = dict(visual, acceptedRoles=[role for role in visual.get('acceptedRoles', []) if role in decoded])
    if visual.get('pair') == 'consistent' and (
        {'start', 'end'} - decoded or len(decoded) != len(frames) or set(visual['acceptedRoles']) != decoded
    ):
        visual['pair'] = 'needs_review'
    status, animation = review_status(frames, visual)
    return {'status': status, 'animation': animation, 'previous': visual}


def review_catalog(inputs, media):
    raw = inputs['raw']
    bases = index_sources(raw['exercises'])
    ids = build_id_map(inputs)
    variants_by_parent = {}
    for variant in raw['variants']:
        variants_by_parent.setdefault(variant['imageOf'], []).append(variant['id'])
    records = {}
    for collection in ('exercises', 'variants'):
        for src in raw[collection]:
            key = src['id']
            proposal = inputs['decisions'][collection][key]
            parent = proposal.get('parentSourceId')
            matches = [*proposal.get('compareSourceIds', []), *variants_by_parent.get(key, [])]
            own = media['exercises'].get(key, [])
            record = {
                'id': key, 'name': src['name'], 'proposal': proposal, 'reasonAr': REASONS[proposal['reason']],
                'aliases': unique_names([
                    *src.get('aliases', []), *ids[key].get('searchAliasesAr', []),
                    *ids[key].get('searchAliasesEn', []),
                ]),
                'source': {field: src[field] for field in (
                    'muscles', 'equipment', 'equipmentLabel', 'machineType', 'difference', 'view', 'category',
                ) if field in src},
                'parentSource': None,
                'related': [{'id': match, 'kind': 'variant' if match not in bases else 'comparison'} for match in matches],
                'frames': own,
                'media': previous_media(own, inputs['visual_review'].get(key, {})),
            }
            if parent:
                source = bases[parent]
                parent_frames = media['exercises'][parent]
                record['parentSource'] = {
                    'id': parent, 'name': source['name'], 'equipment': source['equipment'],
                    'equipmentLabel': source.get('equipmentLabel'), 'muscles': source['muscles'],
                    'frames': parent_frames,
                    'media': previous_media(parent_frames, inputs['visual_review'].get(parent, {})),
                }
            records[key] = record
    return records


class ReviewServer(ThreadingHTTPServer):
    def __init__(self, root, port):
        self.root = root
        inputs = read_inputs(root)
        errors = validate_inputs(inputs)
        if errors:
            raise ValueError('\n'.join(errors))
        self.raw = inputs['raw']
        media = inspect_media(root, self.raw['exercises'], inputs['source']['sha256'])
        self.records = review_catalog(inputs, media)
        self.image_paths = {
            frame['path'] for frames in media['exercises'].values() for frame in frames
            if frame['status'] == 'decoded'
        }
        super().__init__(('127.0.0.1', port), ReviewHandler)
        self.host = f'127.0.0.1:{self.server_port}'
        self.origin = f'http://{self.host}'


class ReviewHandler(BaseHTTPRequestHandler):
    timeout = 15

    def respond(self, status, data, content_type):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def json_response(self, status, document):
        data = json.dumps(document, ensure_ascii=False, separators=(',', ':')).encode()
        self.respond(status, data, 'application/json; charset=utf-8')

    def valid_host(self):
        if self.headers.get_all('Host') == [self.server.host]:
            return True
        self.json_response(HTTPStatus.FORBIDDEN, {'error': 'unexpected Host'})
        return False

    def do_GET(self):
        if not self.valid_host():
            return
        if self.path == '/api/final':
            try:
                data = final_state(self.server.root)
            except (OSError, ValueError) as error:
                self.log_error('%s', error)
                self.json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': 'unable to read the curated catalog'})
            else:
                self.json_response(HTTPStatus.OK, data)
            return
        if self.path == '/api/identity':
            try:
                data = read_identity(self.server.root, self.server.raw)
            except (OSError, ValueError) as error:
                self.log_error('%s', error)
                self.json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': 'unable to read identity audit'})
            else:
                self.json_response(HTTPStatus.OK, data)
            return
        if self.path == '/api/catalog':
            try:
                owner = read_owner_review(self.server.root, self.server.raw)
            except (OSError, ValueError) as error:
                self.log_error('%s', error)
                self.json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': 'unable to read owner reviews'})
                return
            self.json_response(HTTPStatus.OK, {
                'records': list(self.server.records.values()),
                'owner': owner, 'muscles': sorted(MUSCLES), 'equipment': sorted(EQUIPMENT),
            })
            return
        if self.path in ASSETS:
            name, content_type = ASSETS[self.path]
            self.respond(HTTPStatus.OK, (UI / name).read_bytes(), content_type)
            return
        image = self.path.removeprefix('/')
        if image in self.server.image_paths:
            try:
                contents = source_path(self.server.root, image).read_bytes()
            except (OSError, ValueError):
                self.json_response(HTTPStatus.NOT_FOUND, {'error': 'original frame unavailable'})
                return
            self.respond(HTTPStatus.OK, contents, 'image/webp')
            return
        self.json_response(HTTPStatus.NOT_FOUND, {'error': 'route unavailable'})

    def do_POST(self):
        if not self.valid_host():
            return
        if self.path not in ('/api/review', '/api/identity', '/api/final-review', '/api/final-approve'):
            self.json_response(HTTPStatus.NOT_FOUND, {'error': 'route unavailable'})
            return
        if self.headers.get_all('Origin') != [self.server.origin]:
            self.json_response(HTTPStatus.FORBIDDEN, {'error': 'unexpected Origin'})
            return
        lengths = self.headers.get_all('Content-Length', [])
        limit = 4096 if self.path == '/api/review' else 16384
        if (self.headers.get('Transfer-Encoding') or self.headers.get_content_type() != 'application/json'
                or len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                or len(lengths[0]) > 5 or not 0 < int(lengths[0]) <= limit):
            self.json_response(HTTPStatus.BAD_REQUEST, {'error': 'invalid JSON request headers'})
            return
        try:
            data = json.loads(self.rfile.read(int(lengths[0])).decode(), object_pairs_hook=unique_object)
            if self.path == '/api/identity':
                result = {'review': save_decision(self.server.root, self.server.raw, data)}
            elif self.path == '/api/final-review':
                result = save_draft(self.server.root, data)
            elif self.path == '/api/final-approve':
                result = approve_final(self.server.root, data)
            else:
                result = {'owner': self.save_first_review(data)}
        except EditConflict as error:
            self.json_response(HTTPStatus.CONFLICT, {'error': str(error)})
        except ValueError as error:
            self.json_response(HTTPStatus.BAD_REQUEST, {'error': str(error)})
        except OSError as error:
            self.log_error('%s', error)
            self.json_response(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': 'unable to save owner review'})
        else:
            self.json_response(HTTPStatus.OK, result)

    def save_first_review(self, data):
        if not isinstance(data, dict) or set(data) != {'section', 'id', 'previous', 'value'}:
            raise ValueError('invalid review request')
        key = data['id']
        if not isinstance(key, str) or key not in self.server.records:
            raise ValueError('unknown review record')
        frames = self.server.records[key]['frames']
        return save_edit(
            self.server.root, self.server.raw, data['section'], key, data['previous'], data['value'],
            [frame['role'] for frame in frames],
            [frame['role'] for frame in frames if frame['status'] == 'decoded'],
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    with ReviewServer(ROOT, args.port) as server:
        print(f'Round by Round · {server.origin}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, OverflowError) as error:
        sys.exit(str(error))
