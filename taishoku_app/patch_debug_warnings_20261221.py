# Temporary diagnostic: log adapter warnings so the review gate cause is visible in Render logs.
import sys
from pathlib import Path

root = Path(sys.argv[1])
path = root / 'workflow_pipeline_v0.1' / 'process_tally_submission.mjs'
text = path.read_text(encoding='utf-8')
old = "const reviewRequired = Boolean(adapterWarnings.length);"
count = text.count(old)
if count != 1:
    raise SystemExit(f'unexpected anchor count: {count}')
new = old + "\n  console.log('ADAPTER_WARNINGS', JSON.stringify(adapterWarnings));"
path.write_text(text.replace(old, new, 1), encoding='utf-8')
print('debug warnings patch applied')
