"""Optional Mercantile presentation: no source/accounting changes."""
import json
import os
from pathlib import Path
import pytest
from test_statement_layout import run_js


def test_mercantile_classification_preservation_and_scope():
    run_js("""
const layout=require('./scripts/mercantile_layout.js');
const account=(number,label)=>({id:'other_operating_expenses:account:'+number,parent_id:'other_operating_expenses',row_type:'account',level:1,account_number:number,label,values:{current_period:'1.23000',current_ytd:'2.34000',prior_period:'-0.10000',prior_ytd:'0.00000'},detail:[{account_index:7}],prior_detail:[{account_index:8}]});
const accounts=[account('606-00-00','DEPRECIATION'),account('623-00-00','INTEREST'),account('612-00-00','INSURANCE'),account('619-00-00','TAX'),account('609-00-00','CAM - HEAT'),account('628-00-00','APT - IT'),account('620-00-00','TELEPHONE'),account('999-00-00','SCAM UNKNOWN')];
const report={meta:{company_code:'DMERC'},income:[{id:'revenue',row_type:'section',level:0,label:'Revenue',values:{}},{id:'other_operating_expenses_heading',row_type:'heading',level:0,label:'Other Operating Expenses',values:{}},{id:'other_operating_expenses',row_type:'section',level:0,label:'Other Operating Expenses',values:{}},...accounts,{id:'net_income',row_type:'subtotal',values:{current_period:12}}],balance:[],totals:{net_income:12},comparison:{fiscal_year:2025}};
const before=JSON.stringify(report),out=layout.apply(report,'property');
assert.equal(JSON.stringify(report),before);
assert.strictEqual(layout.apply(report,'standard'),report);
assert.strictEqual(layout.apply({...report,meta:{company_code:'SMI'}},'property').income,report.income);
assert.strictEqual(out.balance,report.balance);assert.strictEqual(out.totals,report.totals);assert.strictEqual(out.comparison,report.comparison);
assert.equal(out.income[0].id,'revenue');
const expected=['mercantile_depreciation_interest','mercantile_depreciation_interest','mercantile_cam','mercantile_cam','mercantile_cam','mercantile_apartment','mercantile_other','mercantile_other'];
accounts.forEach((r,i)=>{const actual=out.income.find(x=>x.id===r.id);assert.equal(actual.parent_id,expected[i]);assert.deepEqual({...actual,parent_id:r.parent_id},r);assert.strictEqual(actual.detail,r.detail);assert.strictEqual(actual.values,r.values)});
assert.deepEqual(out.income.find(r=>r.id==='net_income'),report.income.at(-1));
assert.equal(out.income.filter(r=>r.row_type==='account').length,accounts.length);
""")


def test_mercantile_selector_reset_and_standard_default():
    run_js("""
global.MercantileLayout=require('./scripts/mercantile_layout.js');
assert.equal(state.incomeLayout,'standard');
assert(html.includes('id="incomeLayoutSelect"'));assert(html.includes('scripts/mercantile_layout.js'));
$('companySelect').value='DMERC';syncIncomeLayout();assert.equal($('incomeLayoutFilter').hidden,false);assert.equal($('incomeLayoutSelect').disabled,true);
state.incomeLayout='property';resetIncomeLayout();assert.equal(state.incomeLayout,'standard');assert.equal($('incomeLayoutSelect').value,'standard');
$('companySelect').value='SMI';syncIncomeLayout();assert.equal($('incomeLayoutFilter').hidden,true);
state.incomeLayout='property';clearReportOnly();assert.equal(state.incomeLayout,'standard');
assert(html.includes("$('incomeLayoutSelect').addEventListener('change'"));
assert(html.includes('buildFinancialWorkbook(state.report'));
assert(html.includes('rows:state.report.income'));
""")


def test_real_mercantile_periods_screen_pdf_and_excel():
    fixture=Path(os.environ.get('MERCANTILE_FIXTURE', 'C:/Users/jonj/AppData/Local/hermes/cache/scratch/mercantile-periods.json'))
    if not fixture.exists():
        pytest.skip('Private 72-period fixture not present; extract locally outside repository')
    output=run_js("const fixture=JSON.parse(fs.readFileSync("+json.dumps(str(fixture))+",'utf8'));"+"""
const layout=require('./scripts/mercantile_layout.js');let accounts=0;
for(const p of fixture.periods){
const standard=normalizeReport(p),before=JSON.stringify(standard),out=layout.apply(standard,'property');
assert.equal(JSON.stringify(standard),before);
assert.strictEqual(layout.apply(standard,'standard'),standard);
const originalAccounts=standard.income.filter(r=>r.row_type==='account');
assert.equal(out.income.filter(r=>r.row_type==='account').length,originalAccounts.length);
assert.equal(new Set(out.income.map(r=>r.id)).size,out.income.length);
for(const row of originalAccounts){const actual=out.income.find(r=>r.id===row.id);assert.deepEqual({...actual,parent_id:row.parent_id},row);accounts++}
for(const row of standard.income.filter(r=>r.row_type==='subtotal'))assert.deepEqual(out.income.find(r=>r.id===row.id),row);
for(const key of layout.VALUE_KEYS){
const sum=out.income.filter(r=>r.row_type==='section'&&r.id.startsWith('mercantile_')).reduce((s,r)=>s+Number(r.values[key]),0);
assert(Math.abs(sum-Number(standard.income.find(r=>r.id==='other_operating_expenses').values[key]))<.00001);
}
assert.deepEqual(out.balance,standard.balance);assert.deepEqual(out.totals,standard.totals);assert.deepEqual(out.comparison,standard.comparison);
const ordered=FinancialWorkbook.traditionalRows(out.income),pdf=pdfRows(out.income,'income'),screen=statementRows(out.income,'income');
const wb=FinancialWorkbook.buildFinancialWorkbook(out,{month:'Period '+p.fiscal_period}),sheet=wb.getWorksheet('Income Statement');
ordered.forEach((r,i)=>{assert.equal(pdf[i].label.trim(),r.label);assert.equal(String(sheet.getCell(i+7,1).value).trim(),r.label);layout.VALUE_KEYS.forEach((k,c)=>assert.equal(sheet.getCell(i+7,c+2).value,r.values?.[k]==null?null:Number(r.values[k])));assert(screen.includes('data-row-id="'+r.id+'"'))});
}
assert.equal(fixture.periods.length,72);console.log(JSON.stringify({periods:fixture.periods.length,accounts,columns:4}));
""")
    print(output)
