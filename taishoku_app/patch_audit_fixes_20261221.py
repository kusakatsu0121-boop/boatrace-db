#!/usr/bin/env python3
"""Audit fixes 2026-12-21 (full test + 5-AI audit, official-source settled).

1) Delivery gate: only adapter warnings (data corruption) block delivery.
   Human-review reasons and missing inputs are shown inside the report
   (the renderer already has a review section); amounts that cannot be
   computed already render as unavailable. Previously any single review
   reason permanently blocked the report because no human approves jobs
   in public operation.
2) Pre-retirement deadline tasks computed from the decided exit date
   (health insurance / pension: within 14 days of the day after exit;
   voluntary continuation: within 20 days), plus the retirement-age
   extension-filing task for ages 60+.
3) ACT-PRE-DATE wording no longer says "before deciding the date" when
   the date is already decided.
4) New exit reasons: retirement_age (mandatory retirement: general,
   no benefit restriction) and continued_employment_end (provisional:
   classification depends on renewal-wish facts).
5) Report header shows the exit date.
6) First-person wording fixes on the review page, if present.
"""
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
changed = []


def patch(rel, old, new, count=1):
    p = root / rel
    text = p.read_text(encoding='utf-8')
    if old not in text:
        raise SystemExit(f'anchor not found in {rel}: {old[:80]!r}')
    p.write_text(text.replace(old, new, count), encoding='utf-8')
    changed.append(rel)


# 1) Delivery gate
patch(
    'workflow_pipeline_v0.1/process_tally_submission.mjs',
    "const reviewRequired = Boolean(evaluation.human_review?.required || adapterWarnings.length || missingInputs.length);",
    "const reviewRequired = Boolean(adapterWarnings.length);",
)

ev = 'workflow_rule_package_v0.1/evaluate.mjs'

# 4b) continued_employment_end -> provisional (needs facts)
patch(
    ev,
    """  if (input.separation_notice_status === 'received' && ['difference', 'unknown', 'not_checked'].includes(input.separation_reason_dispute)) {
    result.reason.status_code = 'EI_REASON_NOTICE_DISPUTE';
  }""",
    """  if (input.separation_notice_status === 'received' && ['difference', 'unknown', 'not_checked'].includes(input.separation_reason_dispute)) {
    result.reason.status_code = 'EI_REASON_NOTICE_DISPUTE';
  }
  if (reasons.has('continued_employment_end') && result.reason.status_code === 'EI_REASON_GENERAL_PROVISIONAL') {
    result.reason.status_code = 'EI_REASON_NEED_FACTS';
  }""",
)

# 4a) retirement_age -> no benefit restriction
patch(
    ev,
    "if (['EI_REASON_NEED_FACTS', 'EI_REASON_TOKUTEI_JUKYU_POSSIBLE', 'EI_REASON_TOKUTEI_RIYU_POSSIBLE', 'EI_REASON_NOTICE_DISPUTE'].includes(result.reason.status_code)) restriction = 'under_review';",
    "if (['EI_REASON_NEED_FACTS', 'EI_REASON_TOKUTEI_JUKYU_POSSIBLE', 'EI_REASON_TOKUTEI_RIYU_POSSIBLE', 'EI_REASON_NOTICE_DISPUTE'].includes(result.reason.status_code)) restriction = 'under_review';\n    else if (reasons.has('retirement_age')) restriction = 'no_restriction';",
)

# 3) ACT-PRE-DATE wording when the date is decided
patch(
    ev,
    "tasks.push(task('ACT-PRE-DATE', '会社と退職日・最終出勤日・有給の扱いを確認する', '退職日を決める前', '会社', '会社側の扱いを確認してから、退職日や最終出勤日を決めるため', 'high', 'ACT-PRE-03', { rank: 4, status: 'now' }));",
    """const dateDecided = input.exit_date_status === 'decided' || input.employment_status === 'exit_date_fixed_employed' || input.employment_status === 'using_paid_leave';
    if (dateDecided && input.exit_date) {
      tasks.push(task('ACT-PRE-DATE', '退職日に向けて、最終出勤日・有給の扱い・退職書類の受け取り方を会社と確認する', '退職前', '会社', '退職日は決まっているため、当日までの段取りと書類の受け取り方を先にそろえるため', 'high', 'ACT-PRE-03', { rank: 4, status: 'now' }));
    } else {
      tasks.push(task('ACT-PRE-DATE', '会社と退職日・最終出勤日・有給の扱いを確認する', '退職日を決める前', '会社', '会社側の扱いを確認してから、退職日や最終出勤日を決めるため', 'high', 'ACT-PRE-03', { rank: 4, status: 'now' }));
    }""",
)

# 2) Deadline tasks + retirement-age extension task, inserted before sort
patch(
    ev,
    "  tasks.sort((a, b) => a.rank - b.rank",
    """  const decidedPreExit = !retired && (input.exit_date_status === 'decided' || input.employment_status === 'exit_date_fixed_employed' || input.employment_status === 'using_paid_leave') && Boolean(input.exit_date);
  if (decidedPreExit) {
    const lossDate = addCalendarDays(input.exit_date, 1);
    const due14 = addCalendarDays(input.exit_date, 14);
    const due20 = addCalendarDays(input.exit_date, 20);
    const jp = (s) => { if (!s) return ''; const [y, m, d] = s.split('-').map(Number); return `${y}年${m}月${d}日`; };
    tasks.push(task('ACT-PRE-INS', `退職後の健康保険を決めて手続する（国民健康保険に加入する場合は、資格を失った日（${jp(lossDate)}）から14日以内＝${jp(due14)}まで。過ぎても手続はできますが、保険料はさかのぼって発生します）`, '退職後すみやかに', '市区町村・家族側の健康保険・以前の健康保険', '健康保険は退職の翌日から切り替えが必要で、期限のある手続があるため', 'critical', 'ACT-POST-01', { rank: 5, status: 'upcoming', due_date: due14 }));
    if (input.age_at_exit >= 20 && input.age_at_exit < 60) {
      tasks.push(task('ACT-PRE-PEN', `国民年金への切替が必要か確認し、必要なら手続する（資格を失った日（${jp(lossDate)}）から14日以内＝${jp(due14)}まで）`, '退職後すみやかに', '市区町村・年金事務所', '退職後に必要な年金の手続には期限があるため', 'high', 'ACT-POST-02', { rank: 5, status: 'upcoming', due_date: due14 }));
    }
    tasks.push(task('ACT-PRE-NINKEI', `任意継続を選ぶ場合は、資格を失った日（${jp(lossDate)}）から20日以内＝${jp(due20)}までに申し出る（郵送は期限内に届くよう早めに出すこと。過ぎると原則として加入できません）`, '退職後すみやかに', '以前の健康保険', '任意継続には申出期限があり、過ぎると原則として取り返しがつかないため', 'high', 'ACT-POST-01', { rank: 5, status: 'upcoming', due_date: due20 }));
  }
  if (reasons.has('retirement_age') && input.age_at_exit >= 60 && input.exit_date) {
    const lossD = parseDate(input.exit_date); lossD.setUTCDate(lossD.getUTCDate() + 1); lossD.setUTCMonth(lossD.getUTCMonth() + 1);
    const extDue = formatDate(lossD);
    tasks.push(task('ACT-EI-TEINEN', '定年退職後にしばらく休養したい場合は、基本手当の受給期間の延長（最長1年）を申し出る', '退職日の翌日から1か月以内', '住居所を管轄するハローワーク', '60歳以上の定年退職者には、退職後すぐに求職しない場合に受給期間を延ばせる特例があり、申出に期限があるため', 'normal', 'ACT-EI-TEINEN', { rank: 6, status: 'upcoming', due_date: extDue }));
  }

  tasks.sort((a, b) => a.rank - b.rank""",
)

# 5) Report header exit date + reason labels
rr = 'report_template_v0.1/render_report.py'
patch(
    rr,
    "    'other': 'その他',",
    "    'other': 'その他',\n    'retirement_age': '定年退職',\n    'continued_employment_end': '継続雇用（再雇用）期間の終了',",
)
patch(
    rr,
    "    case_summary = ' ／ '.join(case_parts)",
    """    exit_date_value = answer.get('exit_date')
    if exit_date_value and ja_date(exit_date_value) != '日付なし':
        case_parts.append(f'退職日：{ja_date(exit_date_value)}')
    case_summary = ' ／ '.join(case_parts)""",
)

# 4) Field map labels for the new Tally options
fm_path = root / 'workflow_rule_package_v0.1/tally_field_map.v1.json'
fm = fm_path.read_text(encoding='utf-8')
anchor = '"まだ自分でも整理できていない": "unknown"'
if anchor not in fm:
    raise SystemExit('field map anchor not found')
fm = fm.replace(
    anchor,
    '"まだ自分でも整理できていない": "unknown",\n        "定年退職": "retirement_age",\n        "定年": "retirement_age",\n        "継続雇用（再雇用）期間の終了": "continued_employment_end",\n        "継続雇用期間の終了": "continued_employment_end",\n        "再雇用期間の満了": "continued_employment_end"',
    1,
)
fm_path.write_text(fm, encoding='utf-8')
json.loads(fm_path.read_text(encoding='utf-8'))
changed.append('workflow_rule_package_v0.1/tally_field_map.v1.json')

# 4) Answer schema enum
patch(
    'workflow_rule_package_v0.1/answer.schema.json',
    '"dismissal_encouragement",\n          "nonrenewal",',
    '"dismissal_encouragement",\n          "nonrenewal",\n          "retirement_age",\n          "continued_employment_end",',
)

# 6) First-person wording on the review page (best effort)
ws = root / 'workflow_webhook_v0.1/webhook_server.mjs'
if ws.exists():
    t = ws.read_text(encoding='utf-8')
    t2 = t.replace('持参します', '持参してください').replace('持っていきます', '持っていってください')
    if t2 != t:
        ws.write_text(t2, encoding='utf-8')
        changed.append('workflow_webhook_v0.1/webhook_server.mjs')


# 7) Round-2 regression fixes: sentences that promised content the page
# does not always contain, and the report date in JST instead of UTC.
patch(
    'report_template_v0.1/render_report.py',
    '離職理由が未確定でも、分かる範囲の金額は条件を明記して表示します。',
    '賃金や加入期間が分かり次第、条件を明記して金額を計算できます。',
)
patch(
    'report_template_v0.1/report_template.html',
    '期限は上の「まずやること」に出しています。ここでは選択肢だけ確認できます。',
    '手続きの期限は、退職日が決まっている場合は上の「まずやること」に日付つきで出しています。ここでは選択肢だけ確認できます。',
)
patch(
    'workflow_pipeline_v0.1/process_tally_submission.mjs',
    "return Number.isNaN(parsed.getTime()) ? utcDate() : utcDate(parsed);",
    "if (Number.isNaN(parsed.getTime())) return utcDate();\n  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Tokyo', year: 'numeric', month: '2-digit', day: '2-digit' }).format(parsed);",
)


# 8) Option resolution: current visible label wins over the historical ID
# map. Tally keeps an option's UUID when its label is edited, so the ID map
# went stale (the option now labelled "dismissal encouragement" still
# carries the UUID once used for "commute/relocation", and reports showed
# the wrong reason). Verified live 2026-12-21 with a single-selection test.
patch(
    'workflow_rule_package_v0.1/normalize_tally_submission.mjs',
    """  // 1) Preserve known historical option IDs.
  if (field.options?.[selected]) return { value: field.options[selected], known: true };

  // 2) Tally's official webhook includes option metadata. Resolve current IDs by their visible text.
  const runtimeText = runtimeOptionText(source, selected) ?? (typeof selected === 'string' ? selected : null);
  if (runtimeText) {
    const wanted = normalizeLabel(runtimeText);
    for (const [label, internal] of Object.entries(field.option_labels || {})) {
      if (normalizeLabel(label) === wanted) return { value: internal, known: true };
    }
  }
  return { value: selected, known: false, runtime_text: runtimeText };""",
    """  // 1) Resolve by the option's current visible text first: Tally keeps an
  // option's ID when its label is edited, so historical ID maps go stale.
  const runtimeText = runtimeOptionText(source, selected) ?? (typeof selected === 'string' ? selected : null);
  if (runtimeText) {
    const wanted = normalizeLabel(runtimeText);
    for (const [label, internal] of Object.entries(field.option_labels || {})) {
      if (normalizeLabel(label) === wanted) return { value: internal, known: true };
    }
  }

  // 2) Fall back to known historical option IDs.
  if (field.options?.[selected]) return { value: field.options[selected], known: true };
  return { value: selected, known: false, runtime_text: runtimeText };""",
)

print('patched:', ', '.join(changed))
