from test_statement_layout import run_js

def test_statement_headers_readable_without_filter_buttons():
    run_js("""
const r={meta:{company_name:'Test',fiscal_year:2026,fiscal_period:10},comparison:{},income:[],balance:[],full_year:{available:12,missing:[],keys:Array.from({length:12},(_,i)=>'month_'+(i+1)).concat('year_total'),headers:['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec','Year total']}};
const w=FinancialWorkbook.buildFinancialWorkbook(r,{month:'October'});
for(const name of ['Income Statement','Balance Sheet']){const s=w.getWorksheet(name);assert(!s.autoFilter);assert.equal(s.getCell('B6').alignment.horizontal,'center');assert.equal(s.getCell('B6').font.size,11);assert(s.getRow(6).height>=28)}
assert(w.getWorksheet('Account Detail').autoFilter);
""")
