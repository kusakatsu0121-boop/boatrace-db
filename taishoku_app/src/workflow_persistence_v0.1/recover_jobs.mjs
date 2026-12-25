import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import pg from 'pg';
import { finalizeInstantReport } from '../workflow_pipeline_v0.1/instant_finalize.mjs';

const { Client } = pg;
const here = path.dirname(fileURLToPath(import.meta.url));
const projectRoot = path.resolve(here, '..');
const queueRoot = path.resolve(process.env.WORKFLOW_QUEUE_ROOT || path.join(projectRoot, 'output', 'webhook_queue'));
const outputRoot = path.resolve(process.env.WORKFLOW_OUTPUT_ROOT || path.join(projectRoot, 'output', 'jobs'));
const workerPath = path.join(projectRoot, 'workflow_webhook_v0.1', 'queue_worker.mjs');
const persistencePath = path.join(here, 'persist_job.mjs');
const restorePath = path.join(here, 'restore_job.mjs');
const instantFinalizePath = path.join(projectRoot, 'workflow_pipeline_v0.1', 'instant_finalize.mjs');
const TOKEN_RE = /^[A-Za-z0-9_-]{43}$/;
const INSTANT_FIELD = process.env.INSTANT_TOKEN_FIELD || 'instant_token';

function log(entry) {
  console.log(JSON.stringify({ recovery: true, ...entry }));
}

function makeClient() {
  const connectionString = process.env.DATABASE_URL;
  if (!connectionString) throw new Error('DATABASE_URL is not configured');
  const needsSsl = /sslmode=(require|verify-ca|verify-full)/i.test(connectionString) || /neon\.tech/i.test(connectionString);
  return new Client({
    connectionString,
    ssl: needsSsl ? { rejectUnauthorized: false } : undefined,
  });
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
    if (TOKEN_RE.test(token)) return token;
  }
  const hiddenCollections = [payload?.data?.hiddenFields, payload?.data?.hidden_fields];
  for (const collection of hiddenCollections) {
    if (!Array.isArray(collection)) continue;
    for (const item of collection) {
      if (String(item?.name ?? item?.key ?? item?.label ?? '') !== fieldName) continue;
      const token = scalar(item?.value ?? item?.answer).trim();
      if (TOKEN_RE.test(token)) return token;
    }
  }
  const fields = Array.isArray(payload?.data?.fields) ? payload.data.fields : [];
  for (const field of fields) {
    const names = [field?.name, field?.label, field?.key].map(v => String(v ?? ''));
    if (!names.includes(fieldName)) continue;
    const token = scalar(field?.value ?? field?.answer).trim();
    if (TOKEN_RE.test(token)) return token;
  }
  return null;
}

function spawnDetached(scriptPath, args) {
  const child = spawn(process.execPath, [scriptPath, ...args], {
    cwd: projectRoot,
    detached: true,
    stdio: ['ignore', 'inherit', 'inherit'],
    env: process.env,
  });
  child.on('error', error => log({ action: 'spawn_error', script: path.basename(scriptPath), error: error.message || String(error) }));
  child.unref();
  return child;
}

function runAndWait(scriptPath, args) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [scriptPath, ...args], {
      cwd: projectRoot,
      stdio: ['ignore', 'inherit', 'inherit'],
      env: process.env,
    });
    child.on('error', reject);
    child.on('exit', code => (code === 0 ? resolve() : reject(new Error(`exit_${code}`))));
  });
}

function queueFileExists(id) {
  return ['pending', 'processing', 'processed', 'failed'].some(name =>
    fs.existsSync(path.join(queueRoot, name, `${id}.json`)));
}

// Jobs that were recorded at intake (status 'received') but never made it
// through the pipeline (worker/persistence/finalize are detached children and
// die with the instance). Re-enqueue them from the stored source payload.
async function sweepReceived(client) {
  const { rows } = await client.query(
    `SELECT reference_id, event_id, source_payload
       FROM taishoku_jobs
      WHERE status IN ('received', 'requeued')
        AND persisted_at < NOW() - INTERVAL '3 minutes'
        AND persisted_at > NOW() - INTERVAL '7 days'
      ORDER BY persisted_at ASC
      LIMIT 20`);
  for (const row of rows) {
    try {
      const id = row.event_id;
      const payload = row.source_payload;
      if (!id || !payload) {
        log({ action: 'skip_received', reference_id: row.reference_id, reason: 'missing_event_or_payload' });
        continue;
      }
      if (queueFileExists(id)) continue;
      for (const name of ['pending', 'processing', 'processed', 'failed', 'logs']) {
        fs.mkdirSync(path.join(queueRoot, name), { recursive: true });
      }
      fs.writeFileSync(path.join(queueRoot, 'pending', `${id}.json`), `${JSON.stringify(payload, null, 2)}\n`, { encoding: 'utf8', flag: 'wx' });
      await client.query(
        `UPDATE taishoku_jobs SET status = 'requeued', updated_at = NOW() WHERE reference_id = $1`,
        [row.reference_id]);
      spawnDetached(workerPath, ['--queue-root', queueRoot, '--output-root', outputRoot]);
      spawnDetached(persistencePath, ['--output-root', outputRoot, '--reference-id', row.reference_id, '--event-id', id]);
      const token = extractInstantToken(payload, INSTANT_FIELD);
      if (token) {
        spawnDetached(instantFinalizePath, [outputRoot, row.reference_id, token]);
      }
      log({ action: 'requeued', reference_id: row.reference_id, event_id: id, instant: Boolean(token) });
    } catch (error) {
      log({ action: 'requeue_error', reference_id: row.reference_id, error: error.message || String(error) });
    }
  }
}

// Instant jobs that reached 'ready_for_manual_delivery' and were persisted,
// but whose finalize step never completed (no report access row). Restore the
// job files from the persisted artifacts and finish the approval so the
// submitter's result URL starts working.
async function sweepReady(client) {
  let rows;
  try {
    const result = await client.query(
      `SELECT j.reference_id, j.source_payload
         FROM taishoku_jobs j
        WHERE j.status = 'ready_for_manual_delivery'
          AND j.updated_at < NOW() - INTERVAL '10 minutes'
          AND NOT EXISTS (
            SELECT 1 FROM taishoku_report_access a
             WHERE a.reference_id = j.reference_id AND a.revoked_at IS NULL
          )
        ORDER BY j.updated_at ASC
        LIMIT 20`);
    rows = result.rows;
  } catch (error) {
    log({ action: 'sweep_ready_unavailable', error: error.message || String(error) });
    return;
  }
  for (const row of rows) {
    try {
      const token = extractInstantToken(row.source_payload, INSTANT_FIELD);
      if (!token) {
        log({ action: 'skip_ready', reference_id: row.reference_id, reason: 'no_instant_token' });
        continue;
      }
      const jobDir = path.join(outputRoot, row.reference_id);
      const manifestOk = fs.existsSync(path.join(jobDir, 'job_manifest.json'));
      const previewOk = fs.existsSync(path.join(jobDir, 'report_preview.html'));
      if (!manifestOk || !previewOk) {
        await runAndWait(restorePath, ['--output-root', outputRoot, '--reference-id', row.reference_id]);
      }
      const result = await finalizeInstantReport({
        outputRoot,
        referenceId: row.reference_id,
        token,
        timeoutMs: 60000,
      });
      log({ action: 'finalized_ready', reference_id: row.reference_id, result: result.status });
    } catch (error) {
      log({ action: 'finalize_error', reference_id: row.reference_id, error: error.message || String(error) });
    }
  }
}

async function main() {
  if (!process.env.DATABASE_URL) {
    log({ action: 'skipped', reason: 'database_not_configured' });
    return;
  }
  const client = makeClient();
  await client.connect();
  try {
    await sweepReceived(client);
    await sweepReady(client);
  } finally {
    await client.end().catch(() => {});
  }
  log({ action: 'done' });
}

main().catch(error => {
  log({ action: 'fatal', error: error.message || String(error) });
  process.exit(1);
});
