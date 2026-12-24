#!/usr/bin/env python3
"""Partial diagnosis patch (2026-12-24).

Routes synthetic PARTIAL_FORM payloads (built by the webhook from the
self-hosted partial form) through the light field map and a topic-filtered
renderer. Full and light flows are untouched.

Changes to workflow_pipeline_v0.1/process_tally_submission.mjs:
  1. partial renderer path constant
  2. isPartialPayload() helper
  3. normalize with the light map + answer.form_kind='partial' + answer.topic
  4. core-error gate for partial payloads: display name + consent only
     (topic-required fields are validated at the webhook; anything the
     evaluation still misses becomes missing_inputs, not a hard block)
  5. renderer selection and manifest form_kind/topic
"""
import sys
from pathlib import Path

TARGET = Path(sys.argv[1]) / 'workflow_pipeline_v0.1' / 'process_tally_submission.mjs'


def replace_once(text: str, old: str, new: str) -> str:
    if old not in text:
        raise SystemExit(f'patch anchor not found: {old[:80]!r}')
    return text.replace(old, new, 1)


def main() -> None:
    text = TARGET.read_text(encoding='utf-8')

    text = replace_once(
        text,
        "const lightRenderer = path.join(projectRoot, 'report_template_v0.1', 'render_light_report.py');",
        "const lightRenderer = path.join(projectRoot, 'report_template_v0.1', 'render_light_report.py');\n"
        "const partialRenderer = path.join(projectRoot, 'report_template_v0.1', 'render_partial_report.py');",
    )

    text = replace_once(
        text,
        """function isLightPayload(payload) {""",
        """function isPartialPayload(payload) {
  const formId = payloadRoot(payload)?.formId ?? payloadRoot(payload)?.form_id;
  return formId === 'PARTIAL_FORM';
}

function isLightPayload(payload) {""",
    )

    text = replace_once(
        text,
        """function collectCoreErrors(answer) {
  const errors = [];
  const required = [""",
        """function collectCoreErrors(answer) {
  const errors = [];
  if (answer.form_kind === 'partial') {
    if (!answer.display_name) errors.push('レポート表示名がありません');
    if (!Array.isArray(answer.service_scope_consent) || !answer.service_scope_consent.includes('confirmed')) {
      errors.push('サービス範囲の同意が確認できません');
    }
    return errors;
  }
  const required = [""",
    )

    text = replace_once(
        text,
        """  writeJson(sourcePath, payload);
  const light = isLightPayload(payload);
  const answer = normalizeTallySubmission(payload, light ? lightMap : undefined);
  answer.form_kind = light ? 'light' : 'full';""",
        """  writeJson(sourcePath, payload);
  const partial = isPartialPayload(payload);
  const light = !partial && isLightPayload(payload);
  const answer = normalizeTallySubmission(payload, (light || partial) ? lightMap : undefined);
  answer.form_kind = partial ? 'partial' : (light ? 'light' : 'full');
  if (partial) answer.topic = payloadRoot(payload)?.topic ?? null;""",
    )

    text = replace_once(
        text,
        """  runRenderer(answerPath, htmlPath, evaluationPath, light ? lightRenderer : renderer);""",
        """  runRenderer(answerPath, htmlPath, evaluationPath, partial ? partialRenderer : (light ? lightRenderer : renderer));""",
    )

    text = replace_once(
        text,
        """    form_kind: light ? 'light' : 'full',
    status: reviewRequired ? 'review_required' : 'ready_for_manual_delivery',""",
        """    form_kind: partial ? 'partial' : (light ? 'light' : 'full'),
    ...(partial ? { topic: answer.topic } : {}),
    status: reviewRequired ? 'review_required' : 'ready_for_manual_delivery',""",
    )

    TARGET.write_text(text, encoding='utf-8')
    print('partial version patch applied:', TARGET)


if __name__ == '__main__':
    main()
