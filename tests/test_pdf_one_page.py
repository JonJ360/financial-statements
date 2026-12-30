"""Monthly statements are no longer split at an arbitrary thirty rows."""
from test_statement_layout import run_js


def test_complete_monthly_statements_are_sent_to_one_table_each():
    run_js(r"""
state.report={meta:{company_code:'REB',company_name:'360 Sales LLC',fiscal_year:2026},comparison:{},income:[],balance:[]};
for(let i=0;i<40;i++){
 state.report.income.push({id:'i'+i,row_type:'account',label:'Income account '+i,values:{current_period:i,current_ytd:i*2,prior_period:-i,prior_ytd:i*3}});
 state.report.balance.push({id:'b'+i,row_type:'account',label:'Balance account '+i,values:{current_balance:i,prior_balance:-i}});
}
const before=JSON.stringify(state.report),tables=[];
let pages=1;
let instances=0;window.jspdf={jsPDF:function(){const main=instances++===0;return {
 lastAutoTable:{finalY:700},addPage(){pages++},autoTable(o){if(main)tables.push(o);o.didDrawPage?.()},
 text(){},splitTextToSize(t){return [t]},setFont(){},setFontSize(){},setTextColor(){},setDrawColor(){},setLineWidth(){},line(){},rect(){},
 internal:{pageSize:{getWidth:()=>612,getHeight:()=>792}},getNumberOfPages(){return main?pages:1},setPage(){},save(){},getTextWidth(){return 100}
}}};
$('pdfStatementSelect').value='both';$('includeGraphs').checked=false;
downloadPdfFile();
assert.equal(tables.length,2,'Each entire statement must use one fitted table, not thirty-row chunks');
assert.equal(pages,2);assert.equal(tables[0].body.length,40);assert.equal(tables[1].body.length,40);
assert.equal(tables[0].columnStyles.current_period.cellWidth,81,'Measured and rendered numeric widths must match');
assert.equal(JSON.stringify(state.report),before);
""")
