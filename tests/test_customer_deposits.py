"""Reviewed GP customer deposits: reporting-only liability classification."""
import copy
from decimal import Decimal
import pytest
from scripts import financial_sync as sync

DEPOSIT_COMPANIES = ('BBMTS', 'FFCAP', 'FTSOL', 'LPPAR', 'OLH', 'OPAT',
    'RDSC', 'REB', 'RRCOF', 'RSS', 'SFAB', 'SMI', 'SPFAR', 'UNIFO',
    'UUFGO', 'VGA', 'VPENG')


def account(number='108-00-00', amount='-125.25', category=3, description='CUSTOMER DEPOSIT'):
    value = Decimal(amount)
    return sync.map_account_row(dict(account_index=197, account_number=number,
        account_description=description, posting_type=0, typical_balance=0,
        category=category, category_description='Accounts Receivable',
        period_debit=0, period_credit=0, ytd_debit=max(value, 0),
        ytd_credit=max(-value, 0)))


@pytest.mark.parametrize('company_code', DEPOSIT_COMPANIES)
def test_exact_reviewed_customer_deposits_are_current_liabilities(company_code):
    assert sync._balance_section(account(), company_code) == 'current_liabilities'


def test_paid_or_unreviewed_deposits_stay_assets():
    for code in ('DMERC', 'MILT', 'OZAK1', 'OZDEV', 'SEAMX', 'SOL'):
        assert sync._balance_section(account(), code) == 'current_assets'
    for number in ('1080-00-00', '109-00-00', '108-00-01'):
        for description in ('VENDOR DEPOSIT PAID', 'SECURITY DEPOSIT PAID', 'CUSTOMER DEPOSIT'):
            assert sync._balance_section(account(number, description=description), 'SMI') == 'current_assets'
    assert sync._balance_section(account('206-00-00', category=13), 'UUFGO') == 'current_liabilities'


@pytest.mark.parametrize('code', ('SMI', 'OPAT', 'REB'))
@pytest.mark.parametrize('current_amount,prior_amount', (('-125.25', '40.50'), ('40.50', '-125.25')))
def test_current_prior_signs_totals_and_source_detail(code, current_amount, prior_amount):
    company = next(c for c in sync.ACTIVE_COMPANIES if c.code == code)
    current, prior = [account(amount=current_amount)], [account(amount=prior_amount)]
    original = copy.deepcopy((current, prior))
    report = sync._presentation(company, current, prior)
    reports = [report]
    if code in ('SMI', 'OPAT'):
        reports.append(sync._branch_statements(company, current, prior, [], [], True)['00']['presentation'])
    for presentation in reports:
        rows = {r['id']: r for r in presentation['balance_sheet']}
        deposit = next(r for r in rows.values() if r.get('account_number') == ('108' if code == 'SMI' else '108-00-00'))
        assert deposit['parent_id'] == 'current_liabilities'
        for key, amount in (('current_balance', current_amount), ('prior_balance', prior_amount)):
            assert Decimal(deposit['values'][key]) == -Decimal(amount)
            assert Decimal(rows['total_assets']['values'][key]) == 0
            assert Decimal(rows['total_liabilities']['values'][key]) == -Decimal(amount)
            assert Decimal(rows['total_equity']['values'][key]) == 0
        assert deposit['detail'] == current
        assert deposit['prior_detail'] == prior
        # GL drawer derives -1 from the liability parent, not GP typical_balance.
        assert -sync._raw_balance(deposit['detail'][0], 'ytd') == Decimal(deposit['values']['current_balance'])
    metrics = sync._statement_metrics(current, code)
    assert metrics['assets'] == 0
    assert metrics['liabilities'] == -Decimal(current_amount)
    assert metrics['assets'] - metrics['liabilities'] - metrics['equity'] == Decimal(current_amount)
    assert (current, prior) == original


def test_full_builder_balances_without_comparison_or_source_rewrites():
    company = next(c for c in sync.ACTIVE_COMPANIES if c.code == 'SMI')
    deposit = account(amount='-125.25')
    cash = account('101-00-00', amount='125.25', category=1, description='CASH')
    cash['account_index'] = 1
    original = copy.deepcopy([deposit, cash])
    result = sync.build_company_payloads(company,
        [{'year': 2026, 'period': 12, 'start': '2026-12-01', 'end': '2026-12-31'}],
        {(2026, 12): [deposit, cash]})[0]['payload']['statement']
    assert result['kpis']['assets'] == '125.25000'
    assert result['kpis']['liabilities'] == '125.25000'
    assert result['kpis']['equity'] == '0.00000'
    assert result['bridge_controls']['passed']
    assert result['comparison']['available'] is False
    rows = result['presentation']['balance_sheet']
    assert all(r['values']['prior_balance'] is None for r in rows)
    assert next(r for r in rows if r.get('account_number') == '108')['parent_id'] == 'current_liabilities'
    assert [deposit, cash] == original


def test_actual_gl_helper_reconciles_reporting_sign_with_unchanged_gp_raw():
    import json
    import subprocess
    from pathlib import Path
    company = next(c for c in sync.ACTIVE_COMPANIES if c.code == 'SMI')
    cases = []
    for amount in ('-125.25', '40.50'):
        report = sync._presentation(company, [account(amount=amount)], [])
        cases.append(next(r for r in report['balance_sheet'] if r.get('account_number') == '108'))
    code = r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');global.window={};
vm.runInThisContext(fs.readFileSync('scripts/gl_drilldown.js','utf8'));
const {expectedSummary,matchesStatement}=window.FinancialGL;
for(const row of CASES){
 const expected=expectedSummary(row.detail);
 const balanceSign=['current_liabilities','long_term_liabilities','equity','equity_distributions','current_earnings'].includes(row.parent_id)?-1:1;
 assert.equal(balanceSign,-1);
 assert.equal(matchesStatement({debit:expected.debit,credit:expected.credit,ending_balance:expected.ending},
   {expected,balance:true,balanceSign,snapshotValue:row.values.current_balance}),true);
 assert.equal(expected.ending,Number(row.detail[0].ytd_debit)-Number(row.detail[0].ytd_credit));
}
""".replace('CASES', json.dumps(cases))
    run = subprocess.run(['node', '-e', code], cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True, timeout=15)
    assert run.returncode == 0, run.stdout + run.stderr


def test_customer_deposit_provenance_preserves_leasehold_override():
    assert sync.MAPPING_VERSION == '4.1.3'
    assert sync.MAPPING_SPEC['balance_account_overrides'] == {'SMI': {'191': 'accumulated_depreciation'}}
    expected = {code: ['108-00-00'] for code in DEPOSIT_COMPANIES}
    expected['UUFGO'].append('206-00-00')
    assert sync.MAPPING_SPEC['customer_deposit_accounts'] == expected
