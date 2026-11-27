"use strict";

const GROUPS = [
  ["all", "كل التمارين"],
  ["exclude", "Excluded"],
  ["review", "Needs Review"],
  ["include", "Accepted"],
];
const decisionLabels = { include: "معتمد", exclude: "مستبعد", review: "أُعيد للمراجعة" };
const photoLabels = {
  accepted: "الصور مقبولة",
  replace: "تحتاج استبدالًا",
  static: "صور ثابتة فقط",
  review: "تحتاج مراجعة إضافية",
};
const mediaLabels = {
  media_complete: "سلسلة متسقة في العينة",
  media_single: "إطار واحد",
  media_needs_review: "بانتظار المعاينة أو تحتاج تعديلًا",
  media_missing: "لا صور صالحة أو معتمدة في المعاينة الأولية",
};
const animationLabels = {
  animation_ready: "مرشحة للأنيميشن",
  animation_needs_review: "الأنيميشن يحتاج مراجعة",
  static_only_or_missing: "عرض ثابت أو لا صور",
};
const roleLabels = { start: "البداية", mid: "المنتصف", end: "النهاية", hold: "الثبات" };
const muscleLabels = {
  chest: "الصدر", back: "الظهر", shoulders: "الأكتاف", biceps: "العضلة ذات الرأسين",
  triceps: "العضلة ثلاثية الرؤوس", forearms: "الساعدان", quads: "الفخذ الأمامي",
  hamstrings: "الفخذ الخلفي", glutesAndHips: "الأرداف والوركان", calves: "السمانتان",
  abs: "البطن", other: "أخرى",
};
const equipmentLabels = {
  noEquipment: "بدون معدات", dumbbell: "دمبل", barbell: "بار", machines: "أجهزة",
  cable: "كيبل", smith: "جهاز سميث", kettlebell: "كتل بيل", resistanceBand: "شريط مقاومة",
  pullupBar: "عقلة", TRX: "TRX",
};
const trackingLabels = {
  weightReps: "الوزن والتكرارات", repsOnly: "التكرارات فقط",
  bodyweightAddedReps: "وزن الجسم مع حمل إضافي", assistedReps: "وزن المساعدة والتكرارات",
  durationOptionalWeight: "المدة مع وزن اختياري",
};
const actionLabels = {
  merge: "مرادف لنفس التمرين", compare_alias: "اسم محتمل للدمج ويحتاج تحققًا",
  compare_split: "مرشحة لتعريف مستقل", split: "تعريف مستقل", exclude: "مقترحة للاستبعاد",
};

const $ = (id) => document.getElementById(id);
const number = new Intl.NumberFormat("ar");
const state = { records: [], byId: new Map(), owner: {}, group: "all", visible: [], selected: null, saving: false };
const filters = ["search", "muscle", "equipment", "owner-filter", "photo-filter"];
let previewTimer;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text, onClick, className) {
  const control = element("button", text, className);
  control.type = "button";
  control.addEventListener("click", onClick);
  return control;
}

function isolated(text) {
  return element("bdi", text);
}

function option(value, text) {
  const item = element("option", text);
  item.value = value;
  return item;
}

function badge(text, style = "") {
  return element("span", text, `badge ${style}`);
}

function groupName(value) {
  return GROUPS.find(([key]) => key === value)[1];
}

function summarize() {
  const decisions = Object.values(state.owner.decisions);
  const total = state.records.length;
  $("progress-summary").hidden = false;
  $("owner-totals").hidden = false;
  $("progress-text").textContent = `قرارات المالك ${number.format(decisions.length)} / ${number.format(total)}`;
  $("image-progress").textContent = `مراجعات الصور ${number.format(Object.keys(state.owner.media).length)}`;
  $("owner-progress").max = total;
  $("owner-progress").value = decisions.length;
  $("owner-totals").replaceChildren(
    ...Object.entries(decisionLabels).map(([key, label]) =>
      badge(`${label} ${number.format(decisions.filter((value) => value === key).length)}`, key)),
    badge(`بلا قرار ${number.format(total - decisions.length)}`, "outline"),
  );
  const variants = state.records.filter((record) => record.parentSource).length;
  $("library-summary").textContent = `${number.format(total - variants)} تمرينًا أساسيًا و${number.format(variants)} سجلًا إضافيًا. المجموعات تعرض ترشيحات الوكيل.`;
}

function renderGroups() {
  $("groups").replaceChildren(...GROUPS.map(([key, label]) => {
    const count = key === "all" ? state.records.length :
      state.records.filter((record) => record.proposal.decision === key).length;
    const item = button(null, () => {
      state.group = key;
      refresh();
    }, "group");
    const groupLabel = element("span", null, "group-label");
    groupLabel.append(element("span", null, `group-dot ${key}`), isolated(label));
    item.append(groupLabel, element("span", number.format(count), "group-count"));
    item.setAttribute("aria-pressed", state.group === key);
    return item;
  }));
}

function setupFilters(data) {
  $("muscle").replaceChildren(option("", "كل العضلات"),
    ...data.muscles.map((key) => option(key, muscleLabels[key])), option("unset", "بلا تصنيف"));
  $("equipment").replaceChildren(option("", "كل المعدات"),
    ...data.equipment.map((key) => option(key, equipmentLabels[key])), option("unset", "بلا تصنيف"));
  $("owner-filter").replaceChildren(option("", "كل القرارات"), option("unreviewed", "بلا قرار"),
    option("reviewed", "له قرار محفوظ"), ...Object.entries(decisionLabels).map(([key, label]) => option(key, label)));
  const photos = element("optgroup");
  photos.label = "مراجعة المالك";
  photos.append(option("owner:unreviewed", "بلا مراجعة صور"), ...Object.entries(photoLabels)
    .map(([key, label]) => option(`owner:${key}`, label)));
  const source = element("optgroup");
  source.label = "الأصول والمعاينة الأولية";
  source.append(option("original:none", "بلا صورة أصلية صالحة للسجل"),
    ...Object.entries(mediaLabels).map(([key, label]) => option(`source:${key}`, label)));
  $("photo-filter").replaceChildren(option("", "كل حالات الصور"), photos, source);
}

function searchText(value) {
  return value.normalize("NFC").toLocaleLowerCase().replace(/[-_:]+/g, " ").replace(/\s+/g, " ").trim();
}

function matchesFilters(record) {
  const { proposal } = record;
  if (state.group !== "all" && proposal.decision !== state.group) return false;
  const words = searchText($("search").value).split(" ").filter(Boolean);
  if (words.length && !words.every((word) => record.search.includes(word))) return false;
  const muscle = $("muscle").value;
  if (muscle === "unset" ? proposal.primaryMuscles.length : muscle && !proposal.primaryMuscles.includes(muscle)) return false;
  const equipment = $("equipment").value;
  if (equipment && (proposal.equipment ?? "unset") !== equipment) return false;
  const owner = state.owner.decisions[record.id];
  const decision = $("owner-filter").value;
  if (decision === "reviewed" ? !owner : decision && (owner ?? "unreviewed") !== decision) return false;
  const photo = $("photo-filter").value;
  if (photo.startsWith("owner:")) return photo.slice(6) === (state.owner.media[record.id]?.status ?? "unreviewed");
  if (photo === "original:none") return !record.frames.some((frame) => frame.status === "decoded");
  if (photo.startsWith("source:")) return photo.slice(7) === (record.parentSource?.media.status ?? record.media.status);
  return true;
}

function clearFilters() {
  for (const id of filters) $(id).value = "";
}

function syncHash() {
  const hash = state.selected ? `#${encodeURIComponent(state.selected)}` : "";
  if (location.hash !== hash) history.replaceState(null, "", `/${hash}`);
}

function refresh({ preferred = state.selected, fallback = 0, updateHash = true } = {}) {
  renderGroups();
  state.visible = state.records.filter(matchesFilters);
  state.selected = state.visible.some((record) => record.id === preferred)
    ? preferred : state.visible[Math.min(fallback, state.visible.length - 1)]?.id ?? null;
  if (updateHash) syncHash();
  renderQueue();
  renderDetail();
}

function renderQueue() {
  $("result-count").textContent = `${number.format(state.visible.length)} نتيجة`;
  const queue = $("queue-list");
  const fragment = document.createDocumentFragment();
  let group = "";
  for (const record of state.visible) {
    if (state.group === "all" && group !== record.proposal.decision) {
      group = record.proposal.decision;
      fragment.append(element("h3", groupName(group), "queue-heading"));
    }
    const row = button(null, () => select(record.id), "queue-item");
    row.dataset.record = record.id;
    row.setAttribute("aria-current", state.selected === record.id);
    const name = element("span", null, "queue-name");
    name.append(isolated(record.name), element("small", record.id));
    const value = state.owner.decisions[record.id];
    row.append(name, element("span", decisionLabels[value] ?? "—", `queue-state ${value ?? ""}`));
    fragment.append(row);
  }
  if (!state.visible.length) fragment.append(element("p", "لا تمارين تطابق الفلاتر.", "empty-state"));
  queue.replaceChildren(fragment);
  revealSelected();
}

function revealSelected() {
  const queue = $("queue-list");
  const row = queue.querySelector('[aria-current="true"]');
  if (!row) return;
  const container = queue.getBoundingClientRect();
  const selected = row.getBoundingClientRect();
  if (selected.top < container.top + 35) queue.scrollTop += selected.top - container.top - 35;
  if (selected.bottom > container.bottom) queue.scrollTop += selected.bottom - container.bottom;
}

function select(key) {
  if (state.selected === key) return;
  state.selected = key;
  syncHash();
  const queue = $("queue-list");
  queue.querySelector('[aria-current="true"]')?.setAttribute("aria-current", "false");
  queue.querySelector(`[data-record="${CSS.escape(key)}"]`)?.setAttribute("aria-current", "true");
  revealSelected();
  if (!state.saving) showStatus("");
  renderDetail();
}

function fromHash() {
  try {
    return decodeURIComponent(location.hash.slice(1));
  } catch {
    return "";
  }
}

function openRelated(key) {
  if (!state.byId.has(key)) return;
  if (!state.visible.some((record) => record.id === key)) {
    clearFilters();
    state.group = "all";
  }
  const hash = `#${encodeURIComponent(key)}`;
  if (location.hash !== hash) history.pushState(null, "", `/${hash}`);
  showStatus("");
  refresh({ preferred: key });
}

function step(direction) {
  const index = state.visible.findIndex((record) => record.id === state.selected);
  const next = state.visible[index + direction];
  if (next) select(next.id);
}

function showStatus(text, isError = false) {
  $("save-status").textContent = text;
  $("save-status").classList.toggle("error", isError);
}

async function request(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw Object.assign(new Error(data.error), { status: response.status });
  return data;
}

async function save(section, record, value) {
  if (state.saving) return;
  const index = state.visible.findIndex((entry) => entry.id === record.id);
  state.saving = true;
  for (const control of $("detail").querySelectorAll("[data-save-control]")) control.disabled = true;
  showStatus("جارٍ الحفظ على القرص…");
  try {
    const data = await request("/api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ section, id: record.id, previous: state.owner[section][record.id] ?? null, value }),
    });
    state.owner = data.owner;
    showStatus(section === "decisions" ? `حُفظ قرار التمرين · ${record.name}` : `حُفظ قرار الصور · ${record.name}`);
    state.saving = false;
    summarize();
    refresh({ fallback: Math.max(0, index) });
  } catch (error) {
    state.saving = false;
    let message = "تعذّر الحفظ. تحقق من تشغيل الأداة وإمكانية الكتابة في مجلد المراجعة.";
    if (error.status === 400) message = `تعذّر حفظ الاختيار. ${error.message}`;
    if (error.status === 409) {
      try {
        state.owner = (await request("/api/catalog")).owner;
        summarize();
        refresh();
        message = "تغيّر القرار في نافذة أخرى. عُرضت النسخة المحفوظة، ويمكنك إعادة الاختيار.";
      } catch {
        message = "تغيّر القرار في نافذة أخرى. حدّث الصفحة لاستعادة آخر قرار محفوظ.";
      }
    }
    showStatus(message, true);
    for (const control of $("detail").querySelectorAll("[data-save-control]")) control.disabled = false;
  }
}

function detailHeader(record) {
  const { proposal } = record;
  const owner = state.owner.decisions[record.id];
  const header = element("header", null, "detail-header");
  const title = element("div", null, "detail-title");
  const heading = element("h2");
  heading.append(isolated(record.name));
  const badges = element("div", null, "badges");
  badges.append(badge(`ترشيح الوكيل · ${groupName(proposal.decision)}`, proposal.decision),
    badge(`المالك · ${decisionLabels[owner] ?? "بلا قرار"}`, "outline"));
  title.append(heading, badges);
  const ids = element("div", null, "id-line");
  for (const [label, value] of [
    ["معرّف المصدر", record.id],
    ["معرّف التطبيق المقترح", proposal.appId ?? proposal.proposedSplitId],
  ]) {
    const field = element("span", `${label} `);
    field.append(isolated(value ?? "غير محدد"));
    ids.append(field);
  }
  const actions = element("div", null, "exercise-actions");
  const row = element("div", null, "row-actions");
  for (const [value, label] of [["include", "اعتماد التمرين"], ["exclude", "استبعاد التمرين"], ["review", "إعادة فتح المراجعة"]]) {
    const control = button(label, () => save("decisions", record, value), value === "include" ? "accept-button" : "");
    control.dataset.saveControl = "";
    control.setAttribute("aria-pressed", owner === value);
    control.disabled = state.saving;
    row.append(control);
  }
  actions.append(
    element("p", `سبب الترشيح · ${record.reasonAr}`),
    element("p", `القرار الفعلي للكتالوج · ${decisionLabels[owner] ?? "بانتظار قرار المالك"}`),
    row,
  );
  if (owner === "include") {
    let issue;
    if (proposal.action === "merge" && state.owner.decisions[proposal.parentSourceId] !== "include") {
      issue = "يلزم اعتماد التمرين الأصلي أيضًا لإدراج المرادف.";
    } else if (record.parentSource && !["merge", "split"].includes(proposal.action)) {
      issue = "يلزم حسم هوية النسخة قبل الإصدار.";
    } else if (proposal.action !== "merge" && (!proposal.appId || !proposal.primaryMuscles.length ||
               !proposal.trackingType || proposal.equipmentNeedsDecision)) {
      issue = "يلزم استكمال التصنيف قبل الإصدار.";
    }
    if (issue) actions.append(element("p", issue, "muted"));
  }
  header.append(title, ids, actions);
  return header;
}

function sectionHeading(name, text) {
  const heading = element("div", null, "section-heading");
  const body = element("div");
  body.append(element("h3", name));
  if (text) body.append(element("p", text));
  heading.append(body);
  return heading;
}

function frameImage(frame) {
  const img = element("img");
  img.src = `/${frame.path}`;
  img.alt = `${roleLabels[frame.role]} · ${frame.role}`;
  return img;
}

function renderFrame(frame, owner) {
  const figure = element("figure", null, "frame");
  if (frame.width > 1.75 * frame.height) figure.classList.add("panorama");
  const unavailable = () => element("p", "هذا الإطار غير متاح.", "frame-placeholder");
  if (frame.status === "decoded") {
    const link = element("a", null, "frame-link");
    link.href = `/${frame.path}`;
    link.target = "_blank";
    link.rel = "noopener";
    link.title = "فتح الصورة الأصلية بالحجم الكامل";
    const img = frameImage(frame);
    img.addEventListener("error", () => link.replaceWith(unavailable()), { once: true });
    link.append(img);
    figure.append(link);
  } else {
    const placeholder = unavailable();
    placeholder.title = frame.issue ?? "";
    figure.append(placeholder);
  }
  const caption = element("figcaption");
  const notes = [];
  if (frame.status === "decoded") notes.push(`${frame.width} × ${frame.height}`);
  if (owner?.replaceRoles.includes(frame.role)) notes.push("استبدال");
  if (owner?.cardRole === frame.role) notes.push("صورة البطاقة");
  caption.append(element("strong", `${roleLabels[frame.role]} · ${frame.role}`), isolated(notes.join(" · ")));
  figure.append(caption);
  return figure;
}

function startPreview(frames) {
  const sequence = [...frames.keys(), ...frames.slice(1, -1).map((_, index) => index + 1).reverse()];
  const images = frames.map(frameImage);
  $("preview-stage").replaceChildren(...images);
  let position = 0;
  images[0].classList.add("visible");
  $("preview-dialog").showModal();
  previewTimer = setInterval(() => {
    images[sequence[position]].classList.remove("visible");
    position = (position + 1) % sequence.length;
    images[sequence[position]].classList.add("visible");
  }, 1100);
}

function photoForm(record) {
  const saved = state.owner.media[record.id];
  const form = element("form");
  const fields = element("fieldset", null, "photo-form");
  fields.append(element("legend", "قرار صور المالك"));
  fields.append(element("p", saved ? photoLabels[saved.status] : "بلا قرار صور محفوظ.", "muted"));
  const controls = element("div", null, "photo-controls");
  const statusLabel = element("label", "حالة الصور");
  const status = element("select");
  status.required = true;
  const frames = record.frames;
  const decoded = frames.filter((frame) => frame.status === "decoded");
  status.append(option("", "اختر حالة"));
  for (const [key, label] of Object.entries(photoLabels)) {
    if (key === "accepted" && (!frames.length || decoded.length !== frames.length)) continue;
    if (key === "static" && !decoded.length) continue;
    status.append(option(key, label));
  }
  status.value = saved?.status ?? "";
  statusLabel.append(status);
  controls.append(statusLabel);
  const cardLabel = element("label", "صورة البطاقة");
  const card = element("select");
  cardLabel.append(card);
  controls.append(cardLabel);
  fields.append(controls);
  const replacements = element("div", null, "roles");
  const checks = frames.map((frame) => {
    const label = element("label");
    const input = element("input");
    input.type = "checkbox";
    input.value = frame.role;
    input.checked = saved?.replaceRoles.includes(frame.role) ?? false;
    label.append(input, isolated(`${roleLabels[frame.role]} · ${frame.role}`));
    replacements.append(label);
    return input;
  });
  if (checks.length) fields.append(element("p", "الإطارات التي تحتاج استبدالًا", "muted"), replacements);
  if (record.parentSource) fields.append(element("p", "يمكن تسجيل الحاجة إلى صور أو مراجعة إضافية هنا. اعتماد الإطارات المشتركة يتم في صفحة الأصل.", "muted"));
  function availableCards(preferred) {
    const replacing = new Set(checks.filter((check) => check.checked).map((check) => check.value));
    card.replaceChildren(option("", "الاختيار تلقائي"));
    card.disabled = !["accepted", "static"].includes(status.value);
    if (!card.disabled) {
      card.append(...decoded.filter((frame) => !replacing.has(frame.role))
        .map((frame) => option(frame.role, `${roleLabels[frame.role]} · ${frame.role}`)));
    }
    card.value = [...card.options].some((entry) => entry.value === preferred) ? preferred : "";
    for (const check of checks) check.disabled = status.value === "accepted";
  }
  availableCards(saved?.cardRole);
  status.addEventListener("change", () => {
    if (status.value === "accepted") for (const check of checks) check.checked = false;
    availableCards(card.value);
  });
  for (const check of checks) check.addEventListener("change", () => availableCards(card.value));
  const row = element("div", null, "row-actions");
  const submit = element("button", "حفظ قرار الصور", "primary-button");
  submit.type = "submit";
  submit.dataset.saveControl = "";
  submit.disabled = state.saving;
  row.append(submit);
  fields.append(row);
  form.append(fields);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const value = {
      status: status.value,
      replaceRoles: checks.filter((check) => check.checked).map((check) => check.value),
      cardRole: card.value || null,
    };
    if (value.status === "replace" && frames.length && !value.replaceRoles.length) {
      showStatus("حدد إطارًا واحدًا على الأقل للاستبدال.", true);
      return;
    }
    if (value.status === "static" && decoded.every((frame) => value.replaceRoles.includes(frame.role))) {
      showStatus("يجب إبقاء إطار صالح واحد على الأقل للعرض الثابت.", true);
      return;
    }
    save("media", record, value);
  });
  return form;
}

function mediaSection(record) {
  const section = element("section", null, "detail-section");
  const parent = record.parentSource;
  const { frames, media } = parent ?? record;
  const owner = parent ? null : state.owner.media[record.id];
  const playable = frames.filter((frame) => frame.status === "decoded");
  const heading = sectionHeading(parent ? "صور التمرين الأصلي للمقارنة" : "الصور الأصلية",
    parent ? "هذا السجل لا يملك صورًا مخصصة." : "اضغط على أي صورة لفتح الملف الأصلي بالحجم الكامل.");
  if (playable.length > 1) heading.append(button("معاينة الانتقال", () => startPreview(playable)));
  section.append(heading);
  if (!playable.length) section.append(element("p", "لا توجد صورة صالحة للعرض.", "empty-state"));
  if (frames.length) {
    const grid = element("div", null, "frame-grid");
    grid.append(...frames.map((frame) => renderFrame(frame, owner)));
    section.append(grid);
  }
  const notes = element("div", null, "media-notes");
  const badges = element("div", null, "badges");
  badges.append(badge(mediaLabels[media.status]), badge(animationLabels[media.animation], "outline"));
  notes.append(badges);
  if (parent) {
    notes.append(element("p", record.proposal.inheritedMediaMismatch
      ? "صور الأصل تختلف عن هذه النسخة حسب المعاينة السابقة."
      : record.proposal.action === "merge" && !record.source.difference
        ? "الترشيح يعتبر الاسم مرادفًا، وصور الأصل تخص التعريف الذي سيُستخدم عند الدمج."
        : "مطابقة صور الأصل لهذه النسخة تحتاج تحققًا."));
  }
  if (media.previous.note) notes.append(isolated(media.previous.note));
  else if (playable.length) notes.append(element("p", "تم التحقق من قابلية قراءة الملفات. التقييم البصري الأولي معلق."));
  if (media.previous.replaceRoles?.length) {
    notes.append(element("p", `إطارات اقترحت المراجعة الأولية استبدالها · ${media.previous.replaceRoles.join("، ")}`));
  }
  section.append(notes, photoForm(record));
  return section;
}

function formatList(values, labels = {}) {
  return values?.length ? values.map((key) => labels[key] ?? key).join("، ") : "غير محدد";
}

function detailMetadata(record) {
  const { proposal, source, parentSource } = record;
  const section = element("section", null, "detail-section");
  section.append(sectionHeading(parentSource ? "التصنيف وعلاقة النسخة بالأصل" : "تفاصيل التصنيف"));
  const rows = [
    ["العضلات الرئيسية المقترحة", formatList(proposal.primaryMuscles, muscleLabels)],
    ["العضلات الرئيسية في المصدر", formatList(source.muscles?.primary)],
    ["العضلات المساعدة في المصدر", formatList(source.muscles?.secondary)],
    ["المعدات المقترحة", equipmentLabels[proposal.equipment] ?? "غير محدد"],
    ["المعدات في المصدر", source.equipmentLabel
      ? [source.equipmentLabel, ...(source.equipment ?? []), source.machineType].filter(Boolean).join(" · ")
      : source.equipment?.length === 0 ? "وزن الجسم" : formatList(source.equipment)],
    ["نوع التتبع المقترح", trackingLabels[proposal.trackingType] ?? "غير محدد"],
  ];
  if (source.muscles?.alsoTargets?.length) rows.push(["عضلات إضافية في المصدر", formatList(source.muscles.alsoTargets)]);
  if (source.view) rows.push(["زاوية التصوير", source.view]);
  if (record.aliases.length) rows.push(["أسماء البحث والمرادفات", formatList(record.aliases)]);
  if (parentSource) {
    rows.push(["نوع السجل الإضافي", actionLabels[proposal.action]],
      ["معدات التمرين الأصلي", parentSource.equipmentLabel || (parentSource.equipment.length ? formatList(parentSource.equipment) : "وزن الجسم")],
      ["عضلات التمرين الأصلي في المصدر", formatList(parentSource.muscles.primary)]);
  }
  const list = element("dl", null, "metadata");
  for (const [label, value] of rows) {
    const row = element("div");
    const term = element("dd");
    term.append(isolated(value));
    row.append(element("dt", label), term);
    list.append(row);
  }
  section.append(list);
  const notes = [
    source.difference,
    proposal.note,
    proposal.equipmentNeedsDecision && "تصنيف المعدات يحتاج قرارًا.",
    proposal.specialistReview && "الحركة أو إعدادها يحتاج مراجعة متخصصة.",
    proposal.secondPrimaryProposal &&
      `عضلة رئيسية ثانية مقترحة · ${muscleLabels[proposal.secondPrimaryProposal.muscle]}. ${proposal.secondPrimaryProposal.reason}`,
  ].filter(Boolean);
  if (notes.length) {
    const box = element("ul", null, "notes");
    for (const note of notes) {
      const item = element("li");
      item.append(isolated(note));
      box.append(item);
    }
    section.append(box);
  }
  if (parentSource || record.related.length) {
    const links = element("div", null, "related");
    if (parentSource) links.append(button(`الأصل · ${parentSource.name}`, () => openRelated(parentSource.id)));
    for (const related of record.related) {
      const entry = state.byId.get(related.id);
      if (entry) links.append(button(`${related.kind === "variant" ? "نسخة" : "مقارنة"} · ${entry.name}`, () => openRelated(entry.id)));
    }
    section.append(links);
  }
  return section;
}

function renderDetail() {
  if ($("preview-dialog").open) $("preview-dialog").close();
  const index = state.visible.findIndex((record) => record.id === state.selected);
  $("previous").disabled = index < 1;
  $("next").disabled = index < 0 || index >= state.visible.length - 1;
  $("position").textContent = index < 0 ? "بلا نتائج" : `${number.format(index + 1)} من ${number.format(state.visible.length)}`;
  const record = state.visible[index];
  $("detail").replaceChildren(...(record ? [detailHeader(record), mediaSection(record), detailMetadata(record)] :
    [element("p", "غيّر البحث أو الفلاتر لعرض تمرين.", "empty-state")]));
}

async function load() {
  $("load-error").hidden = true;
  $("workspace").setAttribute("aria-busy", "true");
  try {
    const data = await request("/api/catalog");
    const order = new Map(GROUPS.map(([key], index) => [key, index]));
    state.records = data.records.sort((a, b) =>
      order.get(a.proposal.decision) - order.get(b.proposal.decision) || a.name.localeCompare(b.name, "en"));
    state.byId = new Map(state.records.map((record) => [record.id, record]));
    for (const record of state.records) {
      record.search = searchText([
        record.name, record.id, record.proposal.appId, record.proposal.proposedSplitId, ...record.aliases,
        record.parentSource?.name, record.parentSource?.id,
      ].filter(Boolean).join(" "));
    }
    state.owner = data.owner;
    setupFilters(data);
    summarize();
    $("review-grid").hidden = false;
    refresh({ preferred: fromHash(), updateHash: !$("workspace").hidden });
  } catch {
    $("library-summary").textContent = "تحقق من تشغيل أداة المراجعة المحلية.";
    $("load-error").hidden = false;
  } finally {
    $("workspace").setAttribute("aria-busy", "false");
  }
}

$("search").addEventListener("input", () => refresh());
for (const filter of filters.slice(1)) $(filter).addEventListener("change", () => refresh());
$("clear-filters").addEventListener("click", () => {
  clearFilters();
  refresh();
});
$("previous").addEventListener("click", () => step(-1));
$("next").addEventListener("click", () => step(1));
$("reload").addEventListener("click", load);
$("stop-preview").addEventListener("click", () => $("preview-dialog").close());
$("preview-dialog").addEventListener("close", () => {
  clearInterval(previewTimer);
  $("preview-stage").replaceChildren();
});
window.addEventListener("hashchange", () => {
  const key = fromHash();
  if (key) openRelated(key);
});
window.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey || event.repeat ||
      event.target.matches("input, select, textarea, [contenteditable]") || $("preview-dialog").open) return;
  if (event.key.toLowerCase() === "j") step(1);
  if (event.key.toLowerCase() === "k") step(-1);
});

load();
