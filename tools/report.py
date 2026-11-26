"""Generate the owner review packet from source and curation manifests."""
import csv
import sys
from collections import Counter
from pathlib import Path

from catalog import ROOT, build_id_map, json_bytes, read_inputs, validate_inputs, validate_pinned_source
from media import inspect_media, review_status
from owner_review import effective_decision

REASONS = {
    'trackable_external_resistance': 'مقاومة خارجية قابلة لتسجيل الوزن والتكرارات',
    'trackable_controlled_repetitions': 'أداء ديناميكي قابل للتسجيل بالتكرارات',
    'trackable_bodyweight_progression': 'أداء وزن الجسم قابل لتسجيل حمل إضافي',
    'trackable_strength_hold': 'تطور القوة في الثبات قابل للتسجيل بالمدة',
    'trackable_measured_assistance': 'وزن المساعدة قابل للقياس',
    'warmup_mobility_or_self_massage': 'إحماء أو مرونة أو تحرير عضلي',
    'passive_stretch': 'إطالة',
    'cardio_or_conditioning_without_clear_resistance_progression': 'كارديو أو لياقة دون تقدم مقاومة واضح',
    'low_value_relative_to_existing_resistance_entries': 'قيمة محدودة مقارنة بالنسخ المتوفرة',
    'tracking_measurement_requires_decision': 'قياس الأداء يحتاج قرارًا',
    'resistance_vs_warmup_or_conditioning': 'تحتاج تمييز قيمة المقاومة عن الإحماء واللياقة',
    'identity_or_setup_unclear': 'حدود الهوية أو الإعداد غير واضحة',
    'content_requires_specialist_for_scope_or_setup': 'ترشيح الحركة أو إعدادها يحتاج متخصصًا',
    'no_confirmed_primary_category': 'مجموعة العضلة غير محسومة',
    'equipment_or_tracking_requires_decision': 'المعدة أو طريقة التتبع تحتاج قرارًا',
    'source_label_or_tracking_requires_verification': 'وسم المصدر أو طريقة التتبع تحتاج تحققًا',
    'same_name_or_same_execution': 'اسم آخر لنفس التعريف المقترح',
    'parent_out_of_scope': 'مرادف لتمرين خارج النطاق المقترح',
    'different_setup_or_ambiguous_name': 'إعداد مختلف أو اسم أوسع من الأصل',
    'conditioning_out_of_scope': 'بديل كارديو أو لياقة خارج النطاق المقترح',
}


def write_csv(path, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def md_table(headings, rows):
    def line(row):
        return '| ' + ' | '.join(str(cell).replace('|', r'\|').replace('\n', ' ') for cell in row) + ' |'
    return '\n'.join([line(headings), line(['---'] * len(headings)), *(line(row) for row in rows)])


def ids_text(ids):
    return '، '.join(f'`{key}`' for key in ids) or '—'


def write_review_indexes(output, audit, images):
    media_by_id = {row['sourceId']: row for row in images}
    for decision, directory, label in (
        ('exclude', 'excluded', 'Excluded'),
        ('review', 'needs-review', 'Needs Review'),
        ('include', 'accepted', 'Accepted'),
    ):
        folder = output / 'review' / directory
        folder.mkdir(parents=True, exist_ok=True)
        rows = []
        for entry in sorted(audit, key=lambda row: row['sourceName'].casefold()):
            if entry['decision'] != decision:
                continue
            key = entry['sourceId']
            media = media_by_id[key]
            paths = media['originalFrames'] or media['parentFramePaths']
            links = ' · '.join(f'[{Path(path).stem}](../../../{path})' for path in paths.split('|') if path)
            if not media['originalFrames'] and links:
                links = f'مرجع الأصل · {links}'
            rows.append((f"{entry['sourceName']} (`{key}`)", entry['reasonAr'], links or '—'))
        text = [
            f'# {label}', '',
            f'{len(rows)} سجلًا ضمن الترشيح. افتح أداة المراجعة لعرض القرارات الحالية وحفظها.', '',
            md_table(['التمرين', 'سبب الترشيح', 'الأصول'], rows), '',
        ]
        (folder / 'README.md').write_text('\n'.join(text), encoding='utf-8')


def write_reports(root=ROOT):
    data = read_inputs(root)
    errors = validate_inputs(data)
    if errors:
        raise ValueError('\n'.join(errors))
    validate_pinned_source(root, data['source'])
    media = inspect_media(root, data['raw']['exercises'], data['source']['sha256'])
    maps = build_id_map(data)
    decisions = data['decisions']
    owner = data['owner_review']
    photos = data['visual_review']
    base_status = {}
    audit = []
    images = []
    pending_content = []
    new_images = []
    equipment_requests = {}
    secondary = []
    variant_choices = []
    specialist = []
    for collection in ('exercises', 'variants'):
        for src in data['raw'][collection]:
            key = src['id']
            row = decisions[collection][key]
            owner_decision = owner['decisions'].get(key, '')
            effective = effective_decision(owner, key)
            owner_media = owner['media'].get(key, {})
            parent = row.get('parentSourceId')
            original_frames = media['exercises'].get(key, [])
            visual = photos.get(key, {})
            if not parent:
                status, animation = review_status(original_frames, visual)
                base_status[key] = (status, animation)
                if status != 'media_complete' and not visual:
                    detail = 'Technical decode only; visual assessment pending.'
                else:
                    detail = visual.get('note') or 'Technical decode only; visual assessment pending.'
                if row['decision'] != 'exclude' and visual.get('replaceRoles'):
                    roles = visual['replaceRoles']
                    new_images.append((key, ids_text(roles), f"{src['width']}×{src['height']}", src['view'], detail))
            elif row['action'] == 'merge':
                status, animation = base_status[parent]
                detail = 'Inherits canonical visual review if merged.'
            else:
                status, animation = 'media_missing', 'static_only_or_missing'
                detail = 'No dedicated original frames. Do not inherit while identity is unresolved.'
                if row.get('inheritedMediaMismatch'):
                    parent_src = next(e for e in data['raw']['exercises'] if e['id'] == parent)
                    new_images.append((
                        key, 'start، end', f"{parent_src['width']}×{parent_src['height']}", parent_src['view'],
                        f"مشروط باعتماد الفصل. {row['note']}",
                    ))
            counts = Counter(frame['status'] for frame in original_frames)
            shared_paths = '|'.join(frame['path'] for frame in media['exercises'].get(parent, []))
            images.append({
                'sourceId': key, 'decision': row['decision'], 'mediaStatus': status, 'animationStatus': animation,
                'visualAssessment': ('parent' if parent and row['action'] == 'merge' else
                                     'no_dedicated_frames' if parent else 'sampled' if visual else 'pending'),
                'originalFrames': '|'.join(frame['path'] for frame in original_frames),
                'parentFramePaths': shared_paths,
                'decodedFrames': counts['decoded'], 'missingFrames': counts['missing'], 'invalidFrames': counts['invalid'],
                'acceptedRolesProposal': '|'.join(visual.get('acceptedRoles', [])),
                'replacementRoles': '|'.join(visual.get('replaceRoles', [])),
                'width': src.get('width'), 'height': src.get('height'), 'view': src.get('view'), 'detail': detail,
                'ownerMediaStatus': owner_media.get('status', ''),
                'ownerReplacementRoles': '|'.join(owner_media.get('replaceRoles', [])),
                'ownerCardRole': owner_media.get('cardRole'),
            })
            note = row.get('note', '')
            audit.append({
                'sourceId': key, 'sourceName': src['name'], 'sourceKind': collection,
                'decision': row['decision'], 'reason': row['reason'], 'reasonAr': REASONS[row['reason']],
                'exerciseId': row.get('appId'), 'variantAction': row.get('action'),
                'parentSourceId': parent, 'trackingType': row['trackingType'], 'primaryMuscles': '|'.join(row['primaryMuscles']),
                'rawPrimary': '|'.join(src.get('muscles', {}).get('primary', [])),
                'sourceMappedPrimary': '|'.join(row.get('sourceMappedPrimary', [])),
                'equipment': row['equipment'], 'rawEquipment': '|'.join(src.get('equipment', [])),
                'equipmentNeedsDecision': row.get('equipmentNeedsDecision', False),
                'contentStatus': row['contentStatus'], 'specialistReview': row.get('specialistReview', False),
                'referenceIds': '|'.join(row.get('referenceIds', [])),
                'mediaStatus': status, 'animationStatus': animation, 'note': note,
                'ownerDecision': owner_decision, 'effectiveDecision': effective,
            })
            if row.get('equipmentNeedsDecision'):
                label = ' + '.join(src.get('equipment', []))
                equipment_requests.setdefault(label, []).append(key)
            if row.get('secondPrimaryProposal'):
                proposal = row['secondPrimaryProposal']
                secondary.append((key, ' + '.join(row['primaryMuscles'] + [proposal['muscle']]),
                    '، '.join(proposal['referenceIds']) or 'يحتاج مرجعًا للنسخة نفسها', proposal['reason']))
            if row.get('specialistReview'):
                specialist.append(key)
            if row['decision'] != 'exclude' and row['contentStatus'] != 'inherits_canonical':
                pending_content.append({
                    'sourceId': key, 'contentStatus': row['contentStatus'],
                    'referenceIds': '|'.join(row.get('referenceIds', [])),
                    'bilingualDraftPresent': key in data['content_drafts'],
                    'specialistReview': row.get('specialistReview', False),
                    'notes': note or 'Verify a reference for this exact movement and setup before marking ready.',
                    'ownerDecision': owner_decision, 'effectiveDecision': effective,
                })
            if row.get('action') in {'compare_split', 'compare_alias'}:
                variant_choices.append((key, parent, row['action'], note))
    output = root / 'reports'
    write_csv(output / 'exercise_audit.csv', audit)
    write_csv(output / 'media_audit.csv', images)
    write_csv(output / 'content_queue.csv', pending_content)
    write_review_indexes(output, audit, images)
    (root / 'curation' / 'id_map.json').write_bytes(json_bytes(maps))
    totals = {kind: Counter(r['decision'] for r in audit if r['sourceKind'] == kind)
              for kind in ('exercises', 'variants')}
    eligible = [r for r in images if r['decision'] != 'exclude' and r['sourceId'] in base_status]
    animation_counts = Counter(r['animationStatus'] for r in eligible)
    media_counts = Counter(r['mediaStatus'] for r in eligible)
    fixed = Counter(r['action'] for r in decisions['variants'].values())
    reason_groups = Counter((entry['decision'],entry['reason']) for entry in audit)
    muscle_distribution = Counter(
        row['primaryMuscles'][0] for row in decisions['exercises'].values() if row['decision'] == 'include'
    )
    text = [
        '# دفعة مراجعة كتالوج تمارين Round by Round', '',
        'هذه ترشيحات للمراجعة. الإصدار والتصنيفات النهائية ومحتوى الأداء تنتظر الموافقة.', '',
        '## 1. القبول والاستبعاد والمراجعة', '',
        md_table(['المصدر', 'قبول مقترح', 'استبعاد مقترح', 'مراجعة'],
            ((label, total['include'], total['exclude'], total['review'])
             for label, total in zip(('التعريفات الأساسية', 'السجلات الإضافية'), totals.values()))), '',
        'قبول المرادف يعني تغطية الاسم بهوية التمرين المقترح، من دون إضافة صف مستقل إلى الكتالوج.', '',
        md_table(['القرار', 'السبب', 'عدد السجلات'],
            ((state, REASONS[reason], count) for (state, reason),count in sorted(reason_groups.items()))), '',
        '### توزيع العضلة الأولى للتعريفات المقترحة للقبول', '',
        md_table(['العضلة', 'عدد التعريفات'], sorted(muscle_distribution.items())), '',
        '## 2. استثناء العضلتين الرئيسيتين', '',
        'أوصي بمراجعة RDL بالبار أولًا. النسخ الأخرى أدناه تحتاج مرجعًا مطابقًا للأداة قبل اعتماد الاستثناء. '
        'تبقى هذه الاقتراحات خارج `primaryMuscles` حتى موافقة المالك.', '',
        md_table(['معرّف المصدر', 'الترتيب المقترح', 'الدليل', 'المبرر'],
            ((f'`{key}`',muscles,ref,'مد الورك يحمّل الفخذ الخلفي والأرداف مباشرة، مع التحقق من الإعداد المحدد.')
             for key,muscles,ref,_ in secondary)), '',
        'ابقِ Bench Press الأساسي للصدر وOverhead Press للأكتاف. أوصي أن يبدأ Leg Press بالفخذ الأمامي وحده حتى يظهر دليل واضح يخص نسخة بعينها.', '',
        '## 3. المعدات والعضلات وأنواع التتبع المعلّقة', '',
        f'عدد التعريفات التي تحتاج قرار معدات أو طريقة تمثيل الدعم هو **{sum(map(len,equipment_requests.values()))}**. '
        'أوصي بالإبقاء على الفئات العشر عند المراجعة الأولى. يُستخدم `null` للقرار المعلّق في هذه الدفعة.', '',
        md_table(['وسم المعدة في المصدر', 'التمارين المتأثرة'],
            ((label, ids_text(keys)) for label, keys in sorted(equipment_requests.items()))), '',
        '- معدات وزن الجسم الثابتة مثل المتوازي وحامل الـL-sit ومرساة Nordic تحتاج اتفاقًا على حدود فئة المحطات. سجّل معدات المقاومة المتخصصة مثل عجلة البطن وكرات المقاومة والأقراص كما هي في التدقيق إلى حين القرار.',
        '- الزوايا التي تعتمد على مقعد ثابت يمكن مراجعتها كدعم للحركة بحسب معنى «بدون أدوات». أي معدة لازمة جوهريًا للحركة تستلزم تمثيلًا صريحًا قبل التصدير.',
        '- أوصي بتجربة تعيين Farmer’s Walk ونسخ الحمل لنوع المدة والوزن فقط عندما يكون الزمن معيار الجولة المعتمد. الحركات التي تعتمد على المسافة مثل Broad Jump تبقى معلّقة.',
        '- `tibialis` خارج التحويل المعتمد. Copenhagen Plank وجهاز ضم الفخذ يحتاجان اتفاقًا على موضع المقربات ضمن الفئات الاثنتي عشرة.',
        '- Pull-Up وDip مرشحان لتتبّع وزن الجسم مع الحمل الإضافي. Assisted Pull-Up على الجهاز يستخدم وزن المساعدة، بينما المساعدة بالـTRX لا تقاس بالطريقة نفسها.', '',
        '## 4. قرارات السجلات الإضافية', '',
        md_table(['الإجراء المقترح', 'العدد'], sorted(fixed.items())), '',
        md_table(['السجل', 'الأصل المصوّر', 'التوصية', 'السبب والخطوة التالية'], variant_choices), '',
        'المقارنة داخل التعريفات الأساسية تشمل Cable Crossover مع High-to-Low Cable Fly، ونسخ Leg Press الأفقية، واتجاه دوران الكيبل. '
        'تفاصيل المشاهدة موجودة في عمود `note` بالتدقيق.', '',
        '## 5. المصادر والمراجعة المتخصصة', '',
        md_table(['حالة المحتوى للتعريفات والنسخ المؤجلة', 'العدد'],
           sorted(Counter(row['contentStatus'] for row in pending_content).items())), '',
        f'**{len(specialist)}** مرشحًا يحتاج مراجعة متخصصة. تشمل القائمة حركات الرفع الانفجاري، الثبات المعقد، تمارين الرقبة وإعدادات المساعدة. '
        'مسودات Plank وBench Press وRDL تحتوي النص العربي والإنجليزي المربوط بالمراجع. ما زالت مسودات.', '',
        ids_text(specialist), '',
        'المراجع الحالية تغطي حالات بعينها فقط. ملفات ACE وNSCA وNASM مراجع للحقائق والصياغة المستقلة، '
        'وتظل حقوق نصوصها وصورها منفصلة عن ترخيص المصدر الخام.', '',
        '## 6. حالة الصور', '',
        f'فك الترميز وقراءة البكسلات **{media["frameCounts"].get("decoded", 0)}** إطارًا، '
        f'وعدد المسارات اليتيمة **{len(media["orphanedPaths"])}**. المعاينة شملت **{len(photos)}** تعريفًا. '
        'حالات الحركة أدناه تخص التعريفات الأساسية المقترحة أو قيد المراجعة.', '',
        md_table(['حالة الحركة', 'عدد التعريفات الأساسية'], sorted(animation_counts.items())), '',
        md_table(['حالة الوسائط', 'عدد التعريفات الأساسية'], sorted(media_counts.items())), '',
        '`animation_ready` توصية بصرية أولية للإطارات التي بدت متسقة في العينة. '
        'بعض الإطارات المبينة كـ`media_single` حالتها العددية مؤكدة وتنتظر اعتماد العرض البصري. '
        'تظهر العينات التي لم تعاين تحت `pending` في CSV.', '',
        '### طلبات الصور الجديدة المؤكدة أو المشروطة', '',
        md_table(['التمرين', 'الإطارات', 'قياس المرجع', 'زاوية المرجع', 'سبب أو شرط الإنشاء'], new_images), '',
        'للصور البديلة استخدم خلفية الفحم، والإضاءة الجانبية الزرقاء الخفيفة، والشخصية ذات الملامح المحايدة، مع تثبيت الكاميرا والقص والمعدة بين الإطارات. تُحفظ كل صورة WebP منفصلة.', '',
        '## قرار المالك', '',
        md_table(['حالة قرار المالك', 'عدد السجلات'], [
            ('معتمد', sum(value == 'include' for value in owner['decisions'].values())),
            ('مستبعد', sum(value == 'exclude' for value in owner['decisions'].values())),
            ('أُعيد للمراجعة', sum(value == 'review' for value in owner['decisions'].values())),
            ('بلا قرار', len(audit) - len(owner['decisions'])),
            ('مراجعات الصور المحفوظة', len(owner['media'])),
        ]), '',
        'راجع سياسة المتوازي والأدوات الخاصة، واستثناء RDL بالبار، والنسخ التي تقترح الفصل أو الدمج، والحركات خارج القياسات الحالية. '
        'بعد الموافقة تبدأ مراجعة المحتوى والإطارات غير المعاينة وتوليد حزمة الإصدار.', '',
    ]
    (output / 'review_batch.md').write_text('\n'.join(text), encoding='utf-8')
    print(f"{len(audit)} audited records; {len(photos)} visual samples; {media['frameCounts']}")


if __name__ == '__main__':
    try:
        write_reports()
    except (OSError, ValueError) as error:
        sys.exit(str(error))
