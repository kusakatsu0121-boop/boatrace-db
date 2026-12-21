# Mobile readability for the report (2026-12-21, owner feedback):
# bigger base text, clearer "what to do first" roadmap, plainer lead.
import sys
from pathlib import Path

root = Path(sys.argv[1])
changed = []

def patch(rel, old, new):
    path = root / rel
    text = path.read_text(encoding='utf-8')
    count = text.count(old)
    if count != 1:
        raise SystemExit(f'{rel}: anchor count {count} for {old[:40]!r}')
    path.write_text(text.replace(old, new, 1), encoding='utf-8')
    changed.append(rel)

CSS = 'report_template_v0.1/report.css'
patch(CSS,
  'body { margin: 0; color: var(--ink); background: #eef2f5; font-family: -apple-system, BlinkMacSystemFont, "Hiragino Sans", "Yu Gothic", "Noto Sans JP", sans-serif; line-height: 1.65; }',
  'body { margin: 0; color: var(--ink); background: #eef2f5; font-family: -apple-system, BlinkMacSystemFont, "Hiragino Sans", "Yu Gothic", "Noto Sans JP", sans-serif; font-size: 16.5px; line-height: 1.8; }')
patch(CSS,
  '.roadmap-action { color: var(--ink); font-weight: 700; line-height: 1.5; }',
  '.roadmap-action { color: var(--ink); font-weight: 700; font-size: 17.5px; line-height: 1.55; }')
patch(CSS,
  '.roadmap-more { margin: 8px 0 0 54px; color: var(--muted); font-size: 12px; }',
  '.roadmap-more { margin: 8px 0 0 54px; color: var(--muted); font-size: 14px; }')
patch(CSS,
  '.task-meta-grid span { display: block; color: var(--muted); font-size: 11px; }',
  '.task-meta-grid span { display: block; color: var(--muted); font-size: 12.5px; }')
patch(CSS,
  '.task-meta-grid strong { display: block; margin-top: 2px; color: var(--navy); font-size: 13px; }',
  '.task-meta-grid strong { display: block; margin-top: 2px; color: var(--navy); font-size: 15px; }')
patch(CSS,
  '.overview-context { margin: 12px 0 0; color: var(--muted); font-size: 12px; }',
  '.overview-context { margin: 12px 0 0; color: var(--muted); font-size: 13.5px; }')
patch(CSS,
  '.sources { margin: 0; padding-left: 20px; color: var(--muted); font-size: 11px; overflow-wrap: anywhere; }',
  '.sources { margin: 0; padding-left: 20px; color: var(--muted); font-size: 12.5px; overflow-wrap: anywhere; }')
patch(CSS,
  '.footer-meta { margin-top: 26px; color: var(--muted); font-size: 11px; }',
  '.footer-meta { margin-top: 26px; color: var(--muted); font-size: 12.5px; }')
patch(CSS,
  '  .total-card .amount { font-size: 30px; }',
  '  .total-card .amount { font-size: 30px; }\n  .roadmap-step { padding: 14px 10px; border: 1px solid var(--line); border-radius: 12px; background: #fbfcfd; margin-bottom: 10px; }\n  .task-detail { padding: 16px 14px; }')

HTML = 'report_template_v0.1/report_template.html'
patch(HTML,
  '<p class="lead">最初に全体の流れを見て、そのあと必要なところを詳しく確認できます。</p>',
  '<p class="lead">まず「まずやること」だけ見れば大丈夫です。詳しい内容は、その下にあります。</p>')
patch(HTML,
  '<h2 class="roadmap-heading">確認する順番</h2>',
  '<h2 class="roadmap-heading">まずやること（この順番で）</h2>')
patch(HTML,
  '<h2>確認する順番を詳しく見る</h2>',
  '<h2>やることの詳しい内容</h2>')

print('report mobile patch applied:', ', '.join(changed))
