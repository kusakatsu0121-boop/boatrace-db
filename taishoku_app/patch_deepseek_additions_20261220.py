"""Add three verified cautions from the expanded multi-AI defect hunt.

DeepSeek's review (2026-12-20) raised three omissions; each was checked
against official sources before being written in:
- Sickness allowance continuation stops once the unemployment basic
  allowance starts (payment adjustment rule).
- No sickness allowance is paid for an illness or injury that newly
  occurs while on voluntary continuation insurance (Kenpo association /
  Tokyo guidance).
- The benefit-period extension does not exist for the elderly job-seeker
  benefit (a lump sum for age 65+), so the extension advice needs the
  qualifier.
Other claims from the same round (Gemini: continuation period changed to
a total of 1 year / restriction exception at 3 times; Mistral: 2-month
restriction) were checked against MHLW and the Kenpo association and
were wrong, so the existing text was left unchanged.
Calculations, evaluation, approval and access controls are unchanged.
"""
from pathlib import Path
import sys

root = Path(sys.argv[1])


def replace(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f'deepseek-additions anchor mismatch ({text.count(old)}): {old[:60]}')
    return text.replace(old, new)


p = root / 'report_template_v0.1' / 'render_report.py'
s = p.read_text(encoding='utf-8')
s = replace(
    s,
    '継続給付の確認先は退職前に本人として加入していた健康保険です。</p></div>',
    '継続給付の確認先は退職前に本人として加入していた健康保険です。失業手当（基本手当）を受け始めると、継続給付は止まります。</p></div>',
)
s = replace(
    s,
    "'退職後も働けない状態が30日以上続く場合は、雇用保険の受給期間延長も確認します。受給期間延長は、受け取れる期間を延ばすもので、給付の日数が増える制度ではありません。'",
    "'退職後も働けない状態が30日以上続く場合は、雇用保険の受給期間延長も確認します。受給期間延長は、受け取れる期間を延ばすもので、給付の日数が増える制度ではありません。65歳以上で高年齢求職者給付金の対象になる場合は、受給期間を延ばす制度はありません。'",
)
p.write_text(s, encoding='utf-8')

p = root / 'report_template_v0.1' / 'report_template.html'
s = p.read_text(encoding='utf-8')
s = replace(
    s,
    '<article><h3>任意継続</h3><p>退職前の加入先が協会けんぽなら協会けんぽ、健康保険組合ならその組合へ「任意継続の期限と保険料を確認したい」と伝えてください。</p></article>',
    '<article><h3>任意継続</h3><p>退職前の加入先が協会けんぽなら協会けんぽ、健康保険組合ならその組合へ「任意継続の期限と保険料を確認したい」と伝えてください。任意継続の期間中に新しく起きた病気やケガでは、傷病手当金は出ません。</p></article>',
)
p.write_text(s, encoding='utf-8')

print('deepseek verified additions applied; evaluation and access controls unchanged')
