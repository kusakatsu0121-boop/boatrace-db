# Report readability round 2 (2026-12-22): darker secondary text for contrast.
import sys
from pathlib import Path

root = Path(sys.argv[1])
CSS = 'report_template_v0.1/report.css'
path = root / CSS
text = path.read_text(encoding='utf-8')

def rep(old, new):
    global text
    count = text.count(old)
    if count != 1:
        raise SystemExit(f'{CSS}: anchor count {count} for {old[:40]!r}')
    text = text.replace(old, new, 1)

rep('--muted: #66717f;', '--muted: #49545f;')
rep('.section-lead { margin: -8px 0 22px; color: var(--muted); }',
    '.section-lead { margin: -8px 0 22px; color: #43505d; font-size: 16px; }')
path.write_text(text, encoding='utf-8')
print('report contrast patch applied')
