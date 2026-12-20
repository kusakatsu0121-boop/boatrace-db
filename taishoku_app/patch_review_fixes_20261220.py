"""Apply the fixes from the two-AI defect hunt on 2026-12-20.

Claude (review role) and ChatGPT (independent second review) checked the
full report text. Agreed and verified fixes applied here:
- Education/training benefits: insurance period (3 years, 1 year for the
  first claim), the 1-year window counts to the course start date, the
  extension for illness/childbirth etc., and the application deadline of
  1 month after completion (MHLW official page).
- Job-seeker support benefit: main conditions (own income 80,000/month,
  household income 300,000/month, household assets 3,000,000) and the note
  that training can be free while the benefit may not be paid (MHLW).
- Employment-insurance sickness allowance: 14 days or less stays on the
  basic allowance; it cannot be used while receiving the health-insurance
  sickness allowance (Employment Insurance Act art. 37(8)).
- Moving expenses: only when the job requires changing address.
- Employment promotion retention allowance: 6+ months as an insured
  person with the same employer, with a cap.
- Housing security benefit: cap at the public assistance housing amount,
  income/asset conditions, job-seeking requirement, max 9 months (MHLW).
- Childcare/family-care leave benefits: excluded when retirement is
  planned from the start of the leave; if retirement is decided later,
  payment can continue until the retirement date.
- Benefit restriction: add the gross-misconduct dismissal case (3 months).
- Sickness allowance (health insurance) and basic allowance cannot be
  received for the same period - remove the misleading "full amount"
  wording.
- Continuation conditions after retirement: add "receiving, or eligible
  to receive, the sickness allowance at the time of losing qualification".
- Benefit-period extension: state it extends the period, not the days.
- National pension: payment deferral is for under-50s; add the special
  exemption for people who left their job.
- Replace over-assertive "it will be fine" phrasing with plain wording.
- Fix a duplicated word introduced by the 2026-12-20 guidance patch.
Calculations, evaluation, approval and access controls are unchanged.
"""
from pathlib import Path
import sys

root = Path(sys.argv[1])


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise SystemExit(f'review-fix anchor mismatch ({text.count(old)}!={count}): {old[:60]}')
    return text.replace(old, new)


# ---------- report_template.html ----------
p = root / 'report_template_v0.1' / 'report_template.html'
s = p.read_text(encoding='utf-8')

s = replace(s, '住んでいる住んでいる市区町村', '住んでいる市区町村')

s = replace(
    s,
    '市区町村の国民年金窓口か年金事務所で「退職して保険料の支払いが難しいので、免除や納付猶予を相談したい」と伝えてください。</p>',
    '市区町村の国民年金窓口か年金事務所で「退職して保険料の支払いが難しいので、免除や納付猶予を相談したい」と伝えてください。</p>'
    '<p>納付猶予は50歳未満の制度です。退職した人には、離職を理由にした特例免除もあります。離職票などを持っていくと、確認が早くなります。</p>',
)

s = replace(
    s,
    '<p><strong>教育訓練給付金</strong><br>雇用保険の加入期間が一定以上ある人が、厚生労働大臣の指定講座を受けて修了すると、払った費用の一部が戻ります（一般の講座は費用の20%、上限10万円）。退職した後も、原則1年以内なら対象です。申し込む前に、ハローワークで「自分が対象になるか」を確かめてください。</p>',
    '<p><strong>教育訓練給付金</strong><br>雇用保険の加入期間が原則3年以上（初めて受ける人は1年以上）ある人が、厚生労働大臣の指定講座を受けて修了すると、払った費用の一部が戻ります（一般の講座は費用の20%、上限10万円）。退職した人は、離職日の翌日から1年以内に受講を始めれば対象です。病気や出産などで受講できない期間があった人は、対象の期間を延長できる場合があります。申請は、修了日の翌日から1か月以内にハローワークへ出してください。</p>',
)

s = replace(
    s,
    '<p><strong>求職者支援訓練と職業訓練受講給付金</strong><br>失業手当を受けられない人は、無料の職業訓練を受けられます。収入などの条件を満たすと、訓練を受けている間、月10万円の給付金が出ることもあります。ハローワークで「求職者支援制度を使いたい」と伝えてください。</p>',
    '<p><strong>求職者支援訓練と職業訓練受講給付金</strong><br>失業手当を受けられない人は、職業訓練を原則無料で受けられます（教科書代などは自己負担です）。本人の収入が月8万円以下、世帯の収入が月30万円以下、世帯の金融資産が300万円以下など、条件を全て満たすと、訓練を受けている間、月10万円の給付金が出ます。訓練を受けられても、給付金が出ない場合があります。ハローワークで「求職者支援制度を使いたい」と伝えてください。</p>',
)

s = replace(
    s,
    '<p><strong>傷病手当（雇用保険）</strong><br>失業手当の手続きをした後に、病気やケガで15日以上働けない期間は、失業手当の代わりに傷病手当が出ることがあります。健康保険の傷病手当金とは別の制度です。ハローワークで相談してください。</p>',
    '<p><strong>傷病手当（雇用保険）</strong><br>失業手当の手続きをした後に、病気やケガで15日以上続けて働けない期間は、失業手当の代わりに傷病手当が出ることがあります。14日以内なら、失業手当の対象のままです。健康保険の傷病手当金とは別の制度で、傷病手当金を受けている間は使えません。ハローワークで相談してください。</p>',
)

s = replace(
    s,
    '<p><strong>移転費・広域求職活動費・就業促進定着手当</strong><br>ハローワークの紹介で遠くへ就職するときの移転費や、遠くの会社へ面接に行くときの広域求職活動費が出ることがあります。再就職手当を受けた人が、同じ会社で6か月以上働いて賃金が下がったときは、就業促進定着手当が出ることもあります。就職する前に申請が必要なものがあるので、先にハローワークで確かめてください。</p>',
    '<p><strong>移転費・広域求職活動費・就業促進定着手当</strong><br>ハローワークの紹介で就職するために住所を移す必要があるときは移転費が、遠くの会社へ面接に行くときは広域求職活動費が出ることがあります。再就職手当を受けた人が、同じ会社で6か月以上、雇用保険に入って働き、賃金が離職前より下がったときは、就業促進定着手当が出ることもあります（上限があります）。就職する前に申請が必要なものがあるので、先にハローワークで確かめてください。</p>',
)

s = replace(
    s,
    '<p><strong>住居確保給付金</strong><br>離職や収入の減少で家賃が払えなくなる恐れがあるとき、家賃にあたる額を一定期間（原則3か月）支給する制度です。離職後2年以内などの条件があります。住んでいる市区町村の自立相談支援機関（生活の相談窓口）へ、滞納する前に相談してください。</p>',
    '<p><strong>住居確保給付金</strong><br>離職や収入の減少で家賃が払えなくなる恐れがあるとき、家賃にあたる額を、自治体の上限額の範囲で原則3か月（条件を満たせば最長9か月）支給する制度です。離職後2年以内であることのほか、収入と預貯金の基準を満たし、求職活動を続けることが必要です。住んでいる市区町村の自立相談支援機関（生活の相談窓口）へ、滞納する前に相談してください。</p>',
)

s = replace(
    s,
    '<p><strong>育児休業給付金・介護休業給付金</strong><br>退職の前後に育児休業や介護休業を取っていた人は、休業中の給付金の扱いが変わることがあります。退職を決める前に、ハローワークと会社の人事の両方で確かめてください。退職する予定だと、給付の対象外になる場合があります。</p>',
    '<p><strong>育児休業給付金・介護休業給付金</strong><br>退職の前後に育児休業や介護休業を取っていた人は、休業中の給付金の扱いが変わることがあります。休業の初めから退職する予定だった場合は、給付の対象外です。休業の途中で退職することになった場合は、退職する日まで給付が出ることがあります。退職を決める前に、ハローワークと会社の人事の両方で確かめてください。</p>',
)

p.write_text(s, encoding='utf-8')

# ---------- render_report.py ----------
p = root / 'report_template_v0.1' / 'render_report.py'
s = p.read_text(encoding='utf-8')

s = replace(
    s,
    '退職前5年間に、正当な理由のない自己都合退職で受給資格決定を2回以上受けている場合は、3か月になることがあります。',
    '退職前5年間に、正当な理由のない自己都合退職で受給資格決定を2回以上受けている場合は、3か月になることがあります。自分の責任が重い理由で解雇された場合（重責解雇）も、原則3か月です。',
)

s = replace(
    s,
    '<p>同じ期間に両方を満額受け取る前提の合計額ではありません。今すぐ働けない間は、傷病手当金と雇用保険の受給期間延長を先に確認します。</p>',
    '<p>同じ期間に両方を受け取ることはできません。この金額は、両方を同時に受け取る前提の合計額ではありません。今すぐ働けない間は、傷病手当金と雇用保険の受給期間延長を先に確認します。</p>',
)

s = replace(
    s,
    "退職前の健康保険に本人として継続1年以上加入していたか、待期が完成しているか、",
    "退職前の健康保険に本人として継続1年以上加入していたか、資格を失う時点で傷病手当金を受けているか、受けられる状態にあるか、",
)

s = replace(
    s,
    "'退職日の勤務で傷病手当金の継続可否が変わる': '退職後も傷病手当金を続けて受けたい場合は、退職日に出勤するかどうかが重要です'",
    "'退職日の勤務で傷病手当金の継続可否が変わる': '退職後も傷病手当金を続けて受けたい場合は、退職日に出勤するかどうかが重要です（出勤すると、退職後の継続給付は受けられません）'",
)

s = replace(
    s,
    "'退職後も働けない状態が30日以上続く場合は、雇用保険の受給期間延長も確認します。'",
    "'退職後も働けない状態が30日以上続く場合は、雇用保険の受給期間延長も確認します。受給期間延長は、受け取れる期間を延ばすもので、給付の日数が増える制度ではありません。'",
)

s = replace(s, 'と伝えれば大丈夫です。', 'と伝えてください。')
s = s.replace('と聞けば大丈夫です。', 'と聞いてください。')
if '大丈夫です' in s:
    raise SystemExit('render_report.py still contains 大丈夫です')
p.write_text(s, encoding='utf-8')

# ---------- instant_finalize.mjs ----------
p = root / 'workflow_pipeline_v0.1' / 'instant_finalize.mjs'
s = p.read_text(encoding='utf-8')
s = replace(s, 'と聞けば大丈夫です。', 'と聞いてください。')
p.write_text(s, encoding='utf-8')

print('two-AI review fixes applied; evaluation and access controls unchanged')
