import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const map = JSON.parse(fs.readFileSync(path.join(here, 'tally_field_map.v1.json'), 'utf8'));

function unwrapPayload(payload) {
  return payload?.data?.fields ? payload.data : payload;
}

function normalizeLabel(value) {
  return String(value ?? '')
    .normalize('NFKC')
    .replace(/[\s\u3000]/g, '')
    .replace(/[?？。．・:：()（）「」『』【】\[\]※]/g, '');
}

function labelKey(value) {
  const normalized = normalizeLabel(value);
  return normalized ? `label:${normalized}` : null;
}

function makeRawIndex(payload) {
  const root = unwrapPayload(payload) || {};
  const index = new Map();
  const fields = Array.isArray(root.fields) ? root.fields : [];
  for (const f of fields) {
    const id = f.key ?? f.id ?? f.uuid ?? f.field_id ?? f.fieldId;
    if (id) index.set(id, f);
    const byLabel = labelKey(f.label ?? f.question ?? f.title);
    if (byLabel && !index.has(byLabel)) index.set(byLabel, f);
  }
  for (const [k, v] of Object.entries(root.answers || {})) {
    index.set(k, { key: k, value: v?.value ?? v, options: v?.options ?? [] });
  }
  for (const [k, v] of Object.entries(root)) {
    if (!['fields', 'answers'].includes(k)) index.set(k, { key: k, value: v });
  }
  return index;
}

function idFromValue(value) {
  if (value && typeof value === 'object') return value.id ?? value.uuid ?? value.key ?? value.value ?? value.text ?? null;
  return value;
}

function addDaysStr(s, days) {
  const d = new Date(`${s}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return null;
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function ageAtDate(birth, target) {
  const b = new Date(`${birth}T00:00:00Z`);
  const t = new Date(`${target}T00:00:00Z`);
  if (Number.isNaN(b.getTime()) || Number.isNaN(t.getTime())) return null;
  // Age increments on the day before the birthday (Age Calculation Act).
  const inc = new Date(Date.UTC(t.getUTCFullYear(), b.getUTCMonth(), b.getUTCDate()));
  inc.setUTCDate(inc.getUTCDate() - 1);
  let age = t.getUTCFullYear() - b.getUTCFullYear();
  if (t < inc) age -= 1;
  return age >= 0 && age < 130 ? age : null;
}

function parseNumber(value) {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (typeof value !== 'string') return null;
  const normalized = value.replace(/[，,円￥\s]/g, '').replace(/[０-９]/g, d => String('０１２３４５６７８９'.indexOf(d)));
  const match = normalized.match(/-?\d+(?:\.\d+)?/);
  return match ? Number(match[0]) : null;
}

function runtimeOptionText(source, selectedId) {
  const options = Array.isArray(source?.options) ? source.options : [];
  const option = options.find(x => String(x?.id ?? x?.uuid ?? x?.key) === String(selectedId));
  return option?.text ?? option?.label ?? option?.value ?? null;
}

function mapChoice(field, source, rawValue) {
  const selected = idFromValue(rawValue);
  if (selected === null || selected === undefined || selected === '') return { value: null, known: true };

  // 1) Resolve by the option's current visible text first: Tally keeps an
  // option's ID when its label is edited, so historical ID maps go stale.
  const runtimeText = runtimeOptionText(source, selected) ?? (typeof selected === 'string' ? selected : null);
  if (runtimeText) {
    const wanted = normalizeLabel(runtimeText);
    for (const [label, internal] of Object.entries(field.option_labels || {})) {
      if (normalizeLabel(label) === wanted) return { value: internal, known: true };
    }
  }

  // 2) Fall back to known historical option IDs.
  if (field.options?.[selected]) return { value: field.options[selected], known: true };
  return { value: selected, known: false, runtime_text: runtimeText };
}

function mapValue(field, source) {
  const raw = source?.value ?? source?.answer ?? source?.response ?? null;
  if (raw === undefined || raw === null || raw === '') return { value: null, unknown: [] };
  if (field.kind === 'number') return { value: parseNumber(raw), unknown: [] };
  if (field.kind === 'text' || field.kind === 'date') {
    return { value: typeof raw === 'object' ? (raw.value ?? raw.text ?? null) : raw, unknown: [] };
  }
  if (field.kind === 'multiple') {
    const values = Array.isArray(raw) ? raw : [raw];
    const mapped = values.map(v => mapChoice(field, source, v));
    return {
      value: mapped.map(x => x.value).filter(v => v !== null && v !== undefined && v !== ''),
      unknown: mapped.filter(x => !x.known),
    };
  }
  const first = Array.isArray(raw) ? raw[0] : raw;
  const mapped = mapChoice(field, source, first);
  return { value: mapped.value, unknown: mapped.known ? [] : [mapped] };
}

function candidateLabelKeys(field) {
  return [field.question, ...(field.question_aliases || [])].map(labelKey).filter(Boolean);
}

export function normalizeTallySubmission(payload, mapOverride) {
  const activeMap = mapOverride ?? map;
  const raw = makeRawIndex(payload);
  const normalized = { form_id: activeMap.form_id, field_map_version: activeMap.map_version };
  const unmapped = [];

  for (const field of activeMap.fields) {
    let sourceKey = null;
    if (field.field_id && raw.has(field.field_id)) sourceKey = field.field_id;
    if (!sourceKey) sourceKey = (field.field_id_aliases || []).find(id => raw.has(id)) ?? null;
    if (!sourceKey) sourceKey = candidateLabelKeys(field).find(k => raw.has(k)) ?? null;
    if (!sourceKey) continue;

    const source = raw.get(sourceKey);
    const mapped = mapValue(field, source);
    normalized[field.internal_key] = mapped.value;
    for (const unknown of mapped.unknown) {
      unmapped.push({
        internal_key: field.internal_key,
        raw_value: unknown.value,
        option_text: unknown.runtime_text ?? null,
      });
    }
  }

  // Backward compatibility: old form combined "next job decided" into work ability.
  if (normalized.can_start_new_job === 'next_job_decided' && !normalized.job_intent) {
    normalized.job_intent = 'next_job_decided';
    normalized.can_start_new_job = 'now';
  }

  // B: the light UI question cannot establish both internal requirements by itself.
  // YES proves at least a consecutive 3-day waiting period was included in the user's answer,
  // but the post-wait payable day is kept unknown until supplemental confirmation/review.
  if (normalized.waiting_combined_four_days === 'yes') {
    normalized.waiting_three_days_completed = 'yes';
    normalized.payable_absence_after_waiting = 'unknown';
  } else if (normalized.waiting_combined_four_days === 'no') {
    normalized.waiting_three_days_completed = 'unknown';
    normalized.payable_absence_after_waiting = 'unknown';
  } else if (normalized.waiting_combined_four_days === 'unknown') {
    normalized.waiting_three_days_completed = 'unknown';
    normalized.payable_absence_after_waiting = 'unknown';
  }

  normalized.health_reason_selected = (normalized.exit_reasons || []).includes('health');
  normalized.deadline_exists = normalized.deadline_exists_answer === 'yes';

  const wage = parseNumber(normalized.wage_value_raw);
  if (normalized.wage_input_method === 'six_month_total' && wage !== null) normalized.wage_6m_total = wage;
  if (normalized.wage_input_method === 'regular_month' && wage !== null) normalized.wage_regular_month_estimate = wage;

  // 2026-12-21: the pre-exit last-day attendance question feeds the same
  // sickness post-exit checks that read worked_on_exit_date (which is only
  // asked of people who already left).
  if (!normalized.worked_on_exit_date && normalized.last_day_attendance) {
    if (normalized.last_day_attendance === 'attends') normalized.worked_on_exit_date = 'worked_or_planned';
    else if (normalized.last_day_attendance === 'not_attend') normalized.worked_on_exit_date = 'not_worked_or_not_planned';
    else if (normalized.last_day_attendance === 'undecided') normalized.worked_on_exit_date = 'undecided';
  }

  // 2026-12-21: the split status questions recombine into the legacy
  // "working with health concern" status used by the health module.
  if (normalized.employment_status === 'working' && normalized.health_concern === 'yes') {
    normalized.employment_status = 'working_with_health_concern';
  }

  // 2026-12-21: age comes from the birth date, measured at the separation
  // date (exit date + 1). Without a decided exit date, today's age is a
  // provisional stand-in so the report can still be produced.
  if (normalized.birth_date) {
    const target = normalized.exit_date ? addDaysStr(normalized.exit_date, 1) : new Date().toISOString().slice(0, 10);
    const derivedAge = target ? ageAtDate(normalized.birth_date, target) : null;
    if (derivedAge !== null) {
      normalized.age_at_exit = derivedAge;
      normalized.age_basis = normalized.exit_date ? 'separation_date' : 'provisional_today';
    }
  }

  // 2026-12-21: a single standard monthly remuneration stands for the
  // 12-month average only when the respondent says it did not change.
  if (Number.isFinite(normalized.standard_monthly_remuneration)) {
    const v = normalized.standard_monthly_remuneration;
    normalized.standard_monthly_remunerations = normalized.remuneration_changed_12m === 'almost_same' ? Array(12).fill(v) : [v];
  }

  // 2026-12-21: staged absence questions give the waiting-period facts
  // directly (consecutive days including weekends and paid leave).
  const absenceDays = normalized.absence_days_consecutive;
  if (Number.isFinite(absenceDays)) {
    if (absenceDays >= 4) {
      normalized.waiting_three_days_completed = 'yes';
      normalized.payable_absence_after_waiting = 'yes';
    } else if (absenceDays === 3) {
      normalized.waiting_three_days_completed = 'yes';
      normalized.payable_absence_after_waiting = 'no';
    } else if (absenceDays >= 1) {
      normalized.waiting_three_days_completed = 'no';
      normalized.payable_absence_after_waiting = 'no';
    }
  }

  // 2026-12-28: consent detail derivation. The consent question exists in two
  // shapes: one checkbox group with two options (legacy), and two separate
  // required questions (current). The field map collapses both options of the
  // legacy group to a single 'confirmed' value, so the gate cannot tell which
  // items were agreed to. Derive per-item consent from the raw payload's
  // selected option texts, classified by the map's consent_items labels.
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

  normalized.adapter_warnings = unmapped;
  return normalized;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const inputPath = process.argv[2];
  if (!inputPath) {
    console.error('Usage: node normalize_tally_submission.mjs tally-submission.json');
    process.exit(2);
  }
  const input = JSON.parse(fs.readFileSync(path.resolve(inputPath), 'utf8'));
  process.stdout.write(`${JSON.stringify(normalizeTallySubmission(input), null, 2)}\n`);
}
