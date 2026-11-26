# دفعة مراجعة كتالوج تمارين Round by Round

هذه ترشيحات للمراجعة. الإصدار والتصنيفات النهائية ومحتوى الأداء تنتظر الموافقة.

## 1. القبول والاستبعاد والمراجعة

| المصدر | قبول مقترح | استبعاد مقترح | مراجعة |
| --- | --- | --- | --- |
| التعريفات الأساسية | 261 | 70 | 84 |
| السجلات الإضافية | 16 | 6 | 22 |

قبول المرادف يعني تغطية الاسم بهوية التمرين المقترح، من دون إضافة صف مستقل إلى الكتالوج.

| القرار | السبب | عدد السجلات |
| --- | --- | --- |
| exclude | كارديو أو لياقة دون تقدم مقاومة واضح | 19 |
| exclude | بديل كارديو أو لياقة خارج النطاق المقترح | 2 |
| exclude | قيمة محدودة مقارنة بالنسخ المتوفرة | 10 |
| exclude | مرادف لتمرين خارج النطاق المقترح | 4 |
| exclude | إطالة | 23 |
| exclude | إحماء أو مرونة أو تحرير عضلي | 18 |
| include | اسم آخر لنفس التعريف المقترح | 16 |
| include | أداء وزن الجسم قابل لتسجيل حمل إضافي | 4 |
| include | أداء ديناميكي قابل للتسجيل بالتكرارات | 68 |
| include | مقاومة خارجية قابلة لتسجيل الوزن والتكرارات | 177 |
| include | وزن المساعدة قابل للقياس | 2 |
| include | تطور القوة في الثبات قابل للتسجيل بالمدة | 10 |
| review | ترشيح الحركة أو إعدادها يحتاج متخصصًا | 3 |
| review | إعداد مختلف أو اسم أوسع من الأصل | 19 |
| review | المعدة أو طريقة التتبع تحتاج قرارًا | 31 |
| review | حدود الهوية أو الإعداد غير واضحة | 6 |
| review | مجموعة العضلة غير محسومة | 4 |
| review | تحتاج تمييز قيمة المقاومة عن الإحماء واللياقة | 24 |
| review | اسم آخر لنفس التعريف المقترح | 3 |
| review | وسم المصدر أو طريقة التتبع تحتاج تحققًا | 8 |
| review | قياس الأداء يحتاج قرارًا | 8 |

### توزيع العضلة الأولى للتعريفات المقترحة للقبول

| العضلة | عدد التعريفات |
| --- | --- |
| abs | 32 |
| back | 36 |
| biceps | 19 |
| calves | 6 |
| chest | 29 |
| forearms | 4 |
| glutesAndHips | 30 |
| hamstrings | 14 |
| quads | 45 |
| shoulders | 31 |
| triceps | 15 |

## 2. استثناء العضلتين الرئيسيتين

أوصي بمراجعة RDL بالبار أولًا. النسخ الأخرى أدناه تحتاج مرجعًا مطابقًا للأداة قبل اعتماد الاستثناء. تبقى هذه الاقتراحات خارج `primaryMuscles` حتى موافقة المالك.

| معرّف المصدر | الترتيب المقترح | الدليل | المبرر |
| --- | --- | --- | --- |
| `dumbbell-romanian-deadlift` | hamstrings + glutesAndHips | يحتاج مرجعًا للنسخة نفسها | مد الورك يحمّل الفخذ الخلفي والأرداف مباشرة، مع التحقق من الإعداد المحدد. |
| `kettlebell-romanian-deadlift` | hamstrings + glutesAndHips | يحتاج مرجعًا للنسخة نفسها | مد الورك يحمّل الفخذ الخلفي والأرداف مباشرة، مع التحقق من الإعداد المحدد. |
| `landmine-romanian-deadlift` | hamstrings + glutesAndHips | يحتاج مرجعًا للنسخة نفسها | مد الورك يحمّل الفخذ الخلفي والأرداف مباشرة، مع التحقق من الإعداد المحدد. |
| `romanian-deadlift` | hamstrings + glutesAndHips | nsca-rdl، nsca-manual | مد الورك يحمّل الفخذ الخلفي والأرداف مباشرة، مع التحقق من الإعداد المحدد. |
| `single-leg-romanian-deadlift` | hamstrings + glutesAndHips | يحتاج مرجعًا للنسخة نفسها | مد الورك يحمّل الفخذ الخلفي والأرداف مباشرة، مع التحقق من الإعداد المحدد. |
| `smith-machine-romanian-deadlift` | hamstrings + glutesAndHips | يحتاج مرجعًا للنسخة نفسها | مد الورك يحمّل الفخذ الخلفي والأرداف مباشرة، مع التحقق من الإعداد المحدد. |

ابقِ Bench Press الأساسي للصدر وOverhead Press للأكتاف. أوصي أن يبدأ Leg Press بالفخذ الأمامي وحده حتى يظهر دليل واضح يخص نسخة بعينها.

## 3. المعدات والعضلات وأنواع التتبع المعلّقة

عدد التعريفات التي تحتاج قرار معدات أو طريقة تمثيل الدعم هو **33**. أوصي بالإبقاء على الفئات العشر عند المراجعة الأولى. يُستخدم `null` للقرار المعلّق في هذه الدفعة.

| وسم المعدة في المصدر | التمارين المتأثرة |
| --- | --- |
| ab-wheel | `ab-wheel-rollout` |
| anchor | `nordic-hamstring-curl` |
| bench | `bench-dip`، `box-squat`، `decline-push-up`، `dragon-flag`، `incline-push-up`، `reverse-hyperextension` |
| captains-chair | `captains-chair-knee-raise` |
| decline-bench | `decline-crunch`، `decline-sit-up` |
| medicine-ball | `medicine-ball-chest-pass`، `medicine-ball-slam` |
| parallel-bars | `dips` |
| parallettes | `l-sit` |
| plate | `plate-front-raise`، `plate-pinch-hold` |
| plyo-box | `box-jump`، `step-ups` |
| squat-rack + barbell | `feet-elevated-inverted-row`، `inverted-row` |
| stability-ball | `stability-ball-crunch`، `stability-ball-hamstring-curl`، `stability-ball-knee-tuck`، `stability-ball-pike`، `stability-ball-rollout`، `stability-ball-wall-squat` |
| step | `calf-raises`، `lateral-step-up`، `single-leg-calf-raise`، `step-down` |
| towel | `sliding-hamstring-curl` |
| wrist-roller + plate | `wrist-roller` |

- معدات وزن الجسم الثابتة مثل المتوازي وحامل الـL-sit ومرساة Nordic تحتاج اتفاقًا على حدود فئة المحطات. سجّل معدات المقاومة المتخصصة مثل عجلة البطن وكرات المقاومة والأقراص كما هي في التدقيق إلى حين القرار.
- الزوايا التي تعتمد على مقعد ثابت يمكن مراجعتها كدعم للحركة بحسب معنى «بدون أدوات». أي معدة لازمة جوهريًا للحركة تستلزم تمثيلًا صريحًا قبل التصدير.
- أوصي بتجربة تعيين Farmer’s Walk ونسخ الحمل لنوع المدة والوزن فقط عندما يكون الزمن معيار الجولة المعتمد. الحركات التي تعتمد على المسافة مثل Broad Jump تبقى معلّقة.
- `tibialis` خارج التحويل المعتمد. Copenhagen Plank وجهاز ضم الفخذ يحتاجان اتفاقًا على موضع المقربات ضمن الفئات الاثنتي عشرة.
- Pull-Up وDip مرشحان لتتبّع وزن الجسم مع الحمل الإضافي. Assisted Pull-Up على الجهاز يستخدم وزن المساعدة، بينما المساعدة بالـTRX لا تقاس بالطريقة نفسها.

## 4. قرارات السجلات الإضافية

| الإجراء المقترح | العدد |
| --- | --- |
| compare_alias | 4 |
| compare_split | 15 |
| exclude | 6 |
| merge | 19 |

| السجل | الأصل المصوّر | التوصية | السبب والخطوة التالية |
| --- | --- | --- | --- |
| band-good-morning | good-morning | compare_split | Distinct band resistance and repeatable repetitions. |
| band-overhead-triceps-extension | overhead-triceps-extension | compare_split | Band setup differs from the dumbbell parent. |
| barbell-rollout | ab-wheel-rollout | compare_split | Barbell replaces the wheel; rod and plate geometry differ. Recommend repsOnly as the barbell acts as the roller, not load recorded for each rep. |
| cable-fly | cable-crossover | compare_alias | Generic name overlaps high, low and crossover versions. |
| cable-lying-leg-curl | leg-curl | compare_split | Cable and ankle attachment replace the machine lever. |
| cable-reverse-curl | reverse-curl | compare_split | Cable resistance replaces the EZ-bar parent. |
| hamstring-curl | leg-curl | compare_alias | Generic name covers lying, seated and standing curls. |
| kettlebell-front-rack-carry | dumbbell-front-rack-carry | compare_split | Distinct tool; same open duration versus distance decision as the parent. |
| lunge | reverse-lunge | compare_alias | Generic name is broader than reverse lunge; verify whether this should remain search-only. |
| military-press | overhead-press | compare_alias | Can denote a stricter stance; verify whether distinction matters for this library. |
| monster-walk | band-lateral-walk | compare_split | Diagonal stepping differs from the lateral parent. |
| neutral-grip-seated-row | seated-cable-row | compare_split | Check parent attachment and V-bar candidate before creating a second history. |
| rope-pushdown | tricep-pushdowns | compare_split | Thumbnail of the canonical cable exercise appears to show a rope attachment already. Verify full-size before choosing merge. |
| scissor-kicks | flutter-kicks | compare_split | Horizontal crossing differs from the parent vertical kicks. |
| single-arm-cable-lat-pulldown | lat-pulldown | compare_split | Unilateral kneeling cable setup differs from the bilateral seated parent. |
| stiff-leg-deadlift | romanian-deadlift | compare_split | Check knee position and intent against RDL before creating a separate history. |
| v-bar-row | seated-cable-row | compare_split | Likely same as neutral-grip-seated-row if the handle matches; combine these labels under the appropriate ID. Source parent appears to use a compact neutral attachment; verify before splitting. |
| walking-lunge | dumbbell-lunge | compare_split | Continuous travel differs from returning to the starting position. |
| wide-grip-lat-pulldown | lat-pulldown | compare_split | Wide grip changes the version if it is distinct from the default pulldown. |

المقارنة داخل التعريفات الأساسية تشمل Cable Crossover مع High-to-Low Cable Fly، ونسخ Leg Press الأفقية، واتجاه دوران الكيبل. تفاصيل المشاهدة موجودة في عمود `note` بالتدقيق.

## 5. المصادر والمراجعة المتخصصة

| حالة المحتوى للتعريفات والنسخ المؤجلة | العدد |
| --- | --- |
| content_missing_source | 354 |
| content_needs_review | 10 |

**23** مرشحًا يحتاج مراجعة متخصصة. تشمل القائمة حركات الرفع الانفجاري، الثبات المعقد، تمارين الرقبة وإعدادات المساعدة. مسودات Plank وBench Press وRDL تحتوي النص العربي والإنجليزي المربوط بالمراجع. ما زالت مسودات.

`assisted-dip-machine`، `assisted-pull-up`، `band-external-rotation`، `band-internal-rotation`، `box-jump`، `copenhagen-plank`، `dips`، `dragon-flag`، `glute-ham-raise`، `handstand-push-up`، `hang-clean`، `lateral-neck-raise`، `muscle-up`، `neck-extension`، `neck-flexion`، `nordic-hamstring-curl`، `overhead-squat`، `power-clean`، `push-jerk`، `reverse-nordic`، `snatch`، `turkish-get-up`، `wall-handstand-hold`

المراجع الحالية تغطي حالات بعينها فقط. ملفات ACE وNSCA وNASM مراجع للحقائق والصياغة المستقلة، وتظل حقوق نصوصها وصورها منفصلة عن ترخيص المصدر الخام.

## 6. حالة الصور

فك الترميز وقراءة البكسلات **796** إطارًا، وعدد المسارات اليتيمة **0**. المعاينة شملت **60** تعريفًا. حالات الحركة أدناه تخص التعريفات الأساسية المقترحة أو قيد المراجعة.

| حالة الحركة | عدد التعريفات الأساسية |
| --- | --- |
| animation_needs_review | 306 |
| animation_ready | 25 |
| static_only_or_missing | 14 |

| حالة الوسائط | عدد التعريفات الأساسية |
| --- | --- |
| media_complete | 25 |
| media_missing | 2 |
| media_needs_review | 304 |
| media_single | 14 |

`animation_ready` توصية بصرية أولية للإطارات التي بدت متسقة في العينة. بعض الإطارات المبينة كـ`media_single` حالتها العددية مؤكدة وتنتظر اعتماد العرض البصري. تظهر العينات التي لم تعاين تحت `pending` في CSV.

### طلبات الصور الجديدة المؤكدة أو المشروطة

| التمرين | الإطارات | قياس المرجع | زاوية المرجع | سبب أو شرط الإنشاء |
| --- | --- | --- | --- | --- |
| flutter-kicks | `end` | 1024×768 | side view | Frames repeat almost the same leg arrangement; movement pair needs a genuine second pose. |
| turkish-get-up | `start`، `mid` | 1024×768 | three-quarter front view | Start has a stray repeated element below the figure and the intermediate view clips limbs/weight; replace and review sequence. |
| band-good-morning | start، end | 990×792 | side view | مشروط باعتماد الفصل. Distinct band resistance and repeatable repetitions. |
| band-overhead-triceps-extension | start، end | 768×1024 | side view | مشروط باعتماد الفصل. Band setup differs from the dumbbell parent. |
| barbell-rollout | start، end | 990×792 | side view | مشروط باعتماد الفصل. Barbell replaces the wheel; rod and plate geometry differ. Recommend repsOnly as the barbell acts as the roller, not load recorded for each rep. |
| cable-lying-leg-curl | start، end | 1536×512 | side view | مشروط باعتماد الفصل. Cable and ankle attachment replace the machine lever. |
| cable-reverse-curl | start، end | 768×1024 | three-quarter front view | مشروط باعتماد الفصل. Cable resistance replaces the EZ-bar parent. |
| kettlebell-front-rack-carry | start، end | 768×1024 | three-quarter front view | مشروط باعتماد الفصل. Distinct tool; same open duration versus distance decision as the parent. |
| single-arm-cable-lat-pulldown | start، end | 886×886 | three-quarter front view | مشروط باعتماد الفصل. Unilateral kneeling cable setup differs from the bilateral seated parent. |

للصور البديلة استخدم خلفية الفحم، والإضاءة الجانبية الزرقاء الخفيفة، والشخصية ذات الملامح المحايدة، مع تثبيت الكاميرا والقص والمعدة بين الإطارات. تُحفظ كل صورة WebP منفصلة.

## قرار المالك

| حالة قرار المالك | عدد السجلات |
| --- | --- |
| معتمد | 0 |
| مستبعد | 0 |
| أُعيد للمراجعة | 0 |
| بلا قرار | 459 |
| مراجعات الصور المحفوظة | 0 |

راجع سياسة المتوازي والأدوات الخاصة، واستثناء RDL بالبار، والنسخ التي تقترح الفصل أو الدمج، والحركات خارج القياسات الحالية. بعد الموافقة تبدأ مراجعة المحتوى والإطارات غير المعاينة وتوليد حزمة الإصدار.
