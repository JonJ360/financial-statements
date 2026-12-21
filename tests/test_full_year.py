from test_statement_layout import run_js


def test_income_view_without_payload_preserves_pending_month_request():
    run_js("""
state.periodPayload=null;state.requestId=41;state.incomeView='monthly';
const pendingMonthToken=state.requestId;
$('incomeViewSelect').value='yearly';
(async()=>{
 await changeIncomeView();
 assert.equal(state.requestId,pendingMonthToken,'pending month request must remain valid');
 assert.equal(state.incomeView,'monthly');
 assert.equal($('incomeViewSelect').value,'monthly');
})().catch(error=>{console.error(error);process.exitCode=1;});
""")


def test_private_full_year_company_branch_property_scopes():
    import json
    import os
    from pathlib import Path
    import pytest
    path = Path(os.environ.get('FINANCIAL_YEAR_FIXTURE', 'missing-private-year-fixture.json'))
    if not path.exists():
        pytest.skip('Optional bounded private full-year fixture not configured')
    run_js('const fixture=JSON.parse(fs.readFileSync('+json.dumps(str(path))+",'utf8'));"+"""
global.FullYearIncome=require('./scripts/full_year.js');
let scopes=0;
for(const code of ['SMI','OPAT','DMERC','SOL']){
 const periods=fixture.periods.filter(p=>p.company_code===code&&p.fiscal_year===2026).sort((a,b)=>a.fiscal_period-b.fiscal_period);
 assert.equal(periods.length,12);const before=JSON.stringify(periods);
 const branches=['',...Object.entries(periods[0].payload.statement.branches||{}).filter(([id,b])=>b.selectable!==false).map(([id])=>id)];
 for(const branch of branches){
  const reports=periods.map(period=>normalizeReport(period,branch));const annual=FullYearIncome.build(reports);assert.equal(annual.available,12);
  for(const row of annual.rows){const expected=reports.reduce((sum,report)=>sum+Number(report.income.find(r=>r.id===row.id)?.values?.current_period||0),0);if(row.row_type!=='heading')assert(Math.abs(row.values.year_total-expected)<.00001);}
  state.periodPayload=periods[0];state.yearPayloads=periods;state.incomeView='yearly';$('branchSelect').value=branch;global.Chart=class{destroy(){}};
  applyBranch();assert.equal(state.report.meta.branch_code,branch);assert.deepEqual(state.report.balance,reports[0].balance);assert.deepEqual(state.report.income,annual.rows);
  state.incomeView='monthly';applyBranch();assert.deepEqual(state.report,reports[0]);scopes++;
 }
 assert.equal(JSON.stringify(periods),before);
}
assert(scopes>4);console.log('Verified company/branch/property scopes: '+scopes);
""")


def test_full_year_screen_exports_and_standard_restoration():
    run_js("""
global.FullYearIncome=require('./scripts/full_year.js');
const monthly=[{id:'a',row_type:'account',level:1,label:'Account',values:{current_period:5,current_ytd:50}}];
const annual=FullYearIncome.build(Array.from({length:12},()=>({income:monthly})));
state.report={meta:{fiscal_year:2026,fiscal_period:1},comparison:{},income:annual.rows,balance:[],full_year:annual};
assert(html.includes('id="incomeViewSelect"'));
const screen=statementRows(annual.rows,'income');assert.equal((screen.match(/<td class="num/g)||[]).length,13);assert(!screen.includes('data-gl-row'));
const wb=FinancialWorkbook.buildFinancialWorkbook(state.report,{month:'January'}),sheet=wb.getWorksheet('Income Statement');
assert.equal(sheet.getCell(6,14).value,'Year total');assert.equal(sheet.getCell(7,14).value,60);
assert.equal(pdfRows(annual.rows,'income')[0].year_total,'$60');
state.report={income:monthly};assert.equal((statementRows(monthly,'income').match(/<td class="num/g)||[]).length,4);
assert(html.includes('V2.15'));
""")


def test_full_year_balance_only_pdf_retains_portrait_and_dynamic_footers():
    from pathlib import Path
    html = (Path(__file__).parents[1] / 'index.html').read_text(encoding='utf8')
    assert "const annual=state.report.full_year&&$('pdfStatementSelect').value!=='balance'" in html
    assert "doc.internal.pageSize.getHeight()" in html
    assert "Unavailable months:" in html


def test_full_year_activity_union_null_zero_and_immutability():
    run_js("""
const FullYear=require('./scripts/full_year.js');
const row=(id,n,parent_id='s')=>({id,parent_id,row_type:id==='s'?'section':'account',level:id==='s'?0:1,label:id,values:{current_period:n,current_ytd:999}});
const months=Array.from({length:12},(_,i)=>({income:[row('s',i+1),row('a',i+1)]}));
months[1].income.splice(2,0,row('b',7));const before=JSON.stringify(months);
const complete=FullYear.build(months);assert.equal(complete.rows.find(r=>r.id==='a').values.year_total,78);
assert.equal(complete.rows.find(r=>r.id==='b').values.month_1,0);assert.equal(complete.rows.find(r=>r.id==='b').values.month_2,7);
assert.equal(complete.rows.find(r=>r.id==='b').values.year_total,7);assert.equal(JSON.stringify(months),before);
months[5]=null;const partial=FullYear.build(months);assert.equal(partial.available,11);
assert.equal(partial.rows.find(r=>r.id==='b').values.month_6,null);assert.equal(partial.rows.find(r=>r.id==='a').values.year_total,null);
assert.equal(partial.keys.length,13);assert.equal(partial.headers[12],'Year total (incomplete)');
""")
