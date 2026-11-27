"use strict";

const MEDIA_LABELS = {
  suitable: "الصور مناسبة", single_frame: "صورة واحدة فقط", needs_media: "تحتاج صورًا جديدة أو تعديلًا",
};
const DIFFICULTY_LABELS = { beginner: "مبتدئ", intermediate: "متوسط", advanced: "متقدم" };
const ISSUE_LABELS = {
  general: "ملاحظة عامة", name: "اسم غير مناسب", classification: "عضلة أو معدة غير صحيحة",
  merge: "تمرين مختلف دُمج بالخطأ", image: "الصورة لا تمثل التمرين", exclude: "تمرين أريد استبعاده",
};
const PAGE_SIZE = 24;
const gallery = { data: null, page: 0, sending: false };
const galleryFilters = ["final-search", "final-muscle", "final-equipment", "final-activity", "final-images"];

function searchKey(value) {
  return value.normalize("NFKC").toLowerCase()
    .replace(/[أإآٱ]/g, "ا").replace(/[ىی]/g, "ي").replace(/ک/g, "ك").replace(/ة/g, "ه")
    .replace(/[٠-٩]/g, (digit) => String(digit.charCodeAt(0) - 0x660))
    .replace(/[۰-۹]/g, (digit) => String(digit.charCodeAt(0) - 0x6f0))
    .replace(/[\p{M}\u0640]/gu, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

function searchExercises(exercises, query) {
  const phrase = searchKey(query);
  if (!phrase) return exercises;
  const words = phrase.split(" ");
  const matches = [];
  for (const row of exercises) {
    const values = [row.nameAr, row.nameEn, row.sourceId, row.exerciseId, ...row.aliases.ar, ...row.aliases.en,
      ...(row.merged ?? []).flatMap((member) => [member.sourceId, member.legacyId])].filter(Boolean);
    const normalized = values.map(searchKey);
    if (words.every((word) => normalized.some((value) => value.includes(word)))) {
      const rank = normalized.includes(phrase) ? 0 : normalized.some((value) => value.includes(phrase)) ? 1 : 2;
      matches.push({ row, rank });
    }
  }
  return matches.sort((a, b) => a.rank - b.rank).map((match) => match.row);
}

function showGallery() {
  for (const [view, nav] of [["workspace", "open-catalog"], ["identity-workspace", "open-identity"]]) {
    $(view).hidden = true;
    $(nav).setAttribute("aria-pressed", "false");
  }
  $("final-workspace").hidden = false;
  $("open-final").setAttribute("aria-pressed", "true");
  document.body.dataset.view = "final";
  loadGallery();
}

function photoLabel(status) {
  return badge(MEDIA_LABELS[status], status === "suitable" ? "include" : status === "needs_media" ? "review" : "outline");
}

function equipmentText(row) {
  return row.equipmentDetail.ar || row.equipmentDetail.en || "غير محددة";
}

function equipmentFilterValue(row) {
  return row.equipment ?? `detail:${row.equipmentDetail.en ?? "unknown"}`;
}

function optionSet(id, options, emptyLabel) {
  const select = $(id);
  const selected = select.value;
  select.replaceChildren(option("", emptyLabel), ...options.map(([value, label]) => option(value, label)));
  if (options.some(([value]) => value === selected)) select.value = selected;
}

function showDataset(data) {
  gallery.data = data;
  const { catalog } = data;
  if (!catalog) {
    $("final-summary").textContent = "أنشئ الكتالوج بالأمر python3 -B tools/consolidate.py ثم حدّث الصفحة.";
    return;
  }
  const { exercises, summary, taxonomy } = catalog;
  const equipment = new Map();
  for (const row of exercises) {
    const key = equipmentFilterValue(row);
    equipment.set(key, row.equipment ? taxonomy.equipment[row.equipment][1] : equipmentText(row));
  }
  const alphabetical = (a, b) => a[1].localeCompare(b[1], "ar");
  optionSet("final-muscle", Object.entries(taxonomy.muscles).sort(alphabetical), "كل العضلات");
  optionSet("final-equipment", [...equipment].sort(alphabetical), "كل المعدات");
  optionSet("final-activity", [["strength", "قوة"], ["cardio", "كارديو"]], "كل الأنشطة");
  optionSet("final-images", Object.entries(MEDIA_LABELS), "كل حالات الصور");
  $("final-toolbar").hidden = $("final-results-bar").hidden = $("open-final-approval").hidden = false;
  const approval = catalog.approval ? " · معتمد من المالك" : "";
  $("final-summary").textContent = `${number.format(summary.definitions)} تمرينًا · ${number.format(summary.activities.strength ?? 0)} قوة · ${number.format(summary.activities.cardio ?? 0)} كارديو${approval}`;
  $("open-final-approval").textContent = data.pending.length
    ? `الموافقة النهائية · ${number.format(data.pending.length)}` : "الموافقة النهائية";
  renderGallery();
}

function finalError(message) {
  $("final-error").textContent = message;
  $("final-error").hidden = !message;
}

async function loadGallery() {
  try {
    const data = await request("/api/final");
    finalError("");
    showDataset(data);
  } catch {
    $("final-summary").textContent = "تعذّر تحميل المكتبة المنظّفة.";
    finalError("أعد تشغيل أداة المراجعة المحلية ثم حدّث الصفحة.");
  }
}

function renderGallery() {
  if (!gallery.data?.catalog) return;
  const { catalog, pending } = gallery.data;
  const [query, muscle, equipment, activity, images] = galleryFilters.map((id) => $(id).value);
  const filtered = searchExercises(catalog.exercises, query).filter((row) =>
    (!muscle || row.primaryMuscle === muscle) &&
    (!equipment || equipmentFilterValue(row) === equipment) &&
    (!activity || row.activity === activity) &&
    (!images || row.media.status === images));
  const pages = Math.ceil(filtered.length / PAGE_SIZE);
  gallery.page = Math.max(0, Math.min(gallery.page, pages - 1));
  const start = gallery.page * PAGE_SIZE;
  $("final-result-count").textContent = `${number.format(filtered.length)} تمرينًا`;
  $("final-pages").hidden = pages <= 1;
  $("final-page-label").textContent = pages ? `صفحة ${number.format(gallery.page + 1)} من ${number.format(pages)}` : "";
  $("final-previous").disabled = gallery.page <= 0;
  $("final-next").disabled = gallery.page + 1 >= pages;
  const rows = filtered.slice(start, start + PAGE_SIZE);
  const saved = new Set(pending);
  $("final-cards").replaceChildren(...(rows.length ? rows.map((row) => exerciseCard(row, saved.has(row.sourceId))) :
    [element("p", "لا توجد تمارين تطابق البحث والفلاتر.", "empty-state")]));
}

function cardImage(row) {
  const reference = row.media.card ?? row.media.references[0];
  const picture = button(null, () => openExercise(row), "final-card-picture");
  picture.setAttribute("aria-label", `عرض صور ${row.nameAr}`);
  if (reference) {
    const img = element("img");
    img.src = `/${reference.path}`;
    img.alt = row.nameAr;
    img.loading = "lazy";
    img.addEventListener("error", () => img.replaceWith(element("span", "الصورة غير متاحة")));
    picture.append(img);
    if (!row.media.card) picture.append(element("span", "صورة مرجعية", "reference-label"));
  } else {
    picture.append(element("span", "الصورة قيد الاستكمال"));
  }
  return picture;
}

function exerciseFacts(row) {
  const description = element("dl", null, "final-facts");
  const muscle = gallery.data.catalog.taxonomy.muscles[row.primaryMuscle];
  for (const [label, text] of [
    ["العضلة الرئيسية", muscle ?? "غير منطبقة"],
    ["المعدات", equipmentText(row)],
    ["المستوى", DIFFICULTY_LABELS[row.difficulty] ?? "غير محسوم"],
    ["النشاط", row.activity === "cardio" ? "Cardio" : "Strength"],
  ]) {
    const detail = element("dd");
    detail.append(isolated(text));
    description.append(element("dt", label), detail);
  }
  return description;
}

function aliasDetails(row) {
  const section = element("details", null, "final-aliases");
  section.append(element("summary", "الأسماء البديلة"));
  for (const lang of ["ar", "en"]) {
    const text = element("p", row.aliases[lang].join(lang === "ar" ? "، " : ", ") || "—");
    text.dir = lang === "ar" ? "rtl" : "ltr";
    text.lang = lang;
    section.append(text);
  }
  return section;
}

function exerciseCard(row, pending) {
  const card = element("article", null, "panel final-card");
  card.dataset.sourceId = row.sourceId;
  const body = element("div", null, "final-card-body");
  const english = element("p", row.nameEn, "final-name-en");
  english.dir = "ltr";
  english.lang = "en";
  const tags = element("div", null, "badges");
  tags.append(photoLabel(row.media.status));
  if (row.merged.length) tags.append(badge(`${number.format(row.merged.length)} سجلات مرتبطة`, "outline"));
  if (pending) tags.append(badge("مراجعة محفوظة", "review"));
  const open = button("التفاصيل والمراجعة", () => openExercise(row), "text-button final-card-open");
  body.append(element("h2", row.nameAr), english, tags, exerciseFacts(row), aliasDetails(row), open);
  card.append(cardImage(row), body);
  return card;
}

function originalFrames(row) {
  const box = element("section", null, "final-detail-section");
  const frames = row.media.references;
  box.append(element("h3", "الإطارات الأصلية"));
  if (row.media.issue) box.append(element("p", row.media.issue.reason, "notes"));
  if (row.media.matchingReason) box.append(element("p", row.media.matchingReason, "muted"));
  if (!frames.length) box.append(element("p", "تحتاج هذه الحركة صورًا خاصة بها.", "empty-state"));
  const grid = element("div", null, "frame-grid final-detail-frames");
  const valid = new Set(row.media.frames.map((frame) => frame.path));
  for (const frame of frames) {
    const visual = renderFrame({ ...frame, status: "decoded" }, null);
    if (!valid.has(frame.path)) visual.querySelector("figcaption").append(element("span", "مرجعي"));
    grid.append(visual);
  }
  box.append(grid);
  return box;
}

function provenance(row) {
  const section = element("details", null, "final-provenance");
  section.append(element("summary", "المعرّف والسجلات المدمجة"));
  const id = element("p");
  id.append(isolated(row.exerciseId), isolated(` · ${row.sourceId}`));
  section.append(id);
  if (row.merged.length) {
    const list = element("ul");
    for (const member of row.merged) {
      const item = element("li");
      item.append(isolated(`${member.sourceName} · ${member.sourceId}`), element("p", member.reason));
      list.append(item);
    }
    section.append(list);
  }
  return section;
}

function formField(title, node) {
  const label = element("label", title);
  label.append(node);
  return label;
}

function correctionForm(row) {
  const draft = gallery.data.drafts[row.sourceId];
  const form = element("form", null, "final-correction");
  form.append(element("h3", "ملاحظات المراجعة النهائية"));
  const selects = element("div", null, "final-correction-grid");
  const type = element("select");
  type.append(...Object.entries(ISSUE_LABELS).map(([value, label]) => option(value, label)));
  type.value = draft?.issue ?? "general";
  selects.append(formField("نوع الملاحظة", type));
  const inputAr = element("input");
  const inputEn = element("input");
  for (const [input, lang, key] of [[inputAr, "ar", "nameAr"], [inputEn, "en", "nameEn"]]) {
    input.type = "text";
    input.lang = lang;
    input.dir = lang === "ar" ? "rtl" : "ltr";
    input.maxLength = 150;
    input.value = draft?.value[key] ?? "";
    input.placeholder = row[key];
    selects.append(formField(lang === "ar" ? "اسم عربي مصحح" : "اسم إنجليزي مصحح", input));
  }
  const muscle = element("select");
  const equipment = element("select");
  if (row.activity === "strength") {
    muscle.append(option("", "دون تصحيح"), ...Object.entries(gallery.data.catalog.taxonomy.muscles)
      .map(([value, label]) => option(value, label)));
    muscle.value = draft?.value.muscle ?? "";
    equipment.append(option("", "دون تصحيح"), option("unset", "غير محددة في العقد"),
      ...Object.entries(gallery.data.catalog.taxonomy.equipment).map(([value, labels]) => option(value, labels[1])));
    equipment.value = draft?.value.equipment === null ? "unset" : draft?.value.equipment ?? "";
    selects.append(formField("عضلة رئيسية مصححة", muscle), formField("معدات مصححة", equipment));
  }
  const restorable = row.merged.filter((member) => member.canRestore);
  const splits = new Map();
  for (const member of restorable) {
    const checkbox = element("input");
    checkbox.type = "checkbox";
    checkbox.checked = draft?.splitSources.includes(member.sourceId) ?? false;
    selects.append(formField(`استعادة تعريف ${member.sourceName}`, checkbox));
    splits.set(member.sourceId, checkbox);
  }
  const remove = element("input");
  const image = element("input");
  for (const [control, key, title] of [[remove, "exclude", "استبعاد من المكتبة"], [image, "image", "إعادة مراجعة الصور"]]) {
    control.type = "checkbox";
    control.checked = draft?.[key] ?? false;
    selects.append(formField(title, control));
  }
  const note = element("textarea");
  note.value = draft?.note ?? "";
  note.rows = 3;
  note.maxLength = 1500;
  const status = element("p", null, "save-status");
  status.setAttribute("role", "status");
  const submit = element("button", "حفظ المراجعة", "primary-button");
  submit.type = "submit";
  form.append(selects, formField("ملاحظتك", note), status, submit);
  if (draft && gallery.data.pending.includes(row.sourceId)) {
    form.append(button("حذف المسودة", () => save(null), "text-button"));
  }

  async function save(entry) {
    if (gallery.sending) return;
    gallery.sending = true;
    submit.disabled = true;
    status.textContent = "جارٍ الحفظ…";
    status.classList.remove("error");
    try {
      const data = await request("/api/final-review", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: row.sourceId, previous: draft ?? null, revision: gallery.data.revision, entry }),
      });
      showDataset(data);
      openExercise(row, entry ? "حُفظت المراجعة على القرص." : "أزيلت المسودة.");
    } catch (error) {
      status.textContent = error.status === 409 ? "تغيّرت البيانات. أعد فتح البطاقة بعد تحديث الصفحة." : "تعذّر الحفظ. أضف تصحيحًا واضحًا أو ملاحظة.";
      status.classList.add("error");
    } finally {
      gallery.sending = false;
      submit.disabled = false;
    }
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const value = {};
    if (inputAr.value.trim()) value.nameAr = inputAr.value.trim();
    if (inputEn.value.trim()) value.nameEn = inputEn.value.trim();
    if (muscle.value) value.muscle = muscle.value;
    if (equipment.value) value.equipment = equipment.value === "unset" ? null : equipment.value;
    save({
      issue: type.value, value, note: note.value.trim(),
      exclude: remove.checked || type.value === "exclude", image: image.checked || type.value === "image",
      splitSources: [...splits].filter(([, control]) => control.checked).map(([key]) => key),
    });
  });
  return form;
}

function openExercise(row, message) {
  const dialog = $("final-detail-dialog");
  $("final-detail-title").textContent = row.nameAr;
  const subtitle = element("p", row.nameEn, "final-name-en");
  subtitle.dir = "ltr";
  const sections = [subtitle, photoLabel(row.media.status), exerciseFacts(row)];
  if (row.cardioStatus) sections.push(element("p", "نشاط معتمد في V1. تفاصيل التتبع بانتظار العقد.", "muted"));
  if (row.muscleRationale) sections.push(element("p", row.muscleRationale, "muted"));
  if (row.difficultyReference) {
    const link = element("a", "مرجع مستوى الصعوبة");
    link.href = row.difficultyReference;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    sections.push(link);
  }
  if (message) sections.push(element("p", message, "save-status"));
  $("final-detail-body").replaceChildren(...sections, originalFrames(row), aliasDetails(row), provenance(row), correctionForm(row));
  if (!dialog.open) dialog.showModal();
}

function openApproval() {
  const dialog = $("final-approval-dialog");
  const { token, catalog, drafts, pending, unresolved } = gallery.data;
  const items = new Map(catalog.exercises.map((row) => [row.sourceId, row]));
  const body = $("final-approval-body");
  const warning = unresolved.length ? "أكمل الاسم أو التصنيف أو هوية التمرين في الملاحظات المعلّقة ثم اعتمد النتيجة." :
    "يحفظ الاعتماد موافقتك ويطبّق التصحيحات والاستبعادات المحددة على الكتالوج المنظّف.";
  body.replaceChildren(element("p", warning, "notes"));
  if (pending.length) {
    const list = element("ul", null, "final-approval-list");
    for (const key of pending) {
      const row = element("li");
      const exercise = items.get(key);
      const label = button(exercise?.nameAr ?? key, () => {
        dialog.close();
        if (exercise) openExercise(exercise);
      }, "text-button");
      row.append(label, badge(ISSUE_LABELS[drafts[key].issue]), ...(unresolved.includes(key) ? [badge("تحتاج تصحيحًا", "review")] : []));
      list.append(row);
    }
    body.append(list);
  }
  const status = element("p", null, "save-status");
  status.setAttribute("role", "status");
  const submit = button("اعتماد وتطبيق التصحيحات", async () => {
    if (gallery.sending) return;
    gallery.sending = true;
    submit.disabled = true;
    status.classList.remove("error");
    status.textContent = "جارٍ اعتماد الكتالوج وتوليد التقارير…";
    try {
      const data = await request("/api/final-approve", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }),
      });
      showDataset(data);
      dialog.close();
    } catch (error) {
      status.textContent = error.status === 409 ? "تغيّرت المراجعات. حدّث الصفحة وافتح الاعتماد مجددًا." :
        `تعذّر الاعتماد. ${error.status === 400 ? error.message : "راجع الخادم المحلي."}`;
      status.classList.add("error");
      submit.disabled = false;
    } finally {
      gallery.sending = false;
    }
  }, "primary-button");
  submit.id = "confirm-final-approval";
  submit.disabled = Boolean(unresolved.length);
  body.append(status, submit);
  dialog.showModal();
}

function changeGalleryPage(direction) {
  gallery.page += direction;
  renderGallery();
  $("final-results-bar").scrollIntoView({ block: "nearest" });
}

$("open-final").addEventListener("click", showGallery);
$("open-final-approval").addEventListener("click", openApproval);
$("close-final-approval").addEventListener("click", () => $("final-approval-dialog").close());
$("close-final-detail").addEventListener("click", () => $("final-detail-dialog").close());
$("final-previous").addEventListener("click", () => changeGalleryPage(-1));
$("final-next").addEventListener("click", () => changeGalleryPage(1));
for (const id of galleryFilters) {
  $(id).addEventListener(id === "final-search" ? "input" : "change", () => {
    gallery.page = 0;
    renderGallery();
  });
}
$("final-clear-filters").addEventListener("click", () => {
  for (const id of galleryFilters) $(id).value = "";
  gallery.page = 0;
  renderGallery();
});

loadGallery();
