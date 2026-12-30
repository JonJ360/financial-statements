"""SMI leasehold depreciation is a contra-asset, not PP&E cost."""
import copy
from decimal import Decimal
from scripts import financial_sync as sync


def account(number='191-00-00',amount='-873691.51',category=9):
    value=Decimal(amount)
    return sync.map_account_row(dict(account_index=347,account_number=number,
        account_description='ACCUM DEPREC - LEASEHOLD IMPROVEMENTS',posting_type=0,
        typical_balance=1,category=category,category_description='Property, Plant and Equipment',
        period_debit=0,period_credit=0,ytd_debit=max(value,0),ytd_credit=max(-value,0)))


def test_smi_leasehold_accumulated_depreciation_section():
    assert sync._balance_section(account(),'SMI')=='accumulated_depreciation'


def test_correction_does_not_reclassify_other_companies_or_leasehold_cost():
    assert sync._balance_section(account(),'SFAB')=='property_plant_equipment'
    assert sync._balance_section(account('165-00-00'),'SMI')=='property_plant_equipment'
    assert sync._balance_section(account('1910-00-00'),'SMI')=='property_plant_equipment'
    assert sync._balance_section(account(category=10),'SMI')=='accumulated_depreciation'


def test_consolidated_and_branch_current_prior_negative_balances_preserved():
    company=next(c for c in sync.ACTIVE_COMPANIES if c.code=='SMI')
    for segment in ['00','01','02','03']:
        current=[account('191-00-'+segment),account('165-00-'+segment,'1193476.43')]
        prior=[account('191-00-'+segment,'-810776.35'),account('165-00-'+segment,'1193476.43')]
        baseline=copy.deepcopy((current,prior))
        statements=[sync._presentation(company,current,prior),sync._branch_statements(company,current,prior,[],[],True)[segment]['presentation']]
        for statement in statements:
            rows=statement['balance_sheet'];by_id={r['id']:r for r in rows}
            dep=[r for r in rows if r.get('account_number')=='191']
            assert len(dep)==1 and dep[0]['parent_id']=='accumulated_depreciation'
            assert dep[0]['values']=={'current_balance':'-873691.51000','prior_balance':'-810776.35000'}
            assert dep[0]['detail'][0]['account_index']==347
            assert by_id['property_plant_equipment']['values']['current_balance']=='1193476.43000'
            assert by_id['accumulated_depreciation']['values']['current_balance']=='-873691.51000'
            assert by_id['total_assets']['values']['current_balance']=='319784.92000'
        assert (current,prior)==baseline


def test_mapping_provenance_identifies_scoped_override():
    assert sync.MAPPING_VERSION == "4.1.3"
    assert sync.MAPPING_SPEC['balance_account_overrides']=={'SMI':{'191':'accumulated_depreciation'}}
