"""Check drawer expected balances against the actual saved statement mapper."""
from pathlib import Path
import json
import os
import tempfile
import subprocess
ROOT=Path(__file__).resolve().parents[1]


def test_actual_snapshot_bs_raw_and_display_mapping():
    code=r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');global.window={};
vm.runInThisContext(fs.readFileSync('scripts/gl_drilldown.js','utf8'));
const {expectedSummary,matchesStatement}=window.FinancialGL;
const snapshot=JSON.parse(fs.readFileSync(process.env.GL_BS_MAPPING_FIXTURE,'utf8'));
let checked=0,creditNormal=0,multiAccount=0;
const sign=p=>['current_liabilities','long_term_liabilities','equity','equity_distributions','current_earnings'].includes(p)?-1:1;
function walk(value){
 if(Array.isArray(value)){value.forEach(walk);return;}
 if(!value||typeof value!=='object')return;
 if(value.row_type==='account'&&value.values&&value.values.current_balance!==undefined){
  for(const [key,detailsKey] of [['current_balance','detail'],['prior_balance','prior_detail']]){
   const detail=value[detailsKey]||[];if(!detail.length||!window.FinancialGL.eligible(value,key))continue;
   const expected=expectedSummary(detail);assert(expected&&expected.ending!==null,value.id+' missing source amounts');
   const data={debit:expected.debit,credit:expected.credit,ending_balance:expected.ending};
   const selection={expected,balance:true,balanceSign:sign(value.parent_id),snapshotValue:value.values[key]};
   assert.equal(matchesStatement(data,selection),true,value.id+' '+key+' raw YTD does not match displayed balance');
   assert.equal(matchesStatement({...data,ending_balance:data.ending_balance+1},selection),false,value.id+' correction accepted');
   if(detail.some(x=>Number(x.typical_balance)===1))creditNormal++;
   if(detail.length>1)multiAccount++;
   checked++;
  }
 }
 for(const child of Object.values(value))walk(child);
}
walk(snapshot.periods);assert(checked>1000);assert(creditNormal>100);assert(multiAccount>0);
console.log(JSON.stringify({checked,creditNormal,multiAccount,raw_YTD_and_statement_display_equal:true}));
"""
    # Reduce the saved GP snapshot before handing it to Node; the full snapshot
    # can exceed V8's single-string limit because it includes every scoped view.
    snapshot=json.loads((ROOT/'data/financial-statements.json').read_text(encoding='utf-8'))
    rows=[]
    def collect(value):
        if isinstance(value,list):
            for child in value: collect(child)
        elif isinstance(value,dict):
            if value.get('row_type')=='account' and 'current_balance' in value.get('values',{}):
                fields=('account_index','period_debit','period_credit','ytd_debit','ytd_credit','typical_balance')
                rows.append({**{k:value.get(k) for k in ('row_type','id','parent_id','values')},**{k:[{f:d.get(f) for f in fields} for d in value.get(k,[])] for k in ('detail','prior_detail')}})
                return
            for child in value.values(): collect(child)
    collect(snapshot['periods']);del snapshot
    with tempfile.TemporaryDirectory(prefix='gl-mapping-',dir=os.environ.get('TMPDIR')) as folder:
        fixture=Path(folder)/'balance-rows.json';fixture.write_text(json.dumps({'periods':rows}),encoding='utf-8')
        run=subprocess.run(['node','-e',code],cwd=ROOT,env={**os.environ,'GL_BS_MAPPING_FIXTURE':str(fixture)},text=True,capture_output=True,timeout=45)
    assert run.returncode==0,run.stdout+run.stderr
    print(run.stdout)
