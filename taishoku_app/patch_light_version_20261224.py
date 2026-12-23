#!/usr/bin/env python3
"""Light (diagnosis) version, 2026-12-24.

Adds a second, shorter Tally form flow on top of the existing pipeline
without changing the full version's behaviour:

1) normalize_tally_submission.mjs accepts an optional field-map override,
   so the light form can use tally_field_map.light.json (same internal
   keys and question wording as the full form, fewer questions).
2) process_tally_submission.mjs detects the light form (payload formId
   matching TALLY_LIGHT_FORM_ID or the light map's form_id), normalizes
   with the light map, renders with render_light_report.py (one screen,
   five points, "what goes wrong if you get it wrong" always has its own
   heading), and records form_kind in the answer and the manifest.

When no light map file exists, or the formId does not match, every path
falls back to the original full-version behaviour.
"""
import sys
from pathlib import Path

root = Path(sys.argv[1])
changed = []


def patch(rel, old, new, count=1):
    p = root / rel
    text = p.read_text(encoding='utf-8')
    if old not in text:
        raise SystemExit(f'anchor not found in {rel}: {old[:90]!r}')
    p.write_text(text.replace(old, new, count), encoding='utf-8')
    changed.append(rel)


norm = 'workflow_rule_package_v0.1/normalize_tally_submission.mjs'

patch(
    norm,
    "export function normalizeTallySubmission(payload) {\n  const raw = makeRawIndex(payload);\n  const normalized = { form_id: map.form_id, field_map_version: map.map_version };",
    "export function normalizeTallySubmission(payload, mapOverride) {\n  const activeMap = mapOverride ?? map;\n  const raw = makeRawIndex(payload);\n  const normalized = { form_id: activeMap.form_id, field_map_version: activeMap.map_version };",
)
patch(
    norm,
    "  for (const field of map.fields) {",
    "  for (const field of activeMap.fields) {",
)

proc = 'workflow_pipeline_v0.1/process_tally_submission.mjs'

patch(
    proc,
    "const renderer = path.join(projectRoot, 'report_template_v0.1', 'render_report.py');",
    "const renderer = path.join(projectRoot, 'report_template_v0.1', 'render_report.py');\n"
    "const lightRenderer = path.join(projectRoot, 'report_template_v0.1', 'render_light_report.py');\n"
    "const lightMapPath = path.join(projectRoot, 'workflow_rule_package_v0.1', 'tally_field_map.light.json');\n"
    "const lightMap = fs.existsSync(lightMapPath) ? JSON.parse(fs.readFileSync(lightMapPath, 'utf8')) : null;\n"
    "\n"
    "function isLightPayload(payload) {\n"
    "  if (!lightMap) return false;\n"
    "  const formId = payloadRoot(payload)?.formId ?? payloadRoot(payload)?.form_id;\n"
    "  if (!formId) return false;\n"
    "  return formId === (process.env.TALLY_LIGHT_FORM_ID || '') || formId === lightMap.form_id;\n"
    "}",
)
patch(
    proc,
    "function runRenderer(answerPath, htmlPath, snapshotPath) {\n  const python = process.env.WORKFLOW_PYTHON || 'python3';\n  const args = [renderer, answerPath, '--html', htmlPath, '--snapshot', snapshotPath];",
    "function runRenderer(answerPath, htmlPath, snapshotPath, rendererFile = renderer) {\n  const python = process.env.WORKFLOW_PYTHON || 'python3';\n  const args = [rendererFile, answerPath, '--html', htmlPath, '--snapshot', snapshotPath];",
)
patch(
    proc,
    "  writeJson(sourcePath, payload);\n  const answer = normalizeTallySubmission(payload);\n  answer.reference_id = id;",
    "  writeJson(sourcePath, payload);\n  const light = isLightPayload(payload);\n  const answer = normalizeTallySubmission(payload, light ? lightMap : undefined);\n  answer.form_kind = light ? 'light' : 'full';\n  answer.reference_id = id;",
)
patch(
    proc,
    "  const evaluation = evaluate(answer);\n  writeJson(evaluationPath, evaluation);\n  runRenderer(answerPath, htmlPath, evaluationPath);",
    "  const evaluation = evaluate(answer);\n  writeJson(evaluationPath, evaluation);\n  runRenderer(answerPath, htmlPath, evaluationPath, light ? lightRenderer : renderer);",
)
patch(
    proc,
    "  const manifest = {\n    pipeline_version: '0.2.0',\n    reference_id: id,\n    status: reviewRequired ? 'review_required' : 'ready_for_manual_delivery',",
    "  const manifest = {\n    pipeline_version: '0.2.0',\n    reference_id: id,\n    form_kind: light ? 'light' : 'full',\n    status: reviewRequired ? 'review_required' : 'ready_for_manual_delivery',",
)

print('light version patch applied:', ', '.join(changed))
