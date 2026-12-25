#!/usr/bin/env python3
"""Partial diagnosis report renderer.

Same five-point structure as the light report, filtered to one topic:
  sho       傷病手当金だけ          (tasks SHO/EXT/PRE-DATE, sickness amount, sickness warnings)
  ei        基本手当だけ            (tasks EI/PRE-04, basic amount, extension warning)
  amount    手当の金額だけ          (both amounts, top tasks, all warnings)
  deadlines 期限だけ                (dated tasks, deadline list, deadline warnings, no amounts)
  insurance 保険の選び方だけ        (tasks PRE-INS/PRE-NINKEI, continuation warning, no amounts)

Amounts that cannot be computed are stated plainly, never guessed.
The "間違えると大変なこと" heading is always rendered, even when the
topic filter leaves nothing.

Usage: render_partial_report.py answer.json --html out.html --snapshot evaluation.json
The topic is read from answer.topic.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_light_report import esc, jp_date, yen, build_warnings  # noqa: E402

ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / 'partial_template.html'

TOPIC_TITLES = {
    'sho': '傷病手当金だけ',
    'ei': '基本手当（失業給付）だけ',
    'amount': '手当の金額だけ',
    'deadlines': '期限だけ',
    'insurance': '保険の選び方だけ（任意継続と国保）',
}


def task_matches(topic: str, task: dict) -> bool:
    tid = task.get('task_id') or ''
    if topic == 'sho':
        return tid.startswith('ACT-SHO') or tid in ('ACT-EI-EXT', 'ACT-PRE-DATE')
    if topic == 'ei':
        return tid.startswith('ACT-EI') or tid == 'ACT-PRE-04'
    if topic == 'amount':
        return True
    if topic == 'deadlines':
        return bool(task.get('due_date')) or tid == 'ACT-EI-EXT'
    if topic == 'insurance':
        return tid in ('ACT-PRE-INS', 'ACT-PRE-NINKEI')
    return True


def warning_matches(topic: str, warning: str) -> bool:
    if topic == 'amount':
        return True
    if topic == 'sho':
        return '傷病' in warning or '受給期間延長' in warning
    if topic == 'ei':
        return '受給期間延長' in warning or '失業' in warning or '基本手当' in warning
    if topic == 'deadlines':
        return '任意継続' in warning or '期限' in warning
    if topic == 'insurance':
        return '任意継続' in warning
    return True


def section(title: str, rows_html: str, css: str = '') -> str:
    cls = f' class="{css}"' if css else ''
    return f'<section{cls}>\n    <h2>{esc(title)}</h2>\n    <ul>{rows_html}</ul>\n  </section>'


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('answer')
    parser.add_argument('--html', required=True)
    parser.add_argument('--snapshot', required=True)
    args = parser.parse_args()

    answer = json.loads(Path(args.answer).read_text(encoding='utf-8'))
    evaluation = json.loads(Path(args.snapshot).read_text(encoding='utf-8'))
    topic = answer.get('topic') or 'amount'
    topic_title = TOPIC_TITLES.get(topic, '部分診断')

    tasks = (evaluation.get('actions') or {}).get('timeline') or []
    matched = [t for t in tasks if task_matches(topic, t)]
    shown = matched if topic == 'deadlines' else matched[:4]

    task_rows = []
    schedule: list[tuple[str, str]] = []
    for t in shown:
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
        task_rows.append('<li>今の回答では、この部分について、すぐにやることは特定できませんでした。完全版で詳しく確認できます。</li>')

    schedule.sort(key=lambda item: item[0])
    schedule_rows = ''.join(f'<li>{label}</li>' for _, label in schedule) or '<li>日付で決まる期限は、今の回答では特定できませんでした。退職日が決まったら、完全版か窓口で確認してください。</li>'

    ei = evaluation.get('employment_insurance') or {}
    sho = evaluation.get('sickness_allowance') or {}
    amount_rows: list[str] = []
    if topic in ('ei', 'amount') and ei.get('active') and ei.get('benefit_daily_yen'):
        scenario = next((s for s in ei.get('scenarios') or [] if s.get('id') == 'general'), None)
        if scenario and scenario.get('total_yen'):
            amount_rows.append(
                f'<li>失業手当（基本手当）：1日あたり約{yen(ei["benefit_daily_yen"])} × {scenario["days"]}日 ＝ <span class="amount-total">約{yen(scenario["total_yen"])}</span>（目安）</li>'
            )
        else:
            amount_rows.append(f'<li>失業手当（基本手当）：1日あたり<span class="amount-total">約{yen(ei["benefit_daily_yen"])}</span>（目安）</li>')
    if topic in ('sho', 'amount') and sho.get('active') and (sho.get('amount') or {}).get('daily_yen'):
        amount_rows.append(
            f'<li>傷病手当金：1日あたり<span class="amount-total">約{yen(sho["amount"]["daily_yen"])}</span>（目安。支給される日数によって総額は変わります）</li>'
        )
    if topic in ('deadlines', 'insurance'):
        amount_rows.append('<li>この診断では金額は出しません。金額を知りたい場合は「手当の金額だけ」の診断か、完全版を使ってください。</li>')
    elif not amount_rows:
        amount_rows.append('<li>今の回答だけでは金額を計算できませんでした。推測で埋めることはしません。完全版で、計算に必要な項目をそろえて確認できます。</li>')

    warnings = [w for w in build_warnings(answer, evaluation) if warning_matches(topic, w)]
    if warnings:
        warning_rows = ''.join(f'<li>{esc(w)}</li>' for w in warnings)
    else:
        warning_rows = '<li>今の回答では、この部分については、特にありません。状況が変わったら、完全版でもう一度確認してください。</li>'

    sec_tasks = section('まずやること', ''.join(task_rows))
    sec_schedule = section('いつまでに・誰に聞くか', schedule_rows)
    sec_amount = section('もらえる可能性がある金額', ''.join(amount_rows))
    sec_warning = section('間違えると大変なこと', warning_rows, css='warning')
    if topic in ('ei', 'sho', 'amount'):
        ordered = [sec_amount, sec_tasks, sec_schedule, sec_warning]
    elif topic == 'deadlines':
        ordered = [sec_schedule, sec_tasks, sec_amount, sec_warning]
    else:
        ordered = [sec_tasks, sec_schedule, sec_amount, sec_warning]
    sections = '\n\n  '.join(ordered)

    template = TEMPLATE.read_text(encoding='utf-8')
    rendered = (
        template
        .replace('{{topic_title}}', esc(topic_title))
        .replace('{{display_name}}', esc(answer.get('display_name') or 'あなた'))
        .replace('{{reference_id}}', esc(answer.get('reference_id') or ''))
        .replace('{{sections}}', sections)
        .replace('{{generated_date}}', esc(answer.get('as_of_date') or ''))
    )
    Path(args.html).write_text(rendered, encoding='utf-8')


if __name__ == '__main__':
    main()
