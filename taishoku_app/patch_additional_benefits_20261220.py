"""Add guidance for benefits and support not covered by the report (2026-12-20).

Coverage audit on 2026-12-20 confirmed these were absent from the production
report: education and training benefits, the employment-insurance sickness
allowance, employment promotion payments (work allowance, moving expenses,
wide-area job-search expenses), job-seeker support training, the housing
security benefit, retirement allowance confirmation, and childcare / family
care leave benefits. This patch adds one guidance-only section naming each
scheme, who it is for, and where to confirm. It calculates nothing and does
not change evaluation, approval, or report access.
Sources (checked 2026-12-20): MHLW education and training benefits page
(general training: 20% of cost, cap 100,000 yen, insurance period 3 years or
1 year for the first claim, within 1 year after leaving), MHLW job-seeker
support page (100,000 yen per month while training, income conditions).
"""
from pathlib import Path
import sys

root = Path(sys.argv[1])


def replace(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f'additional-benefits patch anchor mismatch: {old[:60]}')
    return text.replace(old, new, 1)


SECTION = """
  <section class="report-page">
    <div class="section-kicker">追加</div>
    <h2>当てはまる人だけの給付・支援</h2>
    <p>ここからは、条件に当てはまる人だけが対象の制度です。このレポートでは金額の計算はしません。心当たりがあれば、期限が来る前に窓口で確かめてください。</p>
    <details><summary>▶ 教育訓練給付金・求職者支援訓練（学び直しと訓練）</summary><div class="detail-body compact-list">
      <p><strong>教育訓練給付金</strong><br>雇用保険の加入期間が一定以上ある人が、厚生労働大臣の指定講座を受けて修了すると、払った費用の一部が戻ります（一般の講座は費用の20%、上限10万円）。退職した後も、原則1年以内なら対象です。申し込む前に、ハローワークで「自分が対象になるか」を確かめてください。</p>
      <p><strong>求職者支援訓練と職業訓練受講給付金</strong><br>失業手当を受けられない人は、無料の職業訓練を受けられます。収入などの条件を満たすと、訓練を受けている間、月10万円の給付金が出ることもあります。ハローワークで「求職者支援制度を使いたい」と伝えてください。</p>
    </div></details>
    <details><summary>▶ 傷病手当（雇用保険）・就業手当・移転費</summary><div class="detail-body compact-list">
      <p><strong>傷病手当（雇用保険）</strong><br>失業手当の手続きをした後に、病気やケガで15日以上働けない期間は、失業手当の代わりに傷病手当が出ることがあります。健康保険の傷病手当金とは別の制度です。ハローワークで相談してください。</p>
      <p><strong>就業手当・移転費・広域求職活動費</strong><br>失業手当の残りの日数が一定以上ある人がパートなどの仕事に就いた日には就業手当が、ハローワークの紹介で遠くへ就職するときには移転費や広域求職活動費が出ることがあります。就職する前に申請が必要なものがあるので、先にハローワークで確かめてください。</p>
    </div></details>
    <details><summary>▶ 住居確保給付金（家賃の支援）</summary><div class="detail-body compact-list">
      <p><strong>住居確保給付金</strong><br>離職や収入の減少で家賃が払えなくなる恐れがあるとき、家賃にあたる額を一定期間（原則3か月）支給する制度です。離職後2年以内などの条件があります。住んでいる市区町村の自立相談支援機関（生活の相談窓口）へ、滞納する前に相談してください。</p>
    </div></details>
    <details><summary>▶ 退職金・育児や介護の休業給付</summary><div class="detail-body compact-list">
      <p><strong>退職金</strong><br>会社に退職金の制度があるかどうかで変わります。人事へ「退職金はありますか。ある場合は、見込み額と支払う日を教えてください」と聞いてください。制度がない会社もあります。</p>
      <p><strong>育児休業給付金・介護休業給付金</strong><br>退職の前後に育児休業や介護休業を取っていた人は、休業中の給付金の扱いが変わることがあります。退職を決める前に、ハローワークと会社の人事の両方で確かめてください。退職する予定だと、給付の対象外になる場合があります。</p>
    </div></details>
  </section>
"""

p = root / 'report_template_v0.1' / 'report_template.html'
s = p.read_text(encoding='utf-8')
anchor = """  <section class="report-page">
    <div class="section-kicker">確認</div>"""
s = replace(s, anchor, SECTION + "\n" + anchor)
p.write_text(s, encoding='utf-8')

p = root / 'report_template_v0.1' / 'render_report.py'
s = p.read_text(encoding='utf-8')
old = "    ('ハローワークインターネットサービス｜雇用保険Q&A', 'https://www.hellowork.mhlw.go.jp/help/question05.html'),"
new = old + "\n    ('厚生労働省｜教育訓練給付金', 'https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/koyou_roudou/jinzaikaihatsu/kyouiku.html'),\n    ('厚生労働省｜求職者支援制度のご案内', 'https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/koyou_roudou/koyou/kyushokusha_shien/index.html'),"
s = replace(s, old, new)
p.write_text(s, encoding='utf-8')

print('additional benefits guidance added; evaluation and access controls unchanged')
