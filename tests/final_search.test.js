"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");

const root = join(__dirname, "..");
const context = vm.createContext({
  $: () => ({ addEventListener() {} }),
  request: () => new Promise(() => {}),
});
const script = readFileSync(join(root, "tools/review_ui/final.js"), "utf8");
vm.runInContext(script + "\nglobalThis.search = searchExercises; globalThis.equipment = equipmentOptions;", context);
function exercise(sourceId, nameAr, nameEn, ar, en, merged = []) {
  return { sourceId, nameAr, nameEn, exerciseId: `builtin:${sourceId.replaceAll("-", "_")}`, aliases: { ar, en }, merged };
}
const exercises = [
  exercise("incline-bench-press", "ضغط صدر — بار — مائل", "Chest Press — Barbell — Incline",
    ["بنش بار مائل"], ["Incline Barbell Bench Press"]),
  exercise("bench-press", "ضغط صدر — بار — مستوٍ", "Chest Press — Barbell — Flat",
    ["بنش برس بالبار", "بنش بار"], ["Flat Barbell Bench Press", "Barbell Bench Press"]),
  exercise("biceps-curl", "كيرل بايسبس — دمبل — وقوف", "Biceps Curl — Dumbbell — Standing",
    ["بايسبس دمبل"], ["Alternating Dumbbell Curl"], [{ sourceId: "alternating-dumbbell-curl", legacyId: "builtin:alternating_dumbbell_curl" }]),
  exercise("lat-pulldown", "سحب علوي — كيبل", "Lat Pulldown — Cable", ["لات بول داون"],
    ["Wide-Grip Lat Pulldown", "Cable Lat Pulldown"]),
  exercise("band-lat-pulldown", "سحب علوي — شريط مقاومة", "Lat Pulldown — Resistance Band",
    ["لات بول داون بالمطاط"], ["Band Lat Pulldown"]),
];

test("Arabic accents, alef variants and whitespace search the canonical bench press", () => {
  for (const query of ["بِنْش  بْرِس بِالبَار", "بنش بار", "ضَغط صَدر ـ بار ـ مستوٍ"]) {
    const results = Array.from(context.search(exercises, query), (row) => row.sourceId);
    assert.equal(results[0], "bench-press");
    assert.equal(results.filter((key) => key === "bench-press").length, 1);
  }
});

test("normalized English aliases and the replaced app ID return one canonical definition", () => {
  for (const query of ["  FLAT -- BARBELL BENCH PRESS ", "builtin:alternating_dumbbell_curl", "AlTeRnAtInG DumbBell CuRL"]) {
    const hit = query.toLowerCase().includes("curl") ? "biceps-curl" : "bench-press";
    assert.deepEqual(Array.from(context.search(exercises, query), (row) => row.sourceId), [hit]);
  }
});

test("matching several aliases never repeats a definition, and unrelated queries are empty", () => {
  const results = context.search(exercises, "Lat   Pulldown");
  assert.ok(results.length >= 2);
  assert.equal(new Set(results.map((row) => row.exerciseId)).size, results.length);
  assert.equal(context.search(exercises, "no such gym movement").length, 0);
});

test("equipment options use the seven shared categories in the generated catalog", () => {
  const { taxonomy } = JSON.parse(readFileSync(join(root, "curated_catalog/catalog.json"), "utf8"));
  const options = context.equipment(taxonomy);
  assert.deepEqual(Object.fromEntries(options), {
    machines: "أجهزة",
    noEquipment: "بدون أدوات",
    dumbbell: "دمبل",
    barbell: "بار",
    resistanceBand: "أشرطة مقاومة وحبال تعليق",
    kettlebell: "كيتل بيل",
    other: "أخرى",
  });
});
