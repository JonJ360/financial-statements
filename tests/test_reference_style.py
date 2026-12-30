"""Reference report styling: real exporter contracts and complete fitted tables."""
from test_statement_layout import run_js


def test_reference_pdf_uses_one_complete_measured_table():
    run_js(r"""
state.report={meta:{company_code:'SMI',company_name:'Materials',fiscal_year:2026},comparison:{},income:[],balance:[]};
for(let i=0;i<84;i++)state.report.income.push({id:'i'+i,row_type:i===83?'subtotal':'account',level:1,label:'Account '+i,values:{current_period:i,current_ytd:i*2,prior_period:-i,prior_ytd:i*3}});
const tables=[],texts=[];let pages=1;
let instances=0;window.jspdf={jsPDF:function(){const main=instances++===0;return {lastAutoTable:{finalY:700},addPage(){pages++},setLineHeightFactor(){},autoTable(o){if(main)tables.push(o);o.didDrawPage?.()},text(t){texts.push(t)},splitTextToSize(t){return [t]},setFont(){},setFontSize(){},setTextColor(){},setDrawColor(){},setLineWidth(){},line(){},rect(){},internal:{pageSize:{getWidth:()=>612,getHeight:()=>792}},getNumberOfPages(){return main?pages:1},setPage(){},save(){},getTextWidth(){return 100}}}};
$('pdfStatementSelect').value='income';$('includeGraphs').checked=false;
downloadPdfFile();
assert.equal(tables.length,1);assert.equal(tables[0].body.length,84);
assert(tables[0].startY<=95,'compact centered header must leave room for dense statement');
assert.equal(tables[0].styles.textColor,0);assert.equal(tables[0].styles.lineWidth,0);
assert(!texts.some(t=>String(t).includes('Confidential')));
assert.equal(tables[0].columns[0].header,'');
assert(tables[0].styles.fontSize>=7.5);
""")

def test_reference_workbook_plain_rules_and_single_page_setup():
    run_js("""
const rows=[{id:'a',row_type:'account',label:'Cash',values:{current_period:11,current_balance:11}},{id:'total_assets',row_type:'subtotal',label:'Total Assets',values:{current_period:11,current_balance:11}}];
const report={meta:{company_name:'Company',fiscal_year:2026},income:rows,balance:rows};
const wb=FinancialWorkbook.buildFinancialWorkbook(report,{month:'December'});
for(const name of ['Income Statement','Balance Sheet']){
 const sheet=wb.getWorksheet(name);
 assert.equal(sheet.pageSetup.fitToHeight,1);assert.equal(sheet.pageSetup.orientation,'portrait');
 assert.equal(sheet.getCell('A1').alignment.horizontal,'center');
 assert.equal(sheet.getCell('A6').value,'');
 assert(!sheet.getCell('B6').fill.fgColor,'no colored header bar');
 assert(!sheet.getCell('A8').border?.top,'no label-column rules');
 assert.equal(sheet.getCell('B8').border.bottom.style,'double');
 assert(!sheet.autoFilter);
}
assert(wb.getWorksheet('Account Detail').autoFilter);
""")

def test_screen_uses_plain_reference_report_without_changing_drilldowns():
    run_js("""
assert(html.includes('/* Reference statement presentation */'));
assert(html.includes('.statement-panel th{background:#fff'));
assert(html.includes('.statement-panel .section-row td.num{border-top:1px solid #000}'));
assert(html.includes('.statement-panel .subtotal-row td.num{border-top:1px solid #000;border-bottom:3px double #000}'));
assert(html.includes('data-gl-row='));assert(html.includes('data-category='));
""")

def test_statement_header_stack_orders_company_statement_date_and_scope():
    run_js("""
const header=html.split('class="statement-report-header"')[1].split('class="table-wrap"')[0];
assert(header.indexOf('id="reportCompanyName"')<header.indexOf('id="statementHeading"'));
assert(header.indexOf('id="statementHeading"')<header.indexOf('id="reportPeriodLine"'));
assert(header.includes('id="reportScopeLine"'));
""")

def test_actual_pdf_engine_fits_84_rows_preserves_numbers_and_rejects_overflow():
    run_js("""
window.atob=global.atob;window.btoa=global.btoa;
const {jsPDF}=require('./vendor/jspdf-2.5.2.min.js');
require('./vendor/jspdf-autotable-3.8.4.min.js').applyPlugin(jsPDF);
window.jspdf={jsPDF};
state.report={meta:{fiscal_year:2026},comparison:{}};
const columns=[{header:'',dataKey:'label'},...['current_period','current_ytd','prior_period','prior_ytd'].map(dataKey=>({header:dataKey,dataKey}))];
const rows=Array.from({length:84},(_,i)=>({row_type:i===83?'subtotal':'account',label:'Account '+i,current_period:'$123,456',current_ytd:'$1,234,567',prior_period:'($123,456)',prior_ytd:'$9,876,543'}));
const before=JSON.stringify(rows),doc=new jsPDF({unit:'pt',format:'letter'});
doc.setLineHeightFactor(1.05);
const fit=pdfStatementFit(doc,rows,columns,84);assert(fit.fontSize>=7.5);
doc.autoTable(pdfTableOptions(rows,columns,fit,84));
assert.equal(doc.getNumberOfPages(),1);assert.equal(doc.lastAutoTable.body.length,84);
assert(doc.lastAutoTable.finalY<=764);assert.equal(JSON.stringify(rows),before);
assert.throws(()=>pdfStatementFit(doc,[...rows,...rows],columns,84),/density exceeds/);
""")
