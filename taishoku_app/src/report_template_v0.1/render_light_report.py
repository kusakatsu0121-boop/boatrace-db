#!/usr/bin/env python3
"""Light (diagnosis) report renderer.

One screen, the five points the owner fixed for the result screen:
  1. what to do first (max 4, each with destination and timing)
  2. who to ask
  3. by when
  4. how much you may receive (only what can be computed, marked as an estimate)
  5. what goes wrong if you get it wrong -- ALWAYS its own heading,
     even when nothing applies ("今の回答では、特にありません").

Usage: render_light_report.py answer.json --html out.html --snapshot evaluation.json
The evaluation snapshot is produced by the pipeline (evaluate.mjs).
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / 'light_template.html'


def esc(value) -> str:
    return html.escape(str(value if value is not None else ''), quote=True)


def jp_date(value):
    if not value:
        return None
    parts = str(value).split('-')
    if len(parts) != 3:
        return str(value)
    y, m, d = parts
    return f'{int(y)}年{int(m)}月{int(d)}日'


def yen(value):
    return f'{int(value):,}円'


def build_warnings(answer: dict, evaluation: dict) -> list[str]:
    warnings: list[str] = []
    sho = evaluation.get('sickness_allowance') or {}
    ei = evaluation.get('employment_insurance') or {}
    tasks = (evaluation.get('actions') or {}).get('timeline') or []
    task_ids = {t.get('task_id') for t in tasks}

    # Working on the exit day can end post-exit sickness allowance continuation.
    if answer.get('worked_on_exit_date') == 'worked_or_planned' and (
        sho.get('active') or answer.get('health_concern') == 'yes'
    ):
        warnings.append(
            '退職日に出勤すると、退職後の傷病手当金の継続給付は受けられません。'
            '退職後も傷病手当金を続けて受けたい場合は、退職日は出勤しないでください。'
        )
    # Sickness allowance and basic allowance cannot be received at the same time;
    # the benefit period must be extended while unable to work.
    if answer.get('unable_30d_likely') == 'yes' or 'ACT-EI-EXT' in task_ids:
        warnings.append(
            '働けない間は失業手当（基本手当）を受けられません。働けない状態が続けて30日以上になったら、'
            '雇用保険の受給期間延長の申請時期をハローワークで確認してください。遅れると、受け取れる日数が減ることがあります。'
        )
    # Voluntary continuation has a hard 20-day deadline.
    if 'ACT-PRE-NINKEI' in task_ids:
        due = next((t.get('due_date') for t in tasks if t.get('task_id') == 'ACT-PRE-NINKEI'), None)
        due_text = f'（期限：{jp_date(due)}）' if due else ''
        warnings.append(
            f'任意継続は、資格を失った日から20日以内に申し出ないと、原則として加入できません{due_text}。'
            '選ぶかどうか迷う場合も、期限だけは先に確認してください。'
        )
    # Review reasons that mean "getting this wrong is costly".
    reason_texts = {
        '退職日の勤務で傷病手当金の継続可否が変わる':
            '退職日の勤務状況によって、退職後の傷病手当金の受給可否が変わります。最終出勤日の扱いを会社と先に確認してください。',
        '期限が7日以内または超過':
            '示されている期限が近い、または過ぎています。内容が分からないまま署名・提出しないで、期限と効果を先に確認してください。',
    }
    for reason in (evaluation.get('human_review') or {}).get('reasons') or []:
        if reason in reason_texts and reason_texts[reason] not in warnings:
            warnings.append(reason_texts[reason])
    return warnings


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('answer')
    parser.add_argument('--html', required=True)
    parser.add_argument('--snapshot', required=True)
    args = parser.parse_args()

    answer = json.loads(Path(args.answer).read_text(encoding='utf-8'))
    evaluation = json.loads(Path(args.snapshot).read_text(encoding='utf-8'))

    tasks = (evaluation.get('actions') or {}).get('timeline') or []
    top_tasks = tasks[:4]

    task_rows = []
    schedule: list[tuple[str, str]] = []
    for t in top_tasks:
        dest = t.get('destination') or ''
        timing = jp_date(t.get('due_date')) or t.get('timing') or ''
        task_rows.append(
            f'<li><strong>{esc(t.get("action"))}</strong>'
            f'<span class="meta">聞く先：{esc(dest)}</span>'
            f'<span class="meta">いつまでに：{esc(timing)}</span></li>'
        )
        if t.get('due_date'):
            label = f'{esc(jp_date(t.get("due_date")))}まで：{esc(t.get("action"))}'
            if dest:
                label += f'（聞く先：{esc(dest)}）'
            schedule.append((str(t.get('due_date')), label))
    if not task_rows:
        task_rows.append('<li>今の回答では、すぐにやることは特定できませんでした。完全版で詳しく確認できます。</li>')

    schedule.sort(key=lambda item: item[0])
    schedule_rows = ''.join(f'<li>{label}</li>' for _, label in schedule) or '<li>日付で決まる期限は、今の回答では特定できませんでした。</li>'

    ei = evaluation.get('employment_insurance') or {}
    sho = evaluation.get('sickness_allowance') or {}
    amount_rows: list[str] = []
    if ei.get('active') and ei.get('benefit_daily_yen'):
        scenario = next((s for s in ei.get('scenarios') or [] if s.get('id') == 'general'), None)
        if scenario and scenario.get('total_yen'):
            amount_rows.append(
                f'<li>失業手当（基本手当）：1日あたり約{yen(ei["benefit_daily_yen"])} × {scenario["days"]}日 ＝ <span class="amount-total">約{yen(scenario["total_yen"])}</span>（目安）</li>'
            )
        else:
            amount_rows.append(f'<li>失業手当（基本手当）：1日あたり<span class="amount-total">約{yen(ei["benefit_daily_yen"])}</span>（目安）</li>')
    if sho.get('active') and (sho.get('amount') or {}).get('daily_yen'):
        amount_rows.append(
            f'<li>傷病手当金：1日あたり<span class="amount-total">約{yen(sho["amount"]["daily_yen"])}</span>（目安。支給される日数によって総額は変わります）</li>'
        )
    if not amount_rows:
        amount_rows.append('<li>今の回答だけでは金額を計算できませんでした。推測で埋めることはしません。完全版で、計算に必要な項目をそろえて確認できます。</li>')

    warnings = build_warnings(answer, evaluation)
    if warnings:
        warning_rows = ''.join(f'<li>{esc(w)}</li>' for w in warnings)
    else:
        warning_rows = '<li>今の回答では、特にありません。状況が変わったら、完全版でもう一度確認してください。</li>'

    template = TEMPLATE.read_text(encoding='utf-8')
    rendered = (
        template
        .replace('{{display_name}}', esc(answer.get('display_name') or 'あなた'))
        .replace('{{reference_id}}', esc(answer.get('reference_id') or ''))
        .replace('{{task_rows}}', ''.join(task_rows))
        .replace('{{schedule_rows}}', schedule_rows)
        .replace('{{amount_rows}}', ''.join(amount_rows))
        .replace('{{warning_rows}}', warning_rows)
        .replace('{{generated_date}}', esc(answer.get('as_of_date') or ''))
    )
    Path(args.html).write_text(rendered, encoding='utf-8')


if __name__ == '__main__':
    main()
