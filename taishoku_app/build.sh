#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
RUNTIME="$ROOT/runtime"
rm -rf "$RUNTIME"
mkdir -p "$RUNTIME"
cat "$ROOT"/bundle/part*.txt | base64 -d > /tmp/taishoku_app.zip
unzip -q /tmp/taishoku_app.zip -d "$RUNTIME"

# Overlay only explicitly maintained migration files. The recovered application
# bundle remains the source of truth for everything else.
if [ -d "$ROOT/src" ]; then
  cp -R "$ROOT/src/." "$RUNTIME/"
fi

# Apply the already-approved legal/source update without changing calculations.
python3 "$ROOT/patch_legal_20260912.py" "$RUNTIME"

# Instant-report flow must not run the standalone persistence writer in parallel
# with approve_job persistence; serialize it to avoid Postgres deadlocks.
python3 "$ROOT/patch_instant_persistence_race.py" "$RUNTIME"

# Fail fast on review-required reports, expose a safe error page instead of an
# endless spinner, and persist failed jobs without auto-approving them.
python3 "$ROOT/patch_instant_failure_visibility.py" "$RUNTIME"

# Tell the submitter why a review is needed without publishing an unapproved report.
python3 "$ROOT/patch_review_guidance_20260918.py" "$RUNTIME"

# The instance's temporary status files disappear during deploys. Recover a
# previously saved review-required status via its exact secret token, read-only.
python3 "$ROOT/patch_durable_review_lookup_20260918.py" "$RUNTIME"

# Supply an actionable, non-decisional interim guide only for review-required
# submissions. Never relax report access, benefit rules, or approval.
python3 "$ROOT/patch_partial_guidance_20260918.py" "$RUNTIME"

# Keep the user-facing wait/review pages short and plain without changing
# calculations, approval, report access, or delivery controls.
python3 "$ROOT/patch_user_friendly_status_20260928.py" "$RUNTIME"

# Let the static GitHub Pages wait screen ask only whether the protected result
# is ready yet. It exposes no report content, benefit decision, amount or token.
python3 "$ROOT/patch_public_status_20260929.py" "$RUNTIME"

# Add a fixed caution and official confirmation destinations to each successful
# instant report before its immutable approval snapshot is stored.
python3 "$ROOT/patch_report_caution_20260929.py" "$RUNTIME"

# Speak directly to the reader instead of narrating their answers from the outside.
python3 "$ROOT/patch_direct_tone_20260929.py" "$RUNTIME"

# Make 2026 health-insurance destinations concrete: MyNa Portal qualification info,
# insurer name, qualification notice/certificate, and a fallback question for HR.
python3 "$ROOT/patch_insurance_guidance_20260930.py" "$RUNTIME"

# Make Hello Work and pension instructions concrete: destination, what to say,
# and the key documents or fallback contact.
python3 "$ROOT/patch_concrete_hw_pension_20260930.py" "$RUNTIME"


# Clarify calculation assumptions, application state, real missing fields,
# insurer identity, statutory deadlines, and optional metadata in the report.
python3 "$ROOT/patch_output_clarity_20261010.py" "$RUNTIME"

# Keep explicit false answers distinct from unanswered fields.
python3 "$ROOT/patch_false_missing_answers_20261010.py" "$RUNTIME"

# Keep the first view short; move secondary explanations behind optional details.
python3 "$ROOT/patch_report_readability_20261012.py" "$RUNTIME"

# Put relevant benefits in the right reading order, shorten the critical warning,
# and do not show voluntary-continuation work after insurance procedures are done.
python3 "$ROOT/patch_report_readability_round2_20261014.py" "$RUNTIME"

# Use the actual retirement-day attendance answer to show warnings only when needed,
# and keep benefit section numbering consistent after the reordered layout.
python3 "$ROOT/patch_report_readability_round3_20261014.py" "$RUNTIME"

# Instant web reports no longer collect a delivery email address. Remove only
# delivery_email from the core required-field list. Keep the mapping and the
# format check so historical/email-bearing submissions remain compatible.
python3 - "$RUNTIME" <<'PY'
from pathlib import Path
import sys

root = Path(sys.argv[1])
path = root / 'workflow_pipeline_v0.1' / 'process_tally_submission.mjs'
text = path.read_text(encoding='utf-8')
old = "    ['delivery_email', '納品先メールアドレス'],\n"
count = text.count(old)
if count != 1:
    raise SystemExit(f'unexpected delivery_email required-entry count: {count}')
text = text.replace(old, '', 1)
path.write_text(text, encoding='utf-8')
print('optional delivery-email patch applied')
PY

# Concrete window guidance still missing from PR #222, re-anchored (2026-12-20).
python3 "$ROOT/patch_reader_guidance_remnants_20261220.py" "$RUNTIME"

# HTML-only reports require Python standard library; no PDF dependency.
python3 "$ROOT/patch_html_only_20261005.py" "$RUNTIME"

# Guidance for benefits not covered before (coverage audit 2026-12-20).
python3 "$ROOT/patch_additional_benefits_20261220.py" "$RUNTIME"

# Remove the abolished employment allowance and add official sources (2026-12-20).
python3 "$ROOT/patch_fix_abolished_allowance_20261220.py" "$RUNTIME"

# Fixes from the two-AI full-text defect hunt (2026-12-20).
python3 "$ROOT/patch_review_fixes_20261220.py" "$RUNTIME"

# Verified cautions from the expanded multi-AI defect hunt (2026-12-20).
python3 "$ROOT/patch_deepseek_additions_20261220.py" "$RUNTIME"

# Full-test + 5-AI audit fixes: delivery gate, pre-exit deadlines, retirement reasons (2026-12-21).
python3 "$ROOT/patch_audit_fixes_20261221.py" "$RUNTIME"

# Form audit fixes: birth-date age derivation, staged absence answers,
# Kenpo rounding, wage minimum guarantee, high-age lump sum, disability
# days, pension/pregnancy/extension handling (2026-12-21).
python3 "$ROOT/patch_form_audit_20261221.py" "$RUNTIME"

# Mobile readability for the report: bigger text, clearer first steps (2026-12-21).
python3 "$ROOT/patch_report_mobile_20261221.py" "$RUNTIME"

# Readability round 2: darker secondary text (2026-12-22).
python3 "$ROOT/patch_report_contrast_20261222.py" "$RUNTIME"

# Light (diagnosis) version: second form flow, light field map and the
# one-screen light renderer. Falls back to full-version behaviour when
# the light form is not configured.
python3 "$ROOT/patch_light_version_20261224.py" "$RUNTIME"

# Partial diagnosis: synthetic PARTIAL_FORM payloads use the light map and a
# topic-filtered renderer; full and light flows are unchanged.
python3 "$ROOT/patch_partial_version_20261224.py" "$RUNTIME"
python3 "$ROOT/patch_no_stop_20261224.py" "$RUNTIME"

# Split consent (2026-12-28): the forms ask consent as two separate required
# questions. Derive per-item consent in the normalizer (from the maps'
# consent_items labels) and require both items in the pipeline gate.
python3 "$ROOT/patch_consent_split_20261228.py" "$RUNTIME"



# pg is used only when DATABASE_URL is configured. Installing it here keeps
# the current file-based flow working unchanged when persistence is disabled.
(
  cd "$RUNTIME"
  npm install --no-save --no-package-lock pg@8.13.1
)

node --check "$RUNTIME/workflow_webhook_v0.1/webhook_server.mjs"
node --check "$RUNTIME/workflow_webhook_v0.1/partial_guidance.mjs"
node --check "$RUNTIME/workflow_pipeline_v0.1/process_tally_submission.mjs"
if [ -f "$RUNTIME/workflow_pipeline_v0.1/approve_job.mjs" ]; then
  node --check "$RUNTIME/workflow_pipeline_v0.1/approve_job.mjs"
fi
if [ -f "$RUNTIME/workflow_pipeline_v0.1/instant_finalize.mjs" ]; then
  node --check "$RUNTIME/workflow_pipeline_v0.1/instant_finalize.mjs"
fi
if [ -f "$RUNTIME/workflow_persistence_v0.1/persist_job.mjs" ]; then
  node --check "$RUNTIME/workflow_persistence_v0.1/persist_job.mjs"
  node --check "$RUNTIME/workflow_persistence_v0.1/restore_job.mjs"
  node --check "$RUNTIME/workflow_persistence_v0.1/recover_jobs.mjs"
fi
if [ -f "$RUNTIME/workflow_report_access_v0.1/report_access.mjs" ]; then
  node --check "$RUNTIME/workflow_report_access_v0.1/report_access.mjs"
fi

echo "taishoku build ready"

