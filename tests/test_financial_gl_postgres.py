"""Run the real PostgreSQL-compatible GL behavioral suite, not just SQL lint."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import pytest
ROOT=Path(__file__).resolve().parents[1]


def test_gl_postgres_behavior_and_least_privilege():
    package=os.environ.get('PGLITE_PACKAGE')
    if not package:
        known=Path('C:/Users/jonj/OneDrive/Hermes/Documents/AR Storage Growth Review/historyreuse/node_modules/@electric-sql/pglite')
        package=str(known) if known.is_dir() else None
    if not package or not shutil.which('node'):
        pytest.skip('Requires existing PGLITE_PACKAGE and Node; no installation performed')
    env={**os.environ,'PGLITE_PACKAGE':package,'FINANCIAL_REPO':str(ROOT)}
    run=subprocess.run(['node',str(ROOT/'tests/test_financial_gl_sql.mjs')],env=env,capture_output=True,text=True,timeout=90)
    assert run.returncode==0,run.stdout[-2000:]+run.stderr[-5000:]
    receipt=json.loads(run.stdout.strip().splitlines()[-1])
    assert receipt and all(value is True for value in receipt.values()),receipt
    for required in ('passed','atomic_publication','exact_owner','service_role_denied','dual_amount_reconciliation','rolling_retention','consumed_stage_removed','stable_snapshot_reads'):
        assert receipt.get(required) is True,required
