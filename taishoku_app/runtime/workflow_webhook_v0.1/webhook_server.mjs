import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import pg from 'pg';
import { resolveReportAccess, resolvePendingReview } from '../workflow_report_access_v0.1/report_access.mjs';
import { interimGuidanceHtml } from './partial_guidance.mjs';

const { Client: PgClient } = pg;

const here = path.dirname(fileURLToPath(import.meta.url));
const projectRoot = path.resolve(here, '..');
const workerPath = path.join(here, 'queue_worker.mjs');
const persistencePath = path.join(projectRoot, 'workflow_persistence_v0.1', 'persist_job.mjs');
const instantFinalizePath = path.join(projectRoot, 'workflow_pipeline_v0.1', 'instant_finalize.mjs');
const recoveryPath = path.join(projectRoot, 'workflow_persistence_v0.1', 'recover_jobs.mjs');
const REPORT_TOKEN_RE = /^[A-Za-z0-9_-]{43}$/;

// Only store a hash of the secret token on disk. This status file never grants
// access to a report and must not be confused with an approval.
function instantStatusPath(outputRoot, token) {
  const tokenHash = crypto.createHash('sha256').update(token).digest('hex');
  return path.join(outputRoot, '.instant-status', `${tokenHash}.json`);
}

function writeInstantStatus(outputRoot, token, state) {
  const target = instantStatusPath(outputRoot, token);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  const temp = `${target}.tmp-${process.pid}-${crypto.randomBytes(4).toString('hex')}`;
  fs.writeFileSync(temp, JSON.stringify(state), { encoding: 'utf8', mode: 0o600 });
  fs.renameSync(temp, target);
}

function readInstantStatus(outputRoot, token) {
  try {
    return JSON.parse(fs.readFileSync(instantStatusPath(outputRoot, token), 'utf8'));
  } catch {
    return null;
  }
}

function instantReportFailed(outputRoot, token) {
  const state = readInstantStatus(outputRoot, token);
  return state?.status === 'failed' || state?.status === 'review_required' ||
    (state?.status === 'pending' && Number.isFinite(state.started_at) && Date.now() - state.started_at > 180000);
}

function sendJson(res, status, body) {
  const encoded = Buffer.from(`${JSON.stringify(body)}\n`, 'utf8');
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': encoded.length,
    'cache-control': 'no-store',
  });
  res.end(encoded);
}

function sendPublicStatus(res, body) {
  const encoded = Buffer.from(`${JSON.stringify(body)}\n`, 'utf8');
  res.writeHead(200, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': encoded.length,
    'cache-control': 'no-store',
    'access-control-allow-origin': 'https://kusakatsu0121-boop.github.io',
    'vary': 'Origin',
    'x-content-type-options': 'nosniff',
  });
  res.end(encoded);
}

function sendHtml(res, status, html) {
  const body = Buffer.from(String(html || ''), 'utf8');
  res.writeHead(status, {
    'content-type': 'text/html; charset=utf-8',
    'content-length': body.length,
    'cache-control': 'private, no-store',
    'x-robots-tag': 'noindex, nofollow, noarchive',
    'referrer-policy': 'no-referrer',
    'x-content-type-options': 'nosniff',
  });
  res.end(body);
}

function sendPrivateReport(res, htmlBytes) {
  const body = Buffer.isBuffer(htmlBytes) ? htmlBytes : Buffer.from(htmlBytes || '');
  res.writeHead(200, {
    'content-type': 'text/html; charset=utf-8',
    'content-length': body.length,
    'cache-control': 'private, no-store',
    'x-robots-tag': 'noindex, nofollow, noarchive',
    'referrer-policy': 'no-referrer',
    'x-content-type-options': 'nosniff',
  });
  res.end(body);
}

function redirect(res, location) {
  res.writeHead(302, {
    location,
    'cache-control': 'no-store',
    'referrer-policy': 'no-referrer',
  });
  res.end();
}

function reportUnavailablePage(outputRoot, token, durableState = null) {
  const state = readInstantStatus(outputRoot, token) || durableState;
  const review = state?.status === 'review_required';
  const hints = [];
  const missing = Array.isArray(state?.missing_inputs) ? state.missing_inputs : [];
  const reasons = Array.isArray(state?.review_reasons) ? state.review_reasons : [];
  if (missing.includes('wage_6m_total_or_regular_month')) hints.push('金額まで知りたいときは、給与明細などで退職前6か月の賃金か普段の給与額を確認してください。');
  if (missing.includes('cause_work_related')) hints.push('仕事や通勤が原因かもしれない場合は、会社の人事・給与担当に「労災になるか、傷病手当金はどこへ聞けばいいか」を確認してください。会社に聞きづらければ、労働基準監督署でも相談できます。');
  if (reasons.some(v => String(v).includes('待期3日'))) hints.push('休んだ日を、最初の連続3日と4日目以降に分け、給与や手当が出た日も確認してください。');
  if (reasons.some(v => String(v).includes('離職理由'))) hints.push('離職票-2の離職理由が実際と違うなら、住居所を管轄するハローワークで失業手当の手続きをするときに「離職理由が実際と違います」と伝えてください。経緯が分かる資料があれば持参してください。');
  const title = review ? 'ここだけ確認してください' : 'うまく処理できませんでした';
  const explanation = review
    ? '正式レポートを出す前に、まだ決めきれない点があります。下の「次に確認すること」だけ見れば大丈夫です。'
    : 'うまく処理できませんでした。入力し直す前に、少し時間を置いてもう一度お試しください。';
  const interim = review ? interimGuidanceHtml(missing, reasons) : '';
  const details = review && hints.length
    ? `<h2 style="font-size:1.1rem">次に確認すること</h2><ul>${hints.map(v => `<li>${v}</li>`).join('')}</ul>`
    : '';
  return `<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${title}</title></head><body style="font-family:sans-serif;max-width:36rem;margin:8vh auto;padding:1.5rem;line-height:1.8"><h1>${title}</h1><p>${explanation}</p>${details}${interim}<p>分かったことが増えたら、必要に応じてもう一度進めてください。</p></body></html>`;
}

async function safeResolvePendingReview(token) {
  try { return await resolvePendingReview(token); }
  catch (error) {
    console.error(JSON.stringify({ status: 'review_lookup_error', error: error.message || String(error), automatic_delivery: false }));
    return null;
  }
}

function processingPage() {
  return `<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="3">
<title>必要な内容を整理しています</title>
<style>
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;margin:0;background:#f5f7fb;color:#18202a}
main{max-width:560px;margin:10vh auto;padding:24px 18px}
.card{background:#fff;border:1px solid #e5e9ef;border-radius:20px;padding:30px 22px;box-shadow:0 10px 30px rgba(20,35,55,.07)}
.dot{width:14px;height:14px;border-radius:50%;background:#16263a;animation:p 1.2s ease-in-out infinite;margin-bottom:18px}
@keyframes p{50%{opacity:.25;transform:scale(.8)}}
h1{font-size:24px;margin:0 0 12px}p{line-height:1.8;margin:0;color:#4f5a67}
.bar{height:6px;background:#e8ecf1;border-radius:99px;overflow:hidden;margin:20px 0 4px}
.bar i{display:block;height:100%;width:40%;background:#16263a;border-radius:99px;animation:b 1.6s ease-in-out infinite}
@keyframes b{0%{transform:translateX(-110%)}100%{transform:translateX(280%)}}
.sub{font-size:13px;color:#687382;margin-top:14px}
</style>
</head>
<body><main><div class="card"><div class="dot"></div><h1>送信できました</h1><p>いま、必要な手続きと確認先を整理しています。通常は30秒〜1分ほどで結果が出ますが、混み合っている時は10分ほどかかる場合があります。画面を閉じずにお待ちください。再送信はしないでください。分からないところがあれば、次に確認することをそのまま表示します。</p><div class="bar"><i></i></div><p class="sub">このページのアドレスを保存しておくと、途中で閉じてしまっても、あとから結果を開き直せます。</p></div></main></body>
</html>`;
}

function safeId(value) {
  return String(value || '')
    .normalize('NFKC')
    .replace(/[^A-Za-z0-9_-]/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 80);
}

function loadJsonSafe(filePath) {
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf8'));
  } catch {
    return null;
  }
}

// Partial diagnosis (self-hosted form): the browser posts internal keys and
// values; the server builds a Tally-shaped payload from the same light field
// map the pipeline normalizes with, so labels and option ids always match by
// construction. Spec lives in workflow_rule_package_v0.1/partial_topics.json.
const partialLightMap = loadJsonSafe(path.join(projectRoot, 'workflow_rule_package_v0.1', 'tally_field_map.light.json'));
const partialTopicsSpec = loadJsonSafe(path.join(projectRoot, 'workflow_rule_package_v0.1', 'partial_topics.json'));
const PARTIAL_FORM_ID = 'PARTIAL_FORM';
const PARTIAL_CORS_ORIGIN = 'https://kusakatsu0121-boop.github.io';

function partialOptionList(entry) {
  const labels = entry.option_labels || {};
  const textByValue = {};
  for (const [text, value] of Object.entries(labels)) {
    if (!(value in textByValue)) textByValue[value] = text;
  }
  return Object.entries(entry.options || {}).map(([id, value]) => ({ id, text: textByValue[value] || String(value), value }));
}

function buildPartialPayload({ token, topic, answers }) {
  if (!partialLightMap || !partialTopicsSpec) return { error: 'partial_not_configured' };
  const spec = partialTopicsSpec.topics?.[topic];
  if (!spec) return { error: 'unknown_topic' };
  if (!answers || typeof answers !== 'object' || Array.isArray(answers)) return { error: 'invalid_answers' };
  const allowed = new Set([...(spec.required || []), ...(spec.optional || [])]);
  const byKey = new Map((partialLightMap.fields || []).map(f => [f.internal_key, f]));
  for (const key of Object.keys(answers)) {
    if (!allowed.has(key)) return { error: `unexpected_field:${key}` };
    if (!byKey.has(key)) return { error: `unknown_field:${key}` };
  }
  // No-stop policy (2026-12-24): the topic 'required' lists only decide which questions
  // the form shows. The single hard requirement is consent; every other field may be
  // skipped and is reported as missing inside the report instead of stopping generation.
  if (!Array.isArray(answers.service_scope_consent) || !answers.service_scope_consent.includes('confirmed')) {
    return { error: 'consent_required' };
  }
  if (!answers.display_name) answers.display_name = 'ゲスト';
  // If a wage method was chosen but no amount came with it, treat wages as unconfirmed
  // (amounts are then reported as not computable rather than blocking the submission).
  if (answers.wage_input_method && answers.wage_input_method !== 'unavailable') {
    const w = answers.wage_value_raw;
    if (typeof w !== 'number' || !(w > 0)) delete answers.wage_input_method;
  }
  const fields = [];
  for (const [key, value] of Object.entries(answers)) {
    const entry = byKey.get(key);
    const base = { key: `question_${String(entry.field_id || key).slice(0, 6)}`, label: entry.question };
    if (entry.kind === 'single') {
      const options = partialOptionList(entry);
      if (!options.some(o => o.value === value)) return { error: `invalid_value:${key}` };
      const uuid = options.find(o => o.value === value).id;
      fields.push({ ...base, type: 'MULTIPLE_CHOICE', value: [uuid], options: options.map(({ id, text }) => ({ id, text })) });
    } else if (entry.kind === 'multiple') {
      const options = partialOptionList(entry);
      if (!Array.isArray(value) || !value.length || !value.every(v => options.some(o => o.value === v))) {
        return { error: `invalid_value:${key}` };
      }
      const uuids = options.filter(o => value.includes(o.value)).map(o => o.id);
      fields.push({ ...base, type: 'CHECKBOXES', value: uuids, options: options.map(({ id, text }) => ({ id, text })) });
    } else if (entry.kind === 'number') {
      if (typeof value !== 'number' || !Number.isFinite(value) || value < 0 || value > 100000000) {
        return { error: `invalid_value:${key}` };
      }
      fields.push({ ...base, type: 'INPUT_NUMBER', value });
    } else if (entry.kind === 'date') {
      if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value) || Number.isNaN(new Date(value).getTime())) {
        return { error: `invalid_value:${key}` };
      }
      fields.push({ ...base, type: 'INPUT_DATE', value });
    } else {
      if (typeof value !== 'string' || value.length > 50) return { error: `invalid_value:${key}` };
      fields.push({ ...base, type: 'INPUT_TEXT', value });
    }
  }
  const digest = crypto.createHash('sha256').update(token).digest('hex');
  return {
    payload: {
      eventType: 'FORM_RESPONSE',
      eventId: `partial-${digest.slice(0, 24)}`,
      createdAt: new Date().toISOString(),
      data: {
        formId: PARTIAL_FORM_ID,
        responseId: `P${digest.slice(0, 16)}`,
        topic,
        fields,
        hiddenFields: { instant_token: token },
      },
    },
  };
}


// Paid-report purchase-intent measurement (2026-12-25).
// Clicks on the announcement block in light/partial result pages are recorded
// in taishoku_paid_interest (kind only) and feature choices as a second row.
async function recordPaidInterest(kind, choice) {
  if (!process.env.DATABASE_URL) return;
  try {
    const { default: pg } = await import('pg');
    const connectionString = process.env.DATABASE_URL;
    const needsSsl = /sslmode=(require|verify-ca|verify-full)/i.test(connectionString) || /neon\.tech/i.test(connectionString);
    const client = new pg.Client({ connectionString, ssl: needsSsl ? { rejectUnauthorized: false } : undefined });
    await client.connect();
    try {
      await client.query(`create table if not exists taishoku_paid_interest (
        id bigserial primary key,
        kind text not null,
        choice text,
        created_at timestamptz not null default now()
      )`);
      await client.query('insert into taishoku_paid_interest (kind, choice) values ($1, $2)', [kind, choice]);
    } finally {
      await client.end();
    }
  } catch (error) {
    console.error(JSON.stringify({ status: 'paid_interest_record_error', error: error.message || String(error) }));
  }
}

function paidPageShell(title, bodyHtml) {
  return `<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>${title}</title>
<style>
body{margin:0;background:#f5f7fb;color:#18202a;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:680px;margin:0 auto;padding:28px 18px 48px}
section{background:#fff;border:1px solid #e5e9ef;border-radius:18px;padding:22px}
h1{font-size:22px;line-height:1.45;margin:0 0 12px}
p,li{font-size:16px;line-height:1.8}
a.choice{display:block;margin:10px 0;padding:15px 16px;border:1px solid #c9d4e4;border-radius:12px;color:#16263a;font-weight:700;text-decoration:none;background:#eef3ff}
.foot{font-size:13px;color:#687382}
</style>
</head>
<body>
<main>
<section>
${bodyHtml}
</section>
</main>
</body>
</html>`;
}

function paidInterestPage(kind) {
  const choices = [
    ['timeline', '週ごとの行動表（時系列）'],
    ['compare', 'シナリオ比較（退職日をずらした場合など）'],
    ['docs', '書類チェック'],
    ['calendar', '期限カレンダー・保存版PDF'],
  ];
  const links = choices.map(([value, label]) =>
    `<a class="choice" href="/i/paid-choice?k=${encodeURIComponent(kind)}&c=${value}">${label}</a>`).join('\n');
  return paidPageShell('有料版は準備中です', `
<h1>ありがとうございます。有料版はまだ準備中です</h1>
<p>販売を始めるかどうかは、この反応の数を見て決めます。よければ、いちばん欲しいものを1つ選んでください。</p>
${links}
<p class="foot">選ばなくても大丈夫です。このページを閉じても、診断結果はそのまま見られます。</p>`);
}

function paidChoiceDonePage() {
  return paidPageShell('受け取りました', `
<h1>受け取りました</h1>
<p>ありがとうございます。いただいた反応は、販売するかどうか・何から作るかの判断に使います。</p>
<p class="foot">このページは閉じて大丈夫です。</p>`);
}

function eventId(payload, rawBody) {
  const candidate = safeId(payload?.eventId ?? payload?.event_id ?? payload?.data?.responseId ?? payload?.data?.submissionId);
  if (candidate) return candidate;
  return crypto.createHash('sha256').update(rawBody).digest('hex').slice(0, 24);
}

function referenceId(payload) {
  const candidate = safeId(payload?.data?.responseId ?? payload?.data?.submissionId);
  return candidate ? `WF-${candidate}` : null;
}

function scalar(value) {
  if (Array.isArray(value)) return value.length ? scalar(value[0]) : '';
  if (value && typeof value === 'object' && 'value' in value) return scalar(value.value);
  return value == null ? '' : String(value);
}

function extractInstantToken(payload, fieldName) {
  const candidates = [
    payload?.data?.[fieldName],
    payload?.data?.hiddenFields?.[fieldName],
    payload?.data?.hidden_fields?.[fieldName],
  ];
  for (const value of candidates) {
    const token = scalar(value).trim();
    if (REPORT_TOKEN_RE.test(token)) return token;
  }

  const hiddenCollections = [payload?.data?.hiddenFields, payload?.data?.hidden_fields];
  for (const collection of hiddenCollections) {
    if (!Array.isArray(collection)) continue;
    for (const item of collection) {
      if (String(item?.name ?? item?.key ?? item?.label ?? '') !== fieldName) continue;
      const token = scalar(item?.value ?? item?.answer).trim();
      if (REPORT_TOKEN_RE.test(token)) return token;
    }
  }

  const fields = Array.isArray(payload?.data?.fields) ? payload.data.fields : [];
  for (const field of fields) {
    const names = [field?.name, field?.label, field?.key].map(v => String(v ?? ''));
    if (!names.includes(fieldName)) continue;
    const token = scalar(field?.value ?? field?.answer).trim();
    if (REPORT_TOKEN_RE.test(token)) return token;
  }
  return null;
}

function signatureMatches(payload, received, secret) {
  if (!received || !secret) return false;
  const calculated = crypto
    .createHmac('sha256', secret)
    .update(JSON.stringify(payload))
    .digest('base64');
  const a = Buffer.from(received);
  const b = Buffer.from(calculated);
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

function ensureQueue(queueRoot) {
  for (const name of ['pending', 'processing', 'processed', 'failed', 'logs']) {
    fs.mkdirSync(path.join(queueRoot, name), { recursive: true });
  }
}

function eventExists(queueRoot, id) {
  return ['pending', 'processing', 'processed', 'failed'].some(name =>
    fs.existsSync(path.join(queueRoot, name, `${id}.json`))
  );
}

function enqueue(queueRoot, id, payload) {
  const target = path.join(queueRoot, 'pending', `${id}.json`);
  fs.writeFileSync(target, `${JSON.stringify(payload, null, 2)}\n`, { encoding: 'utf8', flag: 'wx' });
  return target;
}

function spawnDetached(scriptPath, args, stdio = 'ignore') {
  const child = spawn(process.execPath, [scriptPath, ...args], {
    cwd: projectRoot,
    detached: true,
    stdio,
    env: process.env,
  });
  child.unref();
  return child;
}

function startWorker(queueRoot, outputRoot) {
  console.log(JSON.stringify({ status: 'worker_starting', queue_root: queueRoot, output_root: outputRoot, automatic_delivery: false }));
  const child = spawnDetached(workerPath, ['--queue-root', queueRoot, '--output-root', outputRoot], ['ignore', 'inherit', 'inherit']);
  child.on('error', error => {
    console.error(JSON.stringify({ status: 'worker_spawn_error', error: error.message || String(error), automatic_delivery: false }));
  });
}

function recordIntake(id, payload) {
  if (!process.env.DATABASE_URL) return;
  const ref = referenceId(payload);
  if (!ref) return;
  const connectionString = process.env.DATABASE_URL;
  const needsSsl = /sslmode=(require|verify-ca|verify-full)/i.test(connectionString) || /neon\.tech/i.test(connectionString);
  const client = new PgClient({
    connectionString,
    ssl: needsSsl ? { rejectUnauthorized: false } : undefined,
  });
  client.connect()
    .then(() => client.query(
      `INSERT INTO taishoku_jobs (
         reference_id, event_id, status, delivery_allowed, automatic_delivery,
         source_payload, persisted_at, updated_at
       ) VALUES ($1, $2, 'received', NULL, FALSE, $3, NOW(), NOW())
       ON CONFLICT (reference_id) DO NOTHING`,
      [ref, id, JSON.stringify(payload)]))
    .catch(error => console.error(JSON.stringify({ status: 'intake_record_error', reference_id: ref, error: error.message || String(error), automatic_delivery: false })))
    .finally(() => client.end().catch(() => {}));
}

function spawnRecovery() {
  if (!process.env.DATABASE_URL || !fs.existsSync(recoveryPath)) return;
  const child = spawnDetached(recoveryPath, []);
  child.on('error', error => {
    console.error(JSON.stringify({ status: 'recovery_spawn_error', error: error.message || String(error), automatic_delivery: false }));
  });
}

function startPersistence(outputRoot, id, payload) {
  if (!process.env.DATABASE_URL || !fs.existsSync(persistencePath)) {
    console.log(JSON.stringify({ status: 'persistence_not_started', database_url: Boolean(process.env.DATABASE_URL), persistence_path_exists: fs.existsSync(persistencePath), automatic_delivery: false }));
    return;
  }
  const ref = referenceId(payload);
  if (!ref) {
    console.log(JSON.stringify({ status: 'persistence_not_started', reason: 'missing_reference_id', automatic_delivery: false }));
    return;
  }
  recordIntake(id, payload);
  console.log(JSON.stringify({ status: 'persistence_starting', reference_id: ref, event_id: id, output_root: outputRoot, automatic_delivery: false }));
  const child = spawnDetached(persistencePath, [
    '--output-root', outputRoot,
    '--reference-id', ref,
    '--event-id', id,
  ], ['ignore', 'inherit', 'inherit']);
  child.on('error', error => {
    console.error(JSON.stringify({ status: 'persistence_spawn_error', reference_id: ref, error: error.message || String(error), automatic_delivery: false }));
  });
}

function startInstantFinalize(outputRoot, payload, token, id) {
  const ref = referenceId(payload);
  if (!ref || !REPORT_TOKEN_RE.test(String(token || '')) || !fs.existsSync(instantFinalizePath)) return;
  console.log(JSON.stringify({ status: 'instant_report_starting', reference_id: ref, automatic_delivery: false }));
  try {
    writeInstantStatus(outputRoot, token, { status: 'pending', started_at: Date.now() });
  } catch (error) {
    console.error(JSON.stringify({ status: 'instant_status_write_error', error: error.message || String(error), automatic_delivery: false }));
  }
  const child = spawnDetached(instantFinalizePath, [outputRoot, ref, token], ['ignore', 'inherit', 'inherit']);
  child.on('exit', code => {
    if (code === 0) {
      // A successful finalizer still needs a persisted job for report access.
      // Do not mark the token ready before persistence actually succeeds, and
      // never create approval.json or enable automatic delivery here.
      console.log(JSON.stringify({ status: 'instant_finalize_exit', reference_id: ref, exit_code: code, automatic_delivery: false }));
      if (fs.existsSync(path.join(outputRoot, ref, 'job_manifest.json'))) {
        startPersistence(outputRoot, id, payload);
      } else {
        console.error(JSON.stringify({ status: 'instant_manifest_missing_on_success', reference_id: ref, automatic_delivery: false }));
        try {
          writeInstantStatus(outputRoot, token, { status: 'failed', finished_at: Date.now() });
        } catch (error) {
          console.error(JSON.stringify({ status: 'instant_status_write_error', error: error.message || String(error), automatic_delivery: false }));
        }
      }
      return;
    }
    console.error(JSON.stringify({ status: 'instant_finalize_exit', reference_id: ref, exit_code: code, automatic_delivery: false }));
    let manifest = null;
    try { manifest = JSON.parse(fs.readFileSync(path.join(outputRoot, ref, 'job_manifest.json'), 'utf8')); } catch {}
    const reviewRequired = manifest?.status === 'review_required';
    const humanReview = manifest?.human_review;
    try {
      writeInstantStatus(outputRoot, token, {
        status: reviewRequired ? 'review_required' : 'failed',
        finished_at: Date.now(),
        ...(reviewRequired ? {
          missing_inputs: Array.isArray(humanReview?.missing_inputs) ? humanReview.missing_inputs : [],
          review_reasons: Array.isArray(humanReview?.reasons) ? humanReview.reasons : [],
        } : {}),
      });
    } catch (error) {
      console.error(JSON.stringify({ status: 'instant_status_write_error', error: error.message || String(error), automatic_delivery: false }));
    }
    // Preserve a failed/blocked/review_required job for diagnosis. Never approve it.
    if (fs.existsSync(path.join(outputRoot, ref, 'job_manifest.json'))) {
      startPersistence(outputRoot, id, payload);
    } else {
      console.error(JSON.stringify({ status: 'instant_manifest_missing', reference_id: ref, automatic_delivery: false }));
    }
  });
  child.on('error', error => {
    console.error(JSON.stringify({ status: 'instant_report_spawn_error', reference_id: ref, error: error.message || String(error), automatic_delivery: false }));
    try {
      writeInstantStatus(outputRoot, token, { status: 'failed', finished_at: Date.now() });
    } catch {}
  });
}

async function readBody(req, limitBytes) {
  const chunks = [];
  let total = 0;
  for await (const chunk of req) {
    total += chunk.length;
    if (total > limitBytes) {
      const error = new Error('payload_too_large');
      error.statusCode = 413;
      throw error;
    }
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

export function createWebhookServer(options = {}) {
  const queueRoot = path.resolve(options.queueRoot ?? process.env.WORKFLOW_QUEUE_ROOT ?? path.join(projectRoot, 'output', 'webhook_queue'));
  const outputRoot = path.resolve(options.outputRoot ?? process.env.WORKFLOW_OUTPUT_ROOT ?? path.join(projectRoot, 'output', 'jobs'));
  const signingSecret = options.signingSecret ?? process.env.TALLY_SIGNING_SECRET;
  const expectedFormId = options.expectedFormId ?? process.env.TALLY_FORM_ID ?? 'QKyVpY';
  // Light (diagnosis) form: a second Tally form feeding the same pipeline.
  // Unset TALLY_LIGHT_FORM_ID keeps the original single-form behaviour.
  const lightFormId = options.lightFormId ?? process.env.TALLY_LIGHT_FORM_ID ?? null;
  const lightSigningSecret = options.lightSigningSecret ?? process.env.TALLY_SIGNING_SECRET_LIGHT ?? signingSecret;
  const allowUnsigned = options.allowUnsigned ?? process.env.ALLOW_UNSIGNED_WEBHOOKS === 'true';
  const launchWorker = options.launchWorker ?? true;
  const bodyLimit = options.bodyLimit ?? 2 * 1024 * 1024;
  const persistenceConfigured = Boolean(process.env.DATABASE_URL);
  const persistenceRequired = process.env.REQUIRE_PERSISTENCE === 'true';
  const instantEnabled = options.instantEnabled ?? process.env.INSTANT_WEB_REPORT === 'true';
  const instantFieldName = options.instantFieldName ?? process.env.INSTANT_TOKEN_FIELD ?? 'instant_token';
  const tallyPublicUrl = options.tallyPublicUrl ?? process.env.TALLY_PUBLIC_URL ?? 'https://tally.so/r/QKyVpY';

  if (!signingSecret && !allowUnsigned) {
    throw new Error('TALLY_SIGNING_SECRET がありません。署名なしで起動する場合は開発時のみ ALLOW_UNSIGNED_WEBHOOKS=true を設定してください');
  }
  if (persistenceRequired && !persistenceConfigured) {
    throw new Error('REQUIRE_PERSISTENCE=true ですが DATABASE_URL がありません');
  }
  ensureQueue(queueRoot);

  return http.createServer(async (req, res) => {
    const url = new URL(req.url || '/', 'http://localhost');
    if (req.method === 'GET' && url.pathname === '/health') {
      sendJson(res, 200, {
        status: 'ok',
        automatic_delivery: false,
        persistence: persistenceConfigured ? 'configured' : 'ephemeral',
        secret_report_access: persistenceConfigured ? 'configured' : 'unavailable',
        instant_web_report: instantEnabled ? 'enabled' : 'disabled',
      });
      return;
    }

    if (req.method === 'GET' && url.pathname === '/internal/stats') {
      const statsToken = process.env.STATS_TOKEN || null;
      if (!statsToken || !persistenceConfigured) {
        sendJson(res, 404, { error: 'not_found' });
        return;
      }
      const provided = req.headers['x-stats-token'] || url.searchParams.get('token') || '';
      const expected = Buffer.from(statsToken);
      const given = Buffer.from(String(provided));
      if (given.length !== expected.length || !crypto.timingSafeEqual(given, expected)) {
        sendJson(res, 403, { error: 'forbidden' });
        return;
      }
      try {
        const { default: pg } = await import('pg');
        const connectionString = process.env.DATABASE_URL;
        const needsSsl = /sslmode=(require|verify-ca|verify-full)/i.test(connectionString) || /neon\.tech/i.test(connectionString);
        const client = new pg.Client({ connectionString, ssl: needsSsl ? { rejectUnauthorized: false } : undefined });
        await client.connect();
        try {
          const kindExpr = `coalesce(manifest->>'form_kind', case when source_payload->'data'->>'formId' = $1 then 'light' when source_payload->'data'->>'formId' = $2 then 'full' else 'unknown' end)`;
          const monthly = await client.query(
            `select to_char(persisted_at at time zone 'Asia/Tokyo', 'YYYY-MM') as month,
                    ${kindExpr} as form_kind,
                    status,
                    count(*)::int as jobs
               from taishoku_jobs
              group by 1, 2, 3
              order by 1 desc, 2, 3`,
            [lightFormId, expectedFormId],
          );
          const amounts = await client.query(
            `select ${kindExpr} as form_kind,
                    count(*)::int as jobs,
                    count(*) filter (where (evaluation->'employment_insurance'->>'benefit_daily_yen') is not null)::int as ei_amount_shown,
                    count(*) filter (where (evaluation->'sickness_allowance'->'amount'->>'daily_yen') is not null)::int as sho_amount_shown
               from taishoku_jobs
              group by 1
              order by 1`,
            [lightFormId, expectedFormId],
          );
          const partialTopics = await client.query(
            `select manifest->>'topic' as topic,
                    status,
                    count(*)::int as jobs
               from taishoku_jobs
              where coalesce(manifest->>'form_kind', '') = 'partial'
              group by 1, 2
              order by 1, 2`,
          );
          let paidInterest = [];
          try {
            const paid = await client.query(
              `select kind, choice, count(*)::int as clicks
                 from taishoku_paid_interest
                group by 1, 2
                order by 1, 2`,
            );
            paidInterest = paid.rows;
          } catch (_paidError) {
            paidInterest = [];
          }
          sendJson(res, 200, {
            generated_at: new Date().toISOString(),
            monthly: monthly.rows,
            amounts: amounts.rows,
            partial_topics: partialTopics.rows,
            paid_interest: paidInterest,
          });
        } finally {
          await client.end();
        }
      } catch (error) {
        console.error(JSON.stringify({ status: 'stats_error', error: error.message || String(error) }));
        sendJson(res, 500, { error: 'stats_failed' });
      }
      return;
    }


    if (req.method === 'GET' && (url.pathname === '/i/paid-interest' || url.pathname === '/i/paid-choice')) {
      const kindRaw = String(url.searchParams.get('k') || '');
      const kind = kindRaw === 'partial' ? 'partial' : 'light';
      if (url.pathname === '/i/paid-interest') {
        await recordPaidInterest(kind, null);
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        res.end(paidInterestPage(kind));
      } else {
        const choiceRaw = String(url.searchParams.get('c') || '');
        const choice = ['timeline', 'compare', 'docs', 'calendar'].includes(choiceRaw) ? choiceRaw : 'unknown';
        await recordPaidInterest(kind, choice);
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        res.end(paidChoiceDonePage());
      }
      return;
    }

    if (req.method === 'GET' && url.pathname === '/start' && instantEnabled) {
      const token = crypto.randomBytes(32).toString('base64url');
      const target = new URL(tallyPublicUrl);
      target.searchParams.set(instantFieldName, token);
      for (const [key, value] of url.searchParams) {
        if (key === instantFieldName) continue;
        target.searchParams.append(key, value);
      }
      redirect(res, target.toString());
      return;
    }

    if (req.method === 'GET' && url.pathname.startsWith('/status/')) {
      const token = url.pathname.slice('/status/'.length);
      if (!REPORT_TOKEN_RE.test(token)) {
        sendJson(res, 404, { error: 'not_found' });
        return;
      }
      try {
        const report = await resolveReportAccess(token);
        if (report) {
          sendPublicStatus(res, { status: 'ready' });
          return;
        }
        const review = await resolvePendingReview(token);
        if (review?.status === 'review_required') {
          sendPublicStatus(res, { status: 'review_required' });
          return;
        }
        sendPublicStatus(res, { status: 'pending' });
      } catch (error) {
        console.error(JSON.stringify({ status: 'public_report_status_error', error: error.message || String(error), automatic_delivery: false }));
        sendPublicStatus(res, { status: 'pending' });
      }
      return;
    }

    if (req.method === 'GET' && url.pathname.startsWith('/r/')) {
      const token = url.pathname.slice(3);
      if (!REPORT_TOKEN_RE.test(token)) {
        sendJson(res, 404, { error: 'not_found' });
        return;
      }
      try {
        const report = await resolveReportAccess(token);
        if (!report) {
          if (instantEnabled) {
            const durableReview = readInstantStatus(outputRoot, token) ? null : await safeResolvePendingReview(token);
            if (instantReportFailed(outputRoot, token) || durableReview?.status === 'review_required') sendHtml(res, 503, reportUnavailablePage(outputRoot, token, durableReview));
            else sendHtml(res, 202, processingPage());
          } else {
            sendJson(res, 404, { error: 'not_found' });
          }
          return;
        }
        sendPrivateReport(res, report.htmlBytes);
      } catch (error) {
        console.error(JSON.stringify({ status: 'report_access_error', error: error.message || String(error), automatic_delivery: false }));
        if (instantEnabled) {
          const durableReview = readInstantStatus(outputRoot, token) ? null : await safeResolvePendingReview(token);
            if (instantReportFailed(outputRoot, token) || durableReview?.status === 'review_required') sendHtml(res, 503, reportUnavailablePage(outputRoot, token, durableReview));
          else sendHtml(res, 202, processingPage());
        }
        else sendJson(res, 404, { error: 'not_found' });
      }
      return;
    }

    if (url.pathname === '/webhooks/partial') {
      const corsHeaders = {
        'access-control-allow-origin': PARTIAL_CORS_ORIGIN,
        'access-control-allow-methods': 'POST, OPTIONS',
        'access-control-allow-headers': 'content-type',
        vary: 'Origin',
      };
      if (req.method === 'OPTIONS') {
        res.writeHead(204, corsHeaders);
        res.end();
        return;
      }
      if (req.method !== 'POST') {
        sendJson(res, 404, { error: 'not_found' });
        return;
      }
      const sendPartialJson = (status, body) => {
        const encoded = Buffer.from(`${JSON.stringify(body)}\n`, 'utf8');
        res.writeHead(status, {
          'content-type': 'application/json; charset=utf-8',
          'content-length': encoded.length,
          'cache-control': 'no-store',
          ...corsHeaders,
        });
        res.end(encoded);
      };
      try {
        const rawBody = await readBody(req, bodyLimit);
        let request;
        try {
          request = JSON.parse(rawBody.toString('utf8'));
        } catch {
          sendPartialJson(400, { error: 'invalid_json' });
          return;
        }
        const token = String(request?.token || '');
        if (!REPORT_TOKEN_RE.test(token)) {
          sendPartialJson(400, { error: 'invalid_token' });
          return;
        }
        const built = buildPartialPayload({ token, topic: String(request?.topic || ''), answers: request?.answers });
        if (built.error) {
          sendPartialJson(400, { error: built.error });
          return;
        }
        const payload = built.payload;
        const id = eventId(payload, rawBody);
        const afterAccept = () => {
          recordIntake(id, payload);
          if (instantEnabled) startInstantFinalize(outputRoot, payload, token, id);
          else startPersistence(outputRoot, id, payload);
        };
        if (eventExists(queueRoot, id)) {
          sendPartialJson(200, { status: 'duplicate', event_id: id, automatic_delivery: false });
          afterAccept();
          return;
        }
        try {
          enqueue(queueRoot, id, payload);
        } catch (error) {
          if (error.code === 'EEXIST') {
            sendPartialJson(200, { status: 'duplicate', event_id: id, automatic_delivery: false });
            afterAccept();
            return;
          }
          throw error;
        }
        sendPartialJson(202, { status: 'accepted', event_id: id, automatic_delivery: false });
        if (launchWorker) startWorker(queueRoot, outputRoot);
        afterAccept();
      } catch (error) {
        sendPartialJson(error.statusCode || 500, { error: error.message || 'internal_error' });
      }
      return;
    }

    if (req.method !== 'POST' || url.pathname !== '/webhooks/tally') {
      sendJson(res, 404, { error: 'not_found' });
      return;
    }

    try {
      const rawBody = await readBody(req, bodyLimit);
      let payload;
      try {
        payload = JSON.parse(rawBody.toString('utf8'));
      } catch {
        sendJson(res, 400, { error: 'invalid_json' });
        return;
      }

      if (!allowUnsigned) {
        const received = req.headers['tally-signature'];
        const secretForForm = (lightFormId && payload?.data?.formId === lightFormId) ? lightSigningSecret : signingSecret;
        if (!signatureMatches(payload, Array.isArray(received) ? received[0] : received, secretForForm)) {
          sendJson(res, 401, { error: 'invalid_signature' });
          return;
        }
      }
      if (payload?.eventType !== 'FORM_RESPONSE') {
        sendJson(res, 202, { status: 'ignored', reason: 'unsupported_event_type' });
        return;
      }
      if (payload?.data?.formId !== expectedFormId && !(lightFormId && payload?.data?.formId === lightFormId)) {
        sendJson(res, 202, { status: 'ignored', reason: 'unexpected_form' });
        return;
      }

      const id = eventId(payload, rawBody);
      const instantToken = instantEnabled ? extractInstantToken(payload, instantFieldName) : null;
      if (eventExists(queueRoot, id)) {
        sendJson(res, 200, { status: 'duplicate', event_id: id, automatic_delivery: false });
        if (instantToken) startInstantFinalize(outputRoot, payload, instantToken, id);
        else startPersistence(outputRoot, id, payload);
        return;
      }
      try {
        enqueue(queueRoot, id, payload);
      } catch (error) {
        if (error.code === 'EEXIST') {
          sendJson(res, 200, { status: 'duplicate', event_id: id, automatic_delivery: false });
          startPersistence(outputRoot, id, payload);
          if (instantToken) startInstantFinalize(outputRoot, payload, instantToken, id);
          return;
        }
        throw error;
      }

      sendJson(res, 202, { status: 'accepted', event_id: id, automatic_delivery: false });
      if (launchWorker) startWorker(queueRoot, outputRoot);
      if (instantToken) startInstantFinalize(outputRoot, payload, instantToken, id);
      else startPersistence(outputRoot, id, payload);
    } catch (error) {
      sendJson(res, error.statusCode || 500, { error: error.message || 'internal_error' });
    }
  });
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const port = Number(process.env.PORT || 3000);
    const host = process.env.HOST || '0.0.0.0';
    const queueRoot = path.resolve(process.env.WORKFLOW_QUEUE_ROOT ?? path.join(projectRoot, 'output', 'webhook_queue'));
    const outputRoot = path.resolve(process.env.WORKFLOW_OUTPUT_ROOT ?? path.join(projectRoot, 'output', 'jobs'));
    const server = createWebhookServer({ queueRoot, outputRoot });
    server.listen(port, host, () => {
      console.log(JSON.stringify({
        status: 'listening',
        host,
        port,
        endpoint: '/webhooks/tally',
        automatic_delivery: false,
        persistence: process.env.DATABASE_URL ? 'configured' : 'ephemeral',
        secret_report_access: process.env.DATABASE_URL ? 'configured' : 'unavailable',
        instant_web_report: process.env.INSTANT_WEB_REPORT === 'true' ? 'enabled' : 'disabled',
      }));
      startWorker(queueRoot, outputRoot);
      spawnRecovery();
      setInterval(spawnRecovery, 10 * 60 * 1000).unref();
    });
  } catch (error) {
    console.error(error.message || String(error));
    process.exit(1);
  }
}
