"""Fix the additional-benefits section: the employment allowance was abolished.

Verification on 2026-12-20 against official sources found that 就業手当 was
abolished on 2025-04-01 (Reiwa 6 employment insurance reform). The current
Hello Work page for employment promotion benefits lists only 再就職手当,
就業促進定着手当 and 常用就職支度手当, plus 移転費 and 広域求職活動費.
This patch removes 就業手当 from the section added the same day and adds the
official source links for the sickness allowance, the promotion benefits,
and the housing security benefit.
Sources (checked 2026-12-20): Hello Work Internet Service pages on basic
allowance (sickness allowance) and employment promotion benefits; MHLW
housing security benefit page.
"""
from pathlib import Path
import sys

root = Path(sys.argv[1])


def replace(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f'abolished-allowance fix anchor mismatch: {old[:60]}')
    return text.replace(old, new, 1)


p = root / 'report_template_v0.1' / 'report_template.html'
s = p.read_text(encoding='utf-8')
s = replace(
    s,
    '▶ 傷病手当（雇用保険）・就業手当・移転費',
    '▶ 傷病手当（雇用保険）・移転費・就業促進定着手当',
)
s = replace(
    s,
    '<p><strong>就業手当・移転費・広域求職活動費</strong><br>失業手当の残りの日数が一定以上ある人がパートなどの仕事に就いた日には就業手当が、ハローワークの紹介で遠くへ就職するときには移転費や広域求職活動費が出ることがあります。就職する前に申請が必要なものがあるので、先にハローワークで確かめてください。</p>',
    '<p><strong>移転費・広域求職活動費・就業促進定着手当</strong><br>ハローワークの紹介で遠くへ就職するときの移転費や、遠くの会社へ面接に行くときの広域求職活動費が出ることがあります。再就職手当を受けた人が、同じ会社で6か月以上働いて賃金が下がったときは、就業促進定着手当が出ることもあります。就職する前に申請が必要なものがあるので、先にハローワークで確かめてください。</p>',
)
p.write_text(s, encoding='utf-8')

p = root / 'report_template_v0.1' / 'render_report.py'
s = p.read_text(encoding='utf-8')
old = "    ('厚生労働省｜求職者支援制度のご案内', 'https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/koyou_roudou/koyou/kyushokusha_shien/index.html'),"
new = old + "\n    ('ハローワークインターネットサービス｜基本手当について（傷病手当を含む）', 'https://www.hellowork.mhlw.go.jp/insurance/insurance_basicbenefit.html'),\n    ('ハローワークインターネットサービス｜就職促進給付', 'https://www.hellowork.mhlw.go.jp/insurance/insurance_stepup.html'),\n    ('厚生労働省｜住居確保給付金', 'https://corona-support.mhlw.go.jp/jukyokakuhokyufukin/index.html'),"
s = replace(s, old, new)
p.write_text(s, encoding='utf-8')

print('abolished allowance removed; official sources added')
