"use strict";

const AUDIT_TABS = [
  ["merge", "التكرارات شبه المؤكدة"],
  ["compare", "مجموعات المقارنة"],
  ["media", "مشكلات الصور"],
  ["metadata", "الأسماء والتصنيفات"],
  ["clear", "اجتازت التدقيق الأولي"],
  ["cardio", "الكارديو وعقد التتبع"],
];
const auditActions = {
  merge: "دمج مقترح", keep_separate: "إبقاء مستقل", rename: "تعديل الاسم", needs_more_review: "تحتاج مراجعة إضافية",
};
const auditStatus = {
  audit_clear: "اجتاز التدقيق الأولي", needs_more_review: "تحتاج مراجعة", unreviewed: "أُضيف بعد المعاينة",
  pending_cardio_contract: "بانتظار عقد الكارديو", followup_only: "للمقارنة فقط",
};
const auditPhotos = {
  separate_image: "صورة مستقلة", replace_image: "استبدال صورة", needs_more_review: "مراجعة إضافية", no_action: "لا تعديل",
};
const proposalOptions = [
  ["approve", "اعتماد المقترح"], ["reject", "رفض المقترح"], ["needs_more_review", "مراجعة إضافية"],
];
const activityLabels = { strength: "Strength", cardio: "Cardio", other: "نشاط خارج تصنيف القوة والكارديو حاليًا" };
const auditUI = { data: null, tab: "merge", selected: null, visible: [], loading: false, saving: false };

function openAuditTab(enabled) {
  $("final-workspace").hidden = true;
  $("open-final").setAttribute("aria-pressed", "false");
  document.body.dataset.view = enabled ? "identity" : "legacy";
  $("workspace").hidden = enabled;
  $("identity-workspace").hidden = !enabled;
  $("open-catalog").setAttribute("aria-pressed", !enabled);
  $("open-identity").setAttribute("aria-pressed", enabled);
}

function sourceRecord(key) {
  return state.byId.get(key);
}

function auditMessage(text, error = false) {
  $("identity-feedback").textContent = text;
  $("identity-feedback").classList.toggle("error", error);
}

async function loadAudit() {
  if (auditUI.loading || auditUI.saving) return;
  auditUI.loading = true;
  $("identity-workspace").setAttribute("aria-busy", "true");
  $("identity-warning").hidden = true;
  $("identity-summary").textContent = "جارٍ قراءة نتائج التدقيق…";
  try {
    const [data] = await Promise.all([request("/api/identity"), state.byId.size ? null : load()]);
    if (!state.byId.size) throw new Error("catalog unavailable");
    auditUI.data = data;
    $("identity-layout").hidden = !data.audit;
    if (!data.audit) {
      $("identity-summary").textContent = "أنشئ التقرير بالأمر python3 -B tools/identity.py ثم حدّث النتائج.";
      return;
    }
    const { summary } = data.audit;
    const totalGroups = Object.values(summary.groupCounts).reduce((sum, count) => sum + count, 0);
    $("identity-summary").textContent = `${summary.screened} تمت معاينتها من ${summary.approved} معتمدة · ${totalGroups} مجموعة · ${summary.comparedFrames} إطارًا فُحص تقنيًا · ${summary.frameMatchCounts.near} إشارة تشابه بصري`;
    if (data.stale) {
      $("identity-warning").textContent = "تغيّرت قرارات الجولة الأولى. أعد توليد تدقيق الهوية قبل حفظ قرار جديد.";
      $("identity-warning").hidden = false;
    }
    auditMessage("");
    renderAudit();
  } catch {
    $("identity-summary").textContent = "تعذّر تحميل تدقيق الهوية. تحقق من تشغيل الأداة وصلاحية التقرير.";
    $("identity-layout").hidden = true;
  } finally {
    auditUI.loading = false;
    $("identity-workspace").setAttribute("aria-busy", "false");
  }
}

function auditItems(tab) {
  const { groups, records, cardio } = auditUI.data.audit;
  if (tab === "merge" || tab === "compare") {
    const order = { needs_more_review: 0, rename: 1, keep_separate: 2 };
    return Object.values(groups).filter((group) => (group.recommendation === "merge") === (tab === "merge"))
      .sort((a, b) => (order[a.recommendation] ?? 0) - (order[b.recommendation] ?? 0))
      .map((group) => ({ key: group.id, section: "groups", title: group.title, keys: group.members,
        subtitle: auditActions[group.recommendation] }));
  }
  if (tab === "cardio") {
    return Object.entries(cardio)
      .sort(([, a], [, b]) => (a.status === "followup_only") - (b.status === "followup_only"))
      .map(([key, row]) => ({
        key, section: records[key] ? "records" : "cardio", title: sourceRecord(key)?.name ?? key, keys: [key],
        subtitle: row.scopeConflict && row.status === "followup_only" ? "استبعاد قديم يحتاج متابعة" : auditStatus[row.status],
      }));
  }
  return Object.values(records).filter((row) => {
    if (tab === "media") return row.issues.media;
    if (tab === "metadata") return row.issues.name || row.issues.classification || row.issues.scope;
    return row.status === "audit_clear";
  }).map((row) => ({
    key: row.id, section: "records", title: sourceRecord(row.id)?.name ?? row.id,
    keys: [row.id], subtitle: auditStatus[row.status],
  }));
}

function auditSearch(item, query) {
  const values = [item.title, item.key];
  for (const key of item.keys) {
    const record = sourceRecord(key);
    if (record) values.push(record.name, key, record.proposal.appId, record.proposal.proposedSplitId, ...record.aliases);
  }
  const haystack = searchText(values.filter(Boolean).join(" "));
  return query.every((word) => haystack.includes(word));
}

function chooseAudit(tab, key = null) {
  auditUI.tab = tab;
  auditUI.selected = key;
  $("identity-search").value = "";
  auditMessage("");
  renderAudit();
}

function renderAudit() {
  if (!auditUI.data?.audit) return;
  $("identity-filters").replaceChildren(...AUDIT_TABS.map(([key, label]) => {
    const control = button(null, () => chooseAudit(key), "group");
    control.append(element("span", label), element("span", number.format(auditItems(key).length), "group-count"));
    control.setAttribute("aria-pressed", key === auditUI.tab);
    return control;
  }));
  const query = searchText($("identity-search").value).split(" ").filter(Boolean);
  auditUI.visible = auditItems(auditUI.tab).filter((item) => auditSearch(item, query));
  auditUI.selected = auditUI.visible.find((item) => item.key === auditUI.selected)?.key ?? auditUI.visible[0]?.key;
  $("identity-count").textContent = `${number.format(auditUI.visible.length)} نتيجة`;
  const queue = $("identity-results");
  queue.replaceChildren(...auditUI.visible.map((item) => {
    const row = button(null, () => selectAudit(item.key), "queue-item");
    const label = element("span", null, "queue-name");
    label.append(isolated(item.title), element("small", item.subtitle));
    row.append(label);
    if (auditUI.data.review[item.section]?.[item.key]) row.append(badge("قرار محفوظ", "outline"));
    row.dataset.auditKey = item.key;
    row.setAttribute("aria-current", item.key === auditUI.selected);
    return row;
  }));
  renderAuditDetail();
}

function selectAudit(key) {
  auditUI.selected = key;
  auditMessage("");
  for (const row of $("identity-results").children) row.setAttribute("aria-current", row.dataset.auditKey === key);
  renderAuditDetail();
}

function auditStep(direction) {
  const index = auditUI.visible.findIndex((item) => item.key === auditUI.selected);
  const target = auditUI.visible[index + direction];
  if (target) {
    selectAudit(target.key);
    const queue = $("identity-results");
    const row = queue.querySelector('[aria-current="true"]');
    if (row) {
      const current = row.getBoundingClientRect();
      const container = queue.getBoundingClientRect();
      if (current.top < container.top) queue.scrollTop += current.top - container.top;
      if (current.bottom > container.bottom) queue.scrollTop += current.bottom - container.bottom;
    }
  }
}

function formatProposal(proposal) {
  return [
    proposal.primaryMuscles && formatList(proposal.primaryMuscles, muscleLabels),
    proposal.equipment && equipmentLabels[proposal.equipment],
  ].filter(Boolean).join(" · ");
}

function recordIssues(issues) {
  const list = element("ul", null, "notes audit-issues");
  if (issues.name) list.append(element("li", `الاسم المقترح · ${issues.name.proposed}. ${issues.name.reason}`));
  if (issues.classification) {
    const correction = formatProposal(issues.classification);
    list.append(element("li", `التصنيف · ${issues.classification.reason}${correction ? ` المقترح: ${correction}` : ""}`));
  }
  if (issues.media) {
    const roles = formatList(issues.media.roles, roleLabels);
    list.append(element("li", `الصور · ${auditPhotos[issues.media.action]}. ${issues.media.reason}${issues.media.roles.length ? ` (${roles})` : ""}`));
  }
  if (issues.scope) list.append(element("li", issues.scope));
  return list;
}

function memberCard(key, canonical) {
  const record = sourceRecord(key);
  const { audit, ownerDecisions } = auditUI.data;
  const identity = audit.records[key];
  const cardio = audit.cardio[key];
  const decision = ownerDecisions[key];
  const member = element("section", null, "audit-member");
  const title = element("h3");
  title.append(isolated(record.name));
  const titleRow = element("header", null, "audit-member-header");
  titleRow.append(title);
  if (canonical === key) titleRow.append(badge("الأصل المقترح", "include"));
  member.append(titleRow);
  const tags = element("div", null, "badges");
  const sourceActivity = cardio ? "cardio" : ["stretch", "mobility"].includes(record.source.category) ? "other" : "strength";
  tags.append(badge(decision ? `الجولة الأولى · ${decisionLabels[decision]}` : "الجولة الأولى · بلا قرار", decision),
    badge(activityLabels[identity?.activity ?? sourceActivity], "outline"));
  member.append(tags);
  const appId = record.proposal.appId ?? record.proposal.proposedSplitId;
  const ids = element("p", null, "audit-identifiers");
  ids.append(isolated(key), isolated(appId ?? "معرّف التطبيق غير محدد"));
  member.append(ids);
  const frames = record.parentSource?.frames ?? record.frames;
  member.append(element("p", record.parentSource
    ? `صور الأصل للمقارنة · ${record.parentSource.name}`
    : "إطارات هذا التعريف", "audit-caption"));
  if (frames.length) {
    const grid = element("div", null, "frame-grid audit-frames");
    grid.append(...frames.map((frame) => renderFrame(frame, null)));
    member.append(grid);
  } else {
    member.append(element("p", "لا توجد إطارات أصلية.", "empty-state"));
  }
  const summary = element("dl", null, "audit-member-data");
  for (const [label, value] of [
    ["العضلة الرئيسية المقترحة", formatList(record.proposal.primaryMuscles, muscleLabels)],
    ["تصنيف المعدة الحالي", equipmentLabels[record.proposal.equipment] ?? "غير محدد"],
    ["المعدة المصوّرة في المصدر", record.source.equipmentLabel ?? formatList(record.source.equipment)],
    ["الأسماء البديلة", formatList(record.aliases)],
  ]) {
    const detail = element("dd");
    detail.append(isolated(value));
    summary.append(element("dt", label), detail);
  }
  member.append(summary);
  if (record.source.difference) member.append(isolated(record.source.difference));
  if (identity && Object.keys(identity.issues).length) member.append(recordIssues(identity.issues));
  member.append(button("فتح في مراجعة المكتبة", () => {
    openAuditTab(false);
    openRelated(key);
  }, "text-button"));
  return member;
}

function renderMappings(box, group, canonical) {
  box.replaceChildren();
  if (!canonical) return;
  const destination = sourceRecord(canonical);
  const canonicalAppId = destination.proposal.appId ?? destination.proposal.proposedSplitId;
  box.append(element("h3", "خريطة ربط مقترحة"));
  const list = element("ul", null, "audit-mappings");
  for (const key of group.members) {
    if (key === canonical) continue;
    const record = sourceRecord(key);
    const planned = group.mappings.find((mapping) => mapping.oldSourceId === key);
    const oldAppId = planned?.oldAppId ?? record.proposal.appId ?? record.proposal.proposedSplitId;
    const item = element("li");
    const aliases = [...new Set(planned?.aliases ?? [record.name, ...record.aliases])];
    item.append(isolated(`${key} → ${canonical}`), element("span", `الأسماء المقترحة · ${formatList(aliases)}`));
    if (oldAppId || canonicalAppId) {
      item.append(isolated(`${oldAppId ?? "لا معرّف تطبيق"} → ${canonicalAppId ?? "معرّف التطبيق معلّق"}`));
    }
    list.append(item);
  }
  box.append(list);
}

function identityEvidence(target) {
  const box = element("div", null, "audit-reason");
  if (target.reason) box.append(element("p", target.reason));
  if (target.nextStep) box.append(element("p", target.nextStep, "muted"));
  const technical = target.imageEvidence ?? [];
  if (technical.length) {
    const lines = element("ul");
    for (const item of technical) {
      const labels = item.frames.map((frame) => `${frame.id}/${frame.role}`).join(" · ");
      const evidence = item.kind === "exact" ? "متطابقة بالبايت" : `تشابه بصري · فرق البصمة ${item.hashDistance}`;
      lines.append(element("li", `${evidence} · ${labels}`));
    }
    box.append(lines);
  }
  if (target.nameEvidence?.length) {
    const lines = element("ul");
    for (const item of target.nameEvidence) {
      const line = element("li");
      line.append(isolated(item.members.join(" · ")), element("span", ` · ${item.notes.join("، ")}`));
      lines.append(line);
    }
    box.append(lines);
  }
  for (const [index, reference] of (target.references ?? []).entries()) {
    const link = element("a", `مرجع المقارنة ${index + 1}`);
    link.href = reference;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    box.append(link);
  }
  return box;
}

function auditSelect(label, options, current) {
  const row = element("label", label);
  const control = element("select");
  control.append(option("", "اختر قرارًا"), ...options.map(([key, text]) => option(key, text)));
  control.value = current ?? "";
  row.append(control);
  return { row, control };
}

function decisionForm(section, target, mapping) {
  const saved = auditUI.data.review[section]?.[target.id];
  const current = saved?.decision;
  const fieldset = element("fieldset", null, "photo-form audit-decision");
  fieldset.disabled = auditUI.data.stale || auditUI.saving;
  fieldset.append(element("legend", "قرار الجولة الثانية"));
  if (saved && saved.fingerprint !== target.fingerprint) {
    fieldset.append(element("p", "تغيّرت أدلة هذا السجل. راجع القرار السابق قبل إعادة اعتماده.", "alert"));
  }
  const form = element("form");
  const controls = element("div", null, "photo-controls");
  const read = {};
  if (section === "groups") {
    const canonicalChoices = target.members.filter((key) =>
      auditUI.data.ownerDecisions[key] === "include" && !sourceRecord(key).parentSource);
    const groupActions = [["keep_separate", "رفض الدمج وإبقاء التعريفات"], ["needs_more_review", "طلب مراجعة إضافية"]];
    if (canonicalChoices.length) groupActions.unshift(["merge", "اعتماد الدمج"]);
    const action = auditSelect("حسم المجموعة", groupActions, current?.action);
    action.control.required = true;
    const canonical = auditSelect("التعريف الذي سيبقى", canonicalChoices.map((key) => [key, sourceRecord(key).name]),
      current?.canonicalId ?? target.canonical);
    const update = () => {
      const merge = action.control.value === "merge";
      canonical.control.required = merge;
      canonical.row.hidden = !merge;
      renderMappings(mapping, target, merge ? canonical.control.value : target.canonical);
    };
    action.control.addEventListener("change", update);
    canonical.control.addEventListener("change", update);
    update();
    controls.append(action.row, canonical.row);
    read.action = () => action.control.value;
    read.canonicalId = () => action.control.value === "merge" ? canonical.control.value : null;
    if (!canonicalChoices.length) {
      fieldset.append(element("p", "لحسم الدمج يلزم وجود تعريف أصلي اعتمدته في الجولة الأولى.", "muted"));
    }
  } else {
    const { issues } = target;
    for (const [key, label, choices] of [
      ["name", "الاسم", issues.name ? proposalOptions : []],
      ["classification", "العضلة والمعدات", issues.classification
        ? proposalOptions.filter(([value]) => value !== "approve" || formatProposal(issues.classification)) : []],
      ["media", "الإجراء المطلوب للصور", Object.entries(auditPhotos)],
    ]) {
      if (!choices.length) {
        read[key] = () => null;
        continue;
      }
      const field = auditSelect(label, choices, current?.[key]);
      controls.append(field.row);
      read[key] = () => field.control.value || null;
    }
  }
  const noteLabel = element("label", "ملاحظة");
  const note = element("textarea");
  note.rows = 3;
  note.maxLength = 1500;
  note.value = current?.note ?? "";
  noteLabel.append(note);
  read.note = () => note.value.trim();
  const submit = element("button", "حفظ قرار التدقيق", "primary-button");
  submit.type = "submit";
  fieldset.append(controls, noteLabel, submit);
  form.append(fieldset);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (auditUI.saving || auditUI.data.stale) return;
    const decision = Object.fromEntries(Object.entries(read).map(([key, value]) => [key, value()]));
    if (!Object.values(decision).some(Boolean)) {
      auditMessage("اختر قرارًا أو أضف ملاحظة.", true);
      return;
    }
    auditUI.saving = true;
    fieldset.disabled = true;
    auditMessage("جارٍ حفظ القرار…");
    try {
      const data = await request("/api/identity", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ section, id: target.id, fingerprint: target.fingerprint, previous: saved ?? null, decision }),
      });
      auditUI.data.review = data.review;
      auditMessage("حُفظ قرار التدقيق على القرص.");
      auditUI.saving = false;
      renderAudit();
    } catch (error) {
      auditMessage(error.status === 409
        ? "تغيّر التقرير أو القرار منذ فتحه. حدّث النتائج ثم راجع قرارك." : "تعذّر الحفظ. راجع الحقول أو جرّب مرة أخرى.", true);
      auditUI.saving = false;
      fieldset.disabled = false;
    }
  });
  return form;
}

function renderAuditDetail() {
  const { audit } = auditUI.data;
  const index = auditUI.visible.findIndex((item) => item.key === auditUI.selected);
  const item = auditUI.visible[index];
  $("identity-previous").disabled = index <= 0;
  $("identity-next").disabled = index < 0 || index >= auditUI.visible.length - 1;
  $("identity-position").textContent = item ? `${number.format(index + 1)} من ${number.format(auditUI.visible.length)}` : "بلا نتائج";
  const detail = $("identity-detail");
  if (!item) {
    detail.replaceChildren(element("p", "لا توجد سجلات تطابق البحث.", "empty-state"));
    return;
  }
  const target = audit[item.section][item.key];
  const header = element("header", null, "detail-header");
  const heading = element("h2");
  heading.append(isolated(item.title));
  header.append(heading, badge(item.subtitle, "outline"));
  if (item.section === "groups") header.append(identityEvidence(target));
  const cardio = audit.cardio[item.key];
  if (cardio) {
    header.append(element("p", cardio.reason, "audit-reason"));
    if (cardio.scopeConflict) {
      header.append(element("p", `تعارض النطاق · ترشيح الاستبعاد السابق افترض أن الكارديو خارج المكتبة. ${sourceRecord(item.key).reasonAr}.`, "notes"));
    }
  }
  const cards = element("div", null, "audit-members");
  cards.append(...item.keys.map((key) => memberCard(key, target.canonical)));
  const footer = element("div", null, "detail-section audit-footer");
  const mapping = element("div", null, "audit-mapping-box");
  if (item.section === "groups") {
    footer.append(mapping, decisionForm("groups", target, mapping));
  } else if (item.section === "records") {
    if (target.imageEvidence.length) footer.append(identityEvidence(target));
    for (const key of target.groups) {
      const group = audit.groups[key];
      footer.append(button(group.title, () => chooseAudit(group.recommendation === "merge" ? "merge" : "compare", key), "text-button"));
    }
    footer.append(decisionForm("records", target));
  }
  detail.replaceChildren(header, cards, footer);
}

$("open-catalog").addEventListener("click", () => openAuditTab(false));
$("open-identity").addEventListener("click", () => {
  openAuditTab(true);
  loadAudit();
});
$("reload-identity").addEventListener("click", loadAudit);
$("identity-search").addEventListener("input", renderAudit);
$("identity-previous").addEventListener("click", () => auditStep(-1));
$("identity-next").addEventListener("click", () => auditStep(1));
