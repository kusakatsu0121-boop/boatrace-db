"""Apply the still-missing concrete guidance from PR #222 (2026-10-04).

Most of PR #222's readability patch was superseded by the merged readability
passes in PR #226-#228 (first-view shortening, section order, clickable and
deduplicated source links). What never reached production is the concrete
"what to say at the window" guidance for national health insurance, company
DC / iDeCo, residence tax, and the Japan Pension Service link. This patch
adds only those four items, re-anchored to the current template text.
Evaluation, calculations, approval and access controls are unchanged.
"""
from pathlib import Path
import sys

root = Path(sys.argv[1])
p = root / 'report_template_v0.1' / 'report_template.html'
s = p.read_text(encoding='utf-8')


def replace(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f'reader-guidance remnants anchor mismatch: {old[:60]}')
    return text.replace(old, new, 1)


# National health insurance: name the window, the words to say, and the fallback.
s = replace(
    s,
    '市区町村で手続します。保険料は自治体や前年の所得などで変わります。',
    '住んでいる市区町村の国民健康保険窓口で「退職したので、加入手続きと保険料を教えてください」と伝えてください。'
    '出向く前に、自治体の公式サイトで「国民健康保険・加入・必要書類」を見てください。'
    '書類がない場合は、窓口へ「代わりに使える書類はありますか」と聞いてください。',
)

# Company DC / iDeCo: name who to ask and what to ask.
s = replace(
    s,
    '加入していた場合は、退職後に資産を移す手続きが必要か確認してください。',
    '加入していた場合は、会社の人事へ「企業型DCの移換先、期限、問い合わせ先を教えてください」と伝えてください。'
    'iDeCoの手続きは、契約している金融機関へ聞いてください。',
)

# Residence tax: name who to ask and what to ask.
s = replace(
    s,
    '会社の案内や届いた納付書を確認してください。',
    '会社の給与担当へ「退職後の住民税は、給与から引かれますか。納付書で払いますか」と聞いてください。'
    '納付書の内容が不明なら、発行した市区町村の住民税担当へ相談してください。',
)

# Pension: link the official Japan Pension Service procedure page.
s = replace(
    s,
    '<p>{{pension_note}}</p>',
    '<p>{{pension_note}}</p>'
    '<p><a href="https://www.nenkin.go.jp/service/kokunen/kanyu/20140710-03.html" '
    'target="_blank" rel="noopener noreferrer">日本年金機構：退職後の手続き・必要書類</a></p>',
)

p.write_text(s, encoding='utf-8')
print('reader guidance remnants applied; evaluation and security unchanged')
