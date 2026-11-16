"""Accounting guards around the real drawer helper functions (no transport)."""
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parents[1]

def test_statement_reconciliation_uses_both_amounts_and_bs_opening():
    code=r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');global.window={};
vm.runInThisContext(fs.readFileSync('scripts/gl_drilldown.js','utf8'));
const {expectedSummary,matchesStatement}=window.FinancialGL;
const expected=expectedSummary([{period_debit:'100',period_credit:'10',ending_balance:'1090'},{period_debit:'5',period_credit:'1',ending_balance:'54'}]);
assert.deepEqual(expected,{debit:105,credit:11,ending:1144});
assert.equal(matchesStatement({debit:'105',credit:'11',ending_balance:'1144'},{expected,balance:true,balanceSign:1,snapshotValue:1144}),true);
// Equal net does not excuse unequal debit and credit.
assert.equal(matchesStatement({debit:'106',credit:'12',ending_balance:'1144'},{expected,balance:false}),false);
// Prior-period correction changes the ending balance but not monthly activity.
assert.equal(matchesStatement({debit:'105',credit:'11',ending_balance:'1244'},{expected,balance:true,balanceSign:1,snapshotValue:1144}),false);
assert.equal(matchesStatement({debit:'105',credit:'11',ending_balance:'1244'},{expected,balance:false}),true);
assert.equal(expectedSummary([]),null);
assert.equal(expectedSummary([{account_index:77}]),null);
assert.equal(matchesStatement({debit:0,credit:0},{expected:null}),null);
console.log('independent debit/credit and balance-sheet ending controls passed');
"""
    run=subprocess.run(['node','-e',code],cwd=ROOT,text=True,capture_output=True,timeout=15)
    assert run.returncode==0,run.stdout+run.stderr


from test_gl_frontend import page  # Reuse the explicitly mocked transport fixture.


def test_balance_sheet_uses_statement_sign_without_altering_debit_credit(page):
    from playwright.sync_api import expect
    page.evaluate("""()=>{
      account.parent_id='current_liabilities';account.values={current_balance:'110'};
      account.detail=[{account_index:77,period_debit:'0',period_credit:'10',ending_balance:'-110'}];
      client.rpc=async()=>({data:{available:true,matched:true,rows:[],debit:'0',credit:'10',net:'-10',beginning_balance:'-100',ending_balance:'-110',total_count:0,filtered_count:0,next_offset:null,as_of:'synthetic-controls'}});
      drawer.open(account,'current_balance',document.getElementById('trigger'));
    }""")
    expect(page.locator('#gl-summary')).to_contain_text('Beginning balance$100.00')
    expect(page.locator('#gl-summary')).to_contain_text('Ending balance$110.00')
    expect(page.locator('#gl-summary')).to_contain_text('Monthly movement$10.00')
    expect(page.locator('#gl-summary')).to_contain_text('Debits$0.00')
    expect(page.locator('#gl-summary')).to_contain_text('Credits$10.00')
    expect(page.locator('#gl-summary')).to_contain_text('Matches selected statement')
    page.locator('#gl-close').click()
    page.evaluate("account.detail[0].ending_balance='-111';drawer.open(account,'current_balance',document.getElementById('trigger'))")
    expect(page.locator('#gl-summary')).to_contain_text('differs from the selected statement')
