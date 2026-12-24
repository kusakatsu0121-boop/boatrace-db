#!/usr/bin/env python3
"""No-stop policy (2026-12-24, owner instruction):
- Report generation never stops on missing optional answers or unmapped options.
- Adapter warnings and missing inputs are recorded in human_review but do not block delivery.
- Core blocking is reduced to consent (and delivery email format): everything else is
  reported inside the report as missing instead of stopping the whole job."""
from pathlib import Path

import sys
TARGET = Path(sys.argv[1]) / 'workflow_pipeline_v0.1' / 'process_tally_submission.mjs'
t = TARGET.read_text()

OLD_REQ = """  const required = [
    ['display_name', 'レポート表示名'],
    ['employment_status', '現在の状態'],
    ['can_start_new_job', '新しい仕事を始められる状態'],
    ['age_at_exit', '退職時の年齢'],
    ['employment_insurance_duration', '雇用保険加入期間'],
  ];"""
NEW_REQ = """  const required = []; // no-stop policy 2026-12-24: only consent (below) can block"""
assert OLD_REQ in t, 'required block not found'
t = t.replace(OLD_REQ, NEW_REQ, 1)

OLD_REV = "  const reviewRequired = Boolean(adapterWarnings.length);"
NEW_REV = """  const reviewRequired = false; // no-stop policy 2026-12-24: warnings never block generation
  const hadAdapterWarnings = Boolean(adapterWarnings.length);"""
assert OLD_REV in t, 'reviewRequired line not found'
t = t.replace(OLD_REV, NEW_REV, 1)

OLD_HR = "      required: reviewRequired,"
NEW_HR = "      required: hadAdapterWarnings,"
assert OLD_HR in t, 'human_review.required line not found'
t = t.replace(OLD_HR, NEW_HR, 1)

TARGET.write_text(t)
print('patch_no_stop_20261224 applied')
