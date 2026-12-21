#!/usr/bin/env python3
"""Form audit fixes 2026-12-21 (6-AI audit, official-source settled).

Implements the back-end half of the form rebuild (the Tally form itself was
edited and published on 2026-12-21; the new field map ships as the src
overlay tally_field_map.v1.json, map_version 2.1.0):

1) normalize: derive age_at_exit from the new birth-date field. Age is
   measured at the separation date (exit date + 1 day) and increments on
   the day before the birthday (Age Calculation Act). Without an exit
   date, today's age is used provisionally.
2) normalize: derive the waiting-period answers from the new staged
   absence questions (consecutive absence days), expand a single standard
   monthly remuneration into 12 months when it did not change, and treat
   "working + health concern" via the new split questions.
3) evaluate: sickness allowance rounding follows the Kenpo rule
   (monthly average / 30 rounded to the nearest 10 yen, then x 2/3
   rounded to the nearest yen) instead of flooring.
4) evaluate: wage-daily minimum guarantee for daily/hourly paid workers
   (wage total / paid days x 70% when higher than total / 180).
5) evaluate: age 65+ gets the high-age job-seeker lump sum (daily amount
   from the 60-64 formula x 30 or 50 days), rendered as a lump sum.
6) evaluate: disability-certificate holders get the job-difficulty
   benefit-days scenario (150 / 300 / 360 days).
7) evaluate: pension adjustment alert for the sickness allowance,
   pregnancy task (childbirth allowance), and a correctly worded
   benefit-period-extension task driven by the new 30-day question.
8) evaluate + rules: self-quit restriction is two months when the exit
   date is on or before 2025-03-31.
9) render: show the high-age lump sum instead of only a warning box.
"""
import sys
from pathlib import Path

root = Path(sys.argv[1])
changed = []


def patch(rel, old, new, count=1):
    p = root / rel
    text = p.read_text(encoding='utf-8')
    if text.count(old) != count:
        raise SystemExit(f'anchor mismatch in {rel} ({text.count(old)}!={count}): {old[:80]!r}')
    p.write_text(text.replace(old, new, count), encoding='utf-8')
    changed.append(rel)


NZ = 'workflow_rule_package_v0.1/normalize_tally_submission.mjs'
EV = 'workflow_rule_package_v0.1/evaluate.mjs'
RJ = 'workflow_rule_package_v0.1/workflow_rules_v0.1.json'
RR = 'report_template_v0.1/render_report.py'

# --- 1) normalize helpers -------------------------------------------------
patch(
    NZ,
    'function parseNumber(value) {',
    '''function addDaysStr(s, days) {
  const d = new Date(`${s}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return null;
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function ageAtDate(birth, target) {
  const b = new Date(`${birth}T00:00:00Z`);
  const t = new Date(`${target}T00:00:00Z`);
  if (Number.isNaN(b.getTime()) || Number.isNaN(t.getTime())) return null;
  // Age increments on the day before the birthday (Age Calculation Act).
  const inc = new Date(Date.UTC(t.getUTCFullYear(), b.getUTCMonth(), b.getUTCDate()));
  inc.setUTCDate(inc.getUTCDate() - 1);
  let age = t.getUTCFullYear() - b.getUTCFullYear();
  if (t < inc) age -= 1;
  return age >= 0 && age < 130 ? age : null;
}

function parseNumber(value) {''',
)

# --- 1) 2) normalize derivations ------------------------------------------
patch(
    NZ,
    '  normalized.adapter_warnings = unmapped;',
    '''  // 2026-12-21: the pre-exit last-day attendance question feeds the same
  // sickness post-exit checks that read worked_on_exit_date (which is only
  // asked of people who already left).
  if (!normalized.worked_on_exit_date && normalized.last_day_attendance) {
    if (normalized.last_day_attendance === 'attends') normalized.worked_on_exit_date = 'worked_or_planned';
    else if (normalized.last_day_attendance === 'not_attend') normalized.worked_on_exit_date = 'not_worked_or_not_planned';
    else if (normalized.last_day_attendance === 'undecided') normalized.worked_on_exit_date = 'undecided';
  }

  // 2026-12-21: the split status questions recombine into the legacy
  // "working with health concern" status used by the health module.
  if (normalized.employment_status === 'working' && normalized.health_concern === 'yes') {
    normalized.employment_status = 'working_with_health_concern';
  }

  // 2026-12-21: age comes from the birth date, measured at the separation
  // date (exit date + 1). Without a decided exit date, today's age is a
  // provisional stand-in so the report can still be produced.
  if (normalized.birth_date) {
    const target = normalized.exit_date ? addDaysStr(normalized.exit_date, 1) : new Date().toISOString().slice(0, 10);
    const derivedAge = target ? ageAtDate(normalized.birth_date, target) : null;
    if (derivedAge !== null) {
      normalized.age_at_exit = derivedAge;
      normalized.age_basis = normalized.exit_date ? 'separation_date' : 'provisional_today';
    }
  }

  // 2026-12-21: a single standard monthly remuneration stands for the
  // 12-month average only when the respondent says it did not change.
  if (Number.isFinite(normalized.standard_monthly_remuneration)) {
    const v = normalized.standard_monthly_remuneration;
    normalized.standard_monthly_remunerations = normalized.remuneration_changed_12m === 'almost_same' ? Array(12).fill(v) : [v];
  }

  // 2026-12-21: staged absence questions give the waiting-period facts
  // directly (consecutive days including weekends and paid leave).
  const absenceDays = normalized.absence_days_consecutive;
  if (Number.isFinite(absenceDays)) {
    if (absenceDays >= 4) {
      normalized.waiting_three_days_completed = 'yes';
      normalized.payable_absence_after_waiting = 'yes';
    } else if (absenceDays === 3) {
      normalized.waiting_three_days_completed = 'yes';
      normalized.payable_absence_after_waiting = 'no';
    } else if (absenceDays >= 1) {
      normalized.waiting_three_days_completed = 'no';
      normalized.payable_absence_after_waiting = 'no';
    }
  }

  normalized.adapter_warnings = unmapped;''',
)

# --- 3) sickness rounding ---------------------------------------------------
patch(
    EV,
    '''function floorYen(v) {
  return Number.isFinite(v) ? Math.floor(v) : null;
}''',
    '''function floorYen(v) {
  return Number.isFinite(v) ? Math.floor(v) : null;
}

function sicknessDailyYen(monthlyBase) {
  // Kenpo rounding: the average standard monthly remuneration / 30 is
  // rounded to the nearest 10 yen first, then x 2/3 is rounded to the
  // nearest yen. Flooring at the end (the old behaviour) understates it.
  if (!Number.isFinite(monthlyBase)) return null;
  const perDay = Math.round((monthlyBase / 30) / 10) * 10;
  return Math.round(perDay * 2 / 3);
}''',
)
patch(
    EV,
    "daily_yen: floorYen(base / 30 * 2 / 3), confidence: values.length < 12 ? 'estimate' : 'calculated' };",
    "daily_yen: sicknessDailyYen(base), confidence: values.length < 12 ? 'estimate' : 'calculated' };",
)
patch(
    EV,
    "daily_yen: floorYen(roughMonthly / 30 * 2 / 3), confidence: 'rough_reference' };",
    "daily_yen: sicknessDailyYen(roughMonthly), confidence: 'rough_reference' };",
)

# --- 7a) pension alert -------------------------------------------------------
patch(
    EV,
    '  const exitRelevant = retiredStates.has(input.employment_status)',
    '''  if (['old_age_thick', 'disability_thick', 'survivors'].includes(input.pension_status)) {
    result.alerts.push('年金を受けている場合、傷病手当金は年金の額との差額だけ支給されることがあります（老齢基礎年金のみ・障害基礎年金のみを受けている場合は、対象外になることがあります）。年金の種類と金額をもとに、加入している健康保険へ確認してください。');
  } else if (input.pension_status === 'applying') {
    result.alerts.push('年金を申請中の場合、決まった年金額によって傷病手当金が調整されることがあります。加入している健康保険へ確認してください。');
  }

  const exitRelevant = retiredStates.has(input.employment_status)''',
)

# --- 5) high-age daily amount helper -----------------------------------------
patch(
    EV,
    'function evaluateEmploymentInsurance(input) {',
    '''export function calculateHighAgeDailyAmount(wageDaily) {
  // The 60-64 formula table also applies to the high-age job-seeker
  // benefit (age 65+) per the MHLW amount table note.
  if (!Number.isFinite(wageDaily) || wageDaily < 0) return null;
  const cfg = rules.employment_insurance.benefit_daily_amount_2026_08_01;
  const band = cfg.age_bands.find(b => b.id === '60_to_64');
  const W = wageDaily;
  if (W < cfg.minimum_wage_daily) return cfg.minimum_benefit_daily;
  if (W < cfg.common_band_start) return floorYen(0.8 * W);
  if (W <= band.transition_end) {
    const a = 0.8 * W - 0.35 * ((W - cfg.common_band_start) / (band.transition_end - cfg.common_band_start)) * W;
    const b = 0.05 * W + band.transition_end * 0.4;
    return floorYen(Math.min(a, b));
  }
  if (W <= band.point45_end) return floorYen(0.45 * W);
  return band.maximum;
}

function evaluateEmploymentInsurance(input) {''',
)

# --- 4) 5) wage guarantee + high-age lump sum --------------------------------
patch(
    EV,
    '''  if (input.age_at_exit >= 65) {
    result.status_code = 'EI_HIGH_AGE_ROUTE';
    return result;
  }''',
    '''  if (input.age_at_exit >= 65) {
    result.status_code = 'EI_HIGH_AGE_ROUTE';
    let wd = null;
    if (hasValue(input.wage_6m_total)) wd = input.wage_6m_total / 180;
    else if (hasValue(input.wage_regular_month_estimate)) wd = input.wage_regular_month_estimate * 6 / 180;
    if (wd !== null && hasValue(input.wage_6m_total) && Number.isFinite(input.wage_paid_days_6m) && input.wage_paid_days_6m > 0) {
      wd = Math.max(wd, (input.wage_6m_total / input.wage_paid_days_6m) * 0.7);
    }
    if (wd !== null) {
      result.wage_daily_yen = floorYen(wd);
      const daily = calculateHighAgeDailyAmount(result.wage_daily_yen);
      result.benefit_daily_yen = daily;
      const bucket = durationBucket(input);
      const lumpDays = bucket === 'unknown' ? null : (['under_6m', '6m_to_1y', 'under_1y'].includes(bucket) ? 30 : 50);
      if (daily && lumpDays) {
        result.high_age_lump = { daily_yen: daily, days: lumpDays, total_yen: daily * lumpDays, confidence: 'provisional' };
      }
      if (!lumpDays) result.missing_inputs.push('employment_insurance_duration');
    } else {
      result.missing_inputs.push('wage_6m_total_or_regular_month');
    }
    return result;
  }''',
)
patch(
    EV,
    '  if (hasValue(input.wage_6m_total)) result.wage_daily_yen = floorYen(input.wage_6m_total / 180);',
    '''  if (hasValue(input.wage_6m_total)) {
    let wd = input.wage_6m_total / 180;
    if (Number.isFinite(input.wage_paid_days_6m) && input.wage_paid_days_6m > 0) {
      // Minimum guarantee for daily/hourly paid work: total / paid days x 70%.
      const guarantee = (input.wage_6m_total / input.wage_paid_days_6m) * 0.7;
      if (guarantee > wd) {
        wd = guarantee;
        result.alerts.push('日給・時給などの働き方のため、賃金日額は最低保障額の計算（賃金総額÷給料が出た日数×70%）で計算しました。最終的な金額は、離職票の賃金額をもとにハローワークが決めます。');
      }
    }
    result.wage_daily_yen = floorYen(wd);
  }''',
)

# --- 6) disability scenario ----------------------------------------------------
patch(
    EV,
    "  if (result.benefit_daily_yen && gDays) result.scenarios.push({ id: 'general', label: '通常の給付日数で計算した場合', days: gDays, total_yen: result.benefit_daily_yen * gDays, confidence: 'provisional' });",
    """  if (result.benefit_daily_yen && gDays) result.scenarios.push({ id: 'general', label: '通常の給付日数で計算した場合', days: gDays, total_yen: result.benefit_daily_yen * gDays, confidence: 'provisional' });
  if (['physical', 'intellectual', 'mental', 'intractable'].includes(input.disability_certificate)) {
    const bucket = durationBucket(input);
    const shortPeriod = ['under_6m', '6m_to_1y', 'under_1y'].includes(bucket);
    const longPeriod = ['1_to_5y', '5_to_10y', '10_to_20y', '20y_plus'].includes(bucket);
    let dDays = null;
    if (shortPeriod) dDays = 150;
    else if (longPeriod) dDays = input.age_at_exit < 45 ? 300 : 360;
    if (result.benefit_daily_yen && dDays) {
      result.scenarios.push({ id: 'disability_if_recognized', label: '就職困難者として認められた場合', days: dDays, total_yen: result.benefit_daily_yen * dDays, confidence: 'conditional_reference' });
      result.alerts.push('障害者手帳などをお持ちの場合、就職困難者として給付日数が増えることがあります。対象になるかは、手帳の種類や状態をもとにハローワークが判断します。');
    }
  }""",
)

# --- 7) special (company-side reason) scenario --------------------------------
patch(
    EV,
    "    if (result.scenarios.length === 2) result.scenario_difference_yen = result.scenarios[1].total_yen - result.scenarios[0].total_yen;\n  }",
    """    if (result.scenarios.length === 2) result.scenario_difference_yen = result.scenarios[1].total_yen - result.scenarios[0].total_yen;
  }
  if (result.reason.status_code === 'EI_REASON_NEED_FACTS' && !result.scenarios.some(s => s.id === 'special_if_recognized')) {
    const sDays2 = specialDays(input);
    if (result.benefit_daily_yen && sDays2 && sDays2 !== gDays) {
      result.scenarios.push({ id: 'special_if_recognized', label: '離職理由が会社都合など（特定受給資格者）として認められた場合', days: sDays2, total_yen: result.benefit_daily_yen * sDays2, confidence: 'conditional_reference' });
      if (result.scenarios.length === 2) result.scenario_difference_yen = result.scenarios[1].total_yen - result.scenarios[0].total_yen;
    }
  }""",
)

# --- 8) two-month restriction before 2025-04 -----------------------------------
patch(
    RJ,
    '''      "one_month_restriction": [
        7,
        10
      ],''',
    '''      "one_month_restriction": [
        7,
        10
      ],
      "two_month_restriction": [
        11,
        14
      ],''',
)
patch(
    EV,
    "    else if (reasons.has('retirement_age')) restriction = 'no_restriction';",
    """    else if (reasons.has('retirement_age')) restriction = 'no_restriction';
    if (restriction === 'one_month_restriction' && input.exit_date && input.exit_date <= '2025-03-31') restriction = 'two_month_restriction';""",
)

# --- 7b) pregnancy + extension tasks ----------------------------------------------
patch(
    EV,
    '  tasks.sort((a, b) => a.rank - b.rank',
    '''  if (input.pregnancy_status === 'yes') {
    tasks.push(task('ACT-PREG-01', '出産手当金の対象になるか、加入している健康保険に確認する', '出産予定日の42日前から対象の期間が始まります', '加入している健康保険', '退職後も出産手当金を続けて受けられる場合があり、退職前の加入期間などの条件があるため', 'high', 'ACT-PREG-01', { rank: 5, status: 'now' }));
  }
  if (input.unable_30d_likely === 'yes' && !(retired && input.can_start_new_job === 'difficult')) {
    tasks.push(task('ACT-EI-EXT', '雇用保険の受給期間延長の申請時期を確認する', '働けない状態が続けて30日以上になった日の翌日から申請できます（退職前から続いている場合は、離職日の翌日から30日を過ぎた日の翌日以降）。遅れると、受け取れる日数が減ることがあります', '住居所を管轄するハローワーク', '働けない間は失業手当を受けられませんが、受給期間を延ばしておくと、働けるようになってから受け取れます', 'high', 'ACT-EI-EXT', { rank: 6, status: 'upcoming' }));
  }

  tasks.sort((a, b) => a.rank - b.rank''',
)

# --- 9) render the lump sum ---------------------------------------------------------
patch(
    RR,
    '''    if answer.get('age_at_exit') is not None and answer.get('age_at_exit') >= 65:
        return (
            '<div class="notice warning"><strong>65歳以上の場合は、失業手当の扱いが異なります</strong>\'''',
    '''    if answer.get('age_at_exit') is not None and answer.get('age_at_exit') >= 65:
        lump = ei.get('high_age_lump') or {}
        if lump.get('total_yen'):
            return (
                '<div class="total-card">'
                '<span class="label">高年齢求職者給付金（一時金）の目安</span>'
                f'<span class="amount">{yen(lump.get("total_yen"))}</span>'
                '<p class="note">※65歳以上では、失業手当（基本手当）ではなく一時金です。'
                f'1日あたり{yen(lump.get("daily_yen"))}×{lump.get("days")}日分で計算しています。対象になるかと最終的な金額は、ハローワークが決めます。</p>'
                '</div>'
            )
        return (
            '<div class="notice warning"><strong>65歳以上の場合は、失業手当の扱いが異なります</strong>\'''',
)

print('form audit fixes applied:', ', '.join(changed))
