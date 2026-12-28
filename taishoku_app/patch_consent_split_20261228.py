#!/usr/bin/env python3
"""Split consent gate (2026-12-28, HQ/audit decision):
- The Tally forms (full and light) now ask consent as two separate required
  questions (health-data consent / service-scope confirmation) instead of one
  checkbox group with two options.
- The field maps collapse both legacy options to a single 'confirmed' value,
  so per-item consent is derived in the normalizer from the raw payload's
  selected option texts, classified by the maps' consent_items labels (the
  maps already carry consent_items via src/).
- The pipeline gate then requires both items individually whenever the
  derivation ran; when it did not run (no consent field in the payload),
  the legacy combined check decides, unchanged.
- This patch exists because build.sh regenerates runtime/ from the bundle:
  edits made only under runtime/ do not survive a deploy.
"""
from pathlib import Path

import sys

ROOT = Path(sys.argv[1])

# --- normalize: derive per-item consent from the raw payload -----------------
NORM = ROOT / 'workflow_rule_package_v0.1' / 'normalize_tally_submission.mjs'
t = NORM.read_text(encoding='utf-8')
assert 'patch_consent_split_20261228' not in t, 'normalize already patched'

ANCHOR_N = "  normalized.adapter_warnings = unmapped;"
assert t.count(ANCHOR_N) == 1, 'normalize anchor not found exactly once'

DERIVE = """  // 2026-12-28 (patch_consent_split_20261228): consent detail derivation.
  // The consent question exists in two shapes: one checkbox group with two
  // options (legacy), and two separate required questions (current). The
  // field map collapses both options of the legacy group to a single
  // 'confirmed' value, so the gate cannot tell which items were agreed to.
  // Derive per-item consent from the raw payload's selected option texts,
  // classified by the map's consent_items labels.
  const consentSpec = activeMap.consent_items;
  if (consentSpec) {
    const questionKeys = new Set((consentSpec.question_labels || []).map(labelKey).filter(Boolean));
    const healthKeys = new Set((consentSpec.health_labels || []).map(normalizeLabel));
    const scopeKeys = new Set((consentSpec.scope_labels || []).map(normalizeLabel));
    let sawConsentField = false;
    let health = false;
    let scope = false;
    const root = unwrapPayload(payload) || {};
    for (const f of Array.isArray(root.fields) ? root.fields : []) {
      const key = labelKey(f?.label ?? f?.question ?? f?.title);
      if (!key || !questionKeys.has(key)) continue;
      sawConsentField = true;
      const selected = Array.isArray(f?.value) ? f.value : (f?.value == null ? [] : [f.value]);
      for (const sel of selected) {
        const text = runtimeOptionText(f, idFromValue(sel)) ?? (typeof sel === 'string' ? sel : null);
        if (!text) continue;
        const norm = normalizeLabel(text);
        if (healthKeys.has(norm)) health = true;
        if (scopeKeys.has(norm)) scope = true;
      }
    }
    if (sawConsentField) {
      normalized.consent_health = health;
      normalized.consent_scope = scope;
      // Keep the legacy combined value available for downstream consumers
      // whenever both items were agreed to (e.g. the split-question shape,
      // where the legacy group field no longer exists).
      if (health && scope && !normalized.service_scope_consent) {
        normalized.service_scope_consent = ['confirmed'];
      }
    }
  }

"""
t = t.replace(ANCHOR_N, DERIVE + ANCHOR_N, 1)
NORM.write_text(t, encoding='utf-8')

# --- process: require both consent items when derived ------------------------
PROC = ROOT / 'workflow_pipeline_v0.1' / 'process_tally_submission.mjs'
t = PROC.read_text(encoding='utf-8')
assert 'patch_consent_split_20261228' not in t, 'process already patched'

ANCHOR_P = "  if (answer.delivery_email &&"
assert t.count(ANCHOR_P) == 1, 'process anchor not found exactly once'

GATE = """  // 2026-12-28 (patch_consent_split_20261228): when the normalizer derived
  // per-item consent, both items are required individually. (When it did not
  // run, the legacy combined check above decides, unchanged.)
  if (typeof answer.consent_health === 'boolean' || typeof answer.consent_scope === 'boolean') {
    if (answer.consent_health !== true) errors.push('健康に関する回答への同意が確認できません');
    if (answer.consent_scope !== true) errors.push('サービス範囲の同意が確認できません');
  }

"""
t = t.replace(ANCHOR_P, GATE + ANCHOR_P, 1)
PROC.write_text(t, encoding='utf-8')

print('patch_consent_split_20261228 applied')
