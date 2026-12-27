import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

import { normalizeTallySubmission } from '../workflow_rule_package_v0.1/normalize_tally_submission.mjs';
import { evaluate } from '../workflow_rule_package_v0.1/evaluate.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const projectRoot = path.resolve(here, '..');
const renderer = path.join(projectRoot, 'report_template_v0.1', 'render_report.py');
const lightRenderer = path.join(projectRoot, 'report_template_v0.1', 'render_light_report.py');
const partialRenderer = path.join(projectRoot, 'report_template_v0.1', 'render_partial_report.py');
const lightMapPath = path.join(projectRoot, 'workflow_rule_package_v0.1', 'tally_field_map.light.json');
const lightMap = fs.existsSync(lightMapPath) ? JSON.parse(fs.readFileSync(lightMapPath, 'utf8')) : null;

function isPartialPayload(payload) {
  const formId = payloadRoot(payload)?.formId ?? payloadRoot(payload)?.form_id;
  return formId === 'PARTIAL_FORM';
}

function isLightPayload(payload) {
  if (!lightMap) return false;
  const formId = payloadRoot(payload)?.formId ?? payloadRoot(payload)?.form_id;
  if (!formId) return false;
  return formId === (process.env.TALLY_LIGHT_FORM_ID || '') || formId === lightMap.form_id;
}

function utcDate(value = new Date()) {
  return value.toISOString().slice(0, 10);
}

function payloadRoot(payload) {
  return payload?.data ?? payload ?? {};
}

function safeToken(value) {
  return String(value || '')
    .normalize('NFKC')
    .replace(/[^A-Za-z0-9_-]/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 48);
}

function referenceId(payload) {
  const root = payloadRoot(payload);
  const sourceId = root.responseId ?? root.response_id ?? root.submissionId ?? root.submission_id ?? payload?.eventId ?? payload?.event_id;
  const safeSourceId = safeToken(sourceId);
  if (safeSourceId) return `WF-${safeSourceId}`;
  const digest = crypto.createHash('sha256').update(JSON.stringify(payload)).digest('hex').slice(0, 10).toUpperCase();
  return `WF-${utcDate().replaceAll('-', '')}-${digest}`;
}

function submittedDate(payload) {
  const root = payloadRoot(payload);
  const raw = root.createdAt ?? root.created_at ?? root.submittedAt ?? root.submitted_at ?? payload?.createdAt ?? payload?.created_at;
  if (!raw) return utcDate();
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return utcDate();
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Tokyo', year: 'numeric', month: '2-digit', day: '2-digit' }).format(parsed);
}

function collectCoreErrors(answer) {
  const errors = [];
  if (answer.form_kind === 'partial') {
    if (!answer.display_name) errors.push('レポート表示名がありません');
    if (!Array.isArray(answer.service_scope_consent) || !answer.service_scope_consent.includes('confirmed')) {
      errors.push('サービス範囲の同意が確認できません');
    }
    return errors;
  }
  const required = []; // no-stop policy 2026-12-24: only consent (below) can block
  for (const [key, label] of required) {
    const value = answer[key];
    if (value === undefined || value === null || value === '') errors.push(`${label}がありません`);
  }
  // 2026-12-28: both consent items are required individually. When the
  // normalizer could derive per-item consent from the raw payload, require
  // both items; the combined 'confirmed' value alone no longer suffices.
  if (typeof answer.consent_health === 'boolean' || typeof answer.consent_scope === 'boolean') {
    if (answer.consent_health !== true) errors.push('健康に関する回答への同意が確認できません');
    if (answer.consent_scope !== true) errors.push('サービス範囲の同意が確認できません');
  } else if (!Array.isArray(answer.service_scope_consent) || !answer.service_scope_consent.includes('confirmed')) {
    errors.push('サービス範囲の同意が確認できません');
  }
  if (answer.delivery_email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(answer.delivery_email)) {
    errors.push('納品先メールアドレスの形式を確認してください');
  }
  return errors;
}

function collectMissingInputs(evaluation) {
  const missing = [];
  for (const key of ['sickness_allowance', 'employment_insurance']) {
    for (const item of evaluation?.[key]?.missing_inputs ?? []) missing.push(item);
  }
  return [...new Set(missing)];
}

function writeJson(target, value) {
  fs.writeFileSync(target, `${JSON.stringify(value, null, 2)}\n`, 'utf8');
}

function sha256File(target) {
  return crypto.createHash('sha256').update(fs.readFileSync(target)).digest('hex');
}

function runRenderer(answerPath, htmlPath, snapshotPath, rendererFile = renderer) {
  const python = process.env.WORKFLOW_PYTHON || 'python3';
  const args = [rendererFile, answerPath, '--html', htmlPath, '--snapshot', snapshotPath];
  const proc = spawnSync(python, args, { cwd: projectRoot, encoding: 'utf8' });
  if (proc.status !== 0) {
    const details = [proc.stdout, proc.stderr].filter(Boolean).join('\n').trim();
    throw new Error(`レポート生成に失敗しました${details ? `:\n${details}` : ''}`);
  }
}

export function processTallySubmission(payload, options = {}) {
  const outputRoot = path.resolve(options.outputRoot ?? path.join(projectRoot, 'output', 'jobs'));
  const id = referenceId(payload);
  const jobDir = path.join(outputRoot, id);
  fs.mkdirSync(jobDir, { recursive: true });

  const sourcePath = path.join(jobDir, 'source_payload.json');
  const answerPath = path.join(jobDir, 'normalized_answer.json');
  const evaluationPath = path.join(jobDir, 'evaluation.json');
  const manifestPath = path.join(jobDir, 'job_manifest.json');
  const htmlPath = path.join(jobDir, 'report_preview.html');

  writeJson(sourcePath, payload);
  const partial = isPartialPayload(payload);
  const light = !partial && isLightPayload(payload);
  const answer = normalizeTallySubmission(payload, (light || partial) ? lightMap : undefined);
  answer.form_kind = partial ? 'partial' : (light ? 'light' : 'full');
  if (partial) answer.topic = payloadRoot(payload)?.topic ?? null;
  answer.reference_id = id;
  answer.as_of_date = submittedDate(payload);
  writeJson(answerPath, answer);

  const coreErrors = collectCoreErrors(answer);
  if (coreErrors.length > 0) {
    const manifest = {
      pipeline_version: '0.2.0',
      reference_id: id,
      status: 'blocked',
      delivery_allowed: false,
      automatic_delivery: false,
      errors: coreErrors,
      files: { source_payload: sourcePath, normalized_answer: answerPath },
      updated_at: new Date().toISOString(),
    };
    writeJson(manifestPath, manifest);
    return { ...manifest, job_dir: jobDir, manifest_path: manifestPath };
  }

  const evaluation = evaluate(answer);
  writeJson(evaluationPath, evaluation);
  runRenderer(answerPath, htmlPath, evaluationPath, partial ? partialRenderer : (light ? lightRenderer : renderer));

  const adapterWarnings = answer.adapter_warnings ?? [];
  const missingInputs = collectMissingInputs(evaluation);
  const reviewReasons = [
    ...(evaluation.human_review?.reasons ?? []),
    ...(adapterWarnings.length ? ['Tallyの未対応選択肢がある'] : []),
    ...(missingInputs.length ? ['計算・判定に必要な情報が不足している'] : []),
  ];
  const reviewRequired = false; // no-stop policy 2026-12-24: warnings never block generation
  const hadAdapterWarnings = Boolean(adapterWarnings.length);
  const manifest = {
    pipeline_version: '0.2.0',
    reference_id: id,
    form_kind: partial ? 'partial' : (light ? 'light' : 'full'),
    ...(partial ? { topic: answer.topic } : {}),
    status: reviewRequired ? 'review_required' : 'ready_for_manual_delivery',
    delivery_allowed: !reviewRequired,
    automatic_delivery: false,
    human_review: {
      required: hadAdapterWarnings,
      reasons: [...new Set(reviewReasons)],
      missing_inputs: missingInputs,
      adapter_warnings: adapterWarnings,
    },
    primary_artifact: 'html_report',
    review_artifact: 'html_preview',
    files: {
      source_payload: sourcePath,
      normalized_answer: answerPath,
      evaluation: evaluationPath,
      html_report: htmlPath,
      html_preview: htmlPath,
    },
    artifacts: {
      html_sha256: sha256File(htmlPath),
    },
    updated_at: new Date().toISOString(),
  };
  writeJson(manifestPath, manifest);
  return { ...manifest, job_dir: jobDir, manifest_path: manifestPath };
}

function parseCli(argv) {
  const input = argv[2];
  let outputRoot;
  for (let i = 3; i < argv.length; i += 1) {
    if (argv[i] === '--output-root') outputRoot = argv[++i];
  }
  return { input, outputRoot };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const { input, outputRoot } = parseCli(process.argv);
  if (!input) {
    console.error('Usage: node process_tally_submission.mjs tally-webhook.json [--output-root output/jobs]');
    process.exit(2);
  }
  try {
    const payload = JSON.parse(fs.readFileSync(path.resolve(input), 'utf8'));
    const result = processTallySubmission(payload, { outputRoot });
    process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
    if (result.status === 'blocked') process.exitCode = 1;
  } catch (error) {
    console.error(error.stack || error.message || String(error));
    process.exit(1);
  }
}
