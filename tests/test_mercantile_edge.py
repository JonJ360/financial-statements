"""Opt-in Edge export test using private frozen data; no live login/backend."""
import json
import os
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.getenv('MERCANTILE_EDGE_VERIFY') != '1', reason='Opt-in private Mercantile Edge verification')
def test_mercantile_edge_exports_and_reset():
    from playwright.sync_api import sync_playwright
    import openpyxl
    import fitz
    fixture=Path(os.environ['MERCANTILE_FIXTURE'])
    periods=json.loads(fixture.read_text(encoding='utf8'))['periods']
    payload=next(p['payload'] for p in periods if p['fiscal_year']==2026 and p['fiscal_period']==10)
    output=Path(os.environ['MERCANTILE_OUTPUT']);output.mkdir(parents=True,exist_ok=True)
    errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge',headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1100},accept_downloads=True)
        page.on('pageerror',lambda e:errors.append(str(e)))
        def route_request(route):
            if route.request.url.endswith('/rest/v1/rpc/financial_statement_period'):
                november=next(p['payload'] for p in periods if p['fiscal_year']==2026 and p['fiscal_period']==11)
                route.fulfill(json=november);return
            if not route.request.url.startswith('http://financial.local/'):
                route.abort();return
            relative=route.request.url.split('http://financial.local/',1)[1] or 'index.html'
            target=ROOT/relative
            if target.is_file():
                route.fulfill(path=str(target),content_type='text/html' if relative.endswith('.html') else 'text/css' if relative.endswith('.css') else 'application/javascript')
            else:route.fulfill(status=404,body='Not found')
        page.route('**/*',route_request)
        page.goto('http://financial.local/')
        page.wait_for_function("!$('authGate').classList.contains('hidden')")
        assert page.locator('#incomeLayoutFilter').is_hidden()
        page.evaluate("""payload=>{
            state.periodPayload=payload;
            $('companySelect').innerHTML='<option value="DMERC">Dilworth Mercantile</option><option value="SMI">SMI</option>';
            $('companySelect').disabled=false;
            $('yearSelect').innerHTML='<option value="2026">2026</option>';
            $('monthSelect').innerHTML='<option data-year="2026" data-period="10">October</option><option data-year="2026" data-period="11">November</option>';
            $('monthSelect').disabled=false;
            showApplication({user:{email:'Offline frozen GP snapshot verification'}});
            populateBranches();applyBranch();
        }""",payload)
        assert page.locator('#incomeLayoutSelect').input_value()=='standard'
        standard=page.evaluate('JSON.stringify(state.report)')
        page.select_option('#incomeLayoutSelect','property')
        assert page.evaluate('state.incomeLayout')=='property'
        assert page.locator('#incomeBody [data-row-id="mercantile_cam"]').count()==1
        page.locator('#incomeBody [data-category="mercantile_cam"]').click()
        assert 'INSURANCE LIABILITY ETC' in page.locator('#drilldownBody').inner_text()
        assert page.locator('#incomeBody [data-gl-row="other_operating_expenses:account:612-00-00"]').count()>0
        report=page.evaluate('({income:FinancialWorkbook.traditionalRows(state.report.income),balance:FinancialWorkbook.traditionalRows(state.report.balance)})')
        page.locator('#statements').scroll_into_view_if_needed()
        page.screenshot(path=str(output/'Mercantile property operating layout October 2026.png'))
        for selector,extension in [('#downloadExcel','xlsx'),('#downloadPdf','pdf')]:
            with page.expect_download() as pending:page.click(selector)
            pending.value.save_as(str(output/('Mercantile property operating layout October 2026.'+extension)))
        workbook=openpyxl.load_workbook(output/'Mercantile property operating layout October 2026.xlsx')
        keys={'income':['current_period','current_ytd','prior_period','prior_ytd'],'balance':['current_balance','prior_balance']}
        for kind,title in [('income','Income Statement'),('balance','Balance Sheet')]:
            for i,row in enumerate(report[kind],7):
                assert workbook[title].cell(i,1).value.strip()==row['label']
                for j,key in enumerate(keys[kind],2):
                    value=row.get('values',{}).get(key)
                    assert workbook[title].cell(i,j).value==(None if value is None else float(value))
        workbook.close()
        with fitz.open(output/'Mercantile property operating layout October 2026.pdf') as pdf:
            text='\n'.join(p.get_text() for p in pdf)
            for label in ['Total CAM Expenses','Total Apartment Expenses','Total Depreciation & Interest','Total Other Operating Expenses','October 2026','October 2025']:assert label in text,label
            assert 'Accrual Basis' not in text and 'Unaudited' not in text
            pdf[0].get_pixmap().save(output/'Mercantile property operating layout PDF first page.png')
            pdf_pages=len(pdf)
        page.select_option('#incomeLayoutSelect','standard')
        assert page.evaluate('JSON.stringify(state.report)')==standard
        page.select_option('#incomeLayoutSelect','property')
        # Actual company change event clears the selected presentation.
        page.select_option('#companySelect','SMI',force=True)
        assert page.locator('#incomeLayoutFilter').is_hidden()
        assert page.evaluate('state.incomeLayout')=='standard'
        # Re-load frozen data locally, then actual year-change event resets it.
        page.evaluate("""payload=>{$('companySelect').value='DMERC';state.periodPayload=payload;populateBranches();applyBranch()}""",payload)
        page.select_option('#incomeLayoutSelect','property')
        page.evaluate("""()=>{$('monthSelect').innerHTML='<option value="10" data-year="2026" data-period="10">October</option><option value="11" data-year="2026" data-period="11">November</option>';$('monthSelect').disabled=false}""")
        page.select_option('#monthSelect','11')
        page.wait_for_function('()=>state.report?.meta.fiscal_period===11')
        assert page.evaluate('state.incomeLayout')=='standard'
        page.select_option('#incomeLayoutSelect','property')
        page.locator('#yearSelect').dispatch_event('change')
        assert page.evaluate('state.incomeLayout')=='standard'
        page.evaluate("""payload=>{state.periodPayload=payload;populateBranches();applyBranch()}""",payload)
        page.select_option('#incomeLayoutSelect','property')
        page.evaluate('clearFinancialData()')
        assert page.evaluate('state.incomeLayout')=='standard'
        assert page.locator('#incomeLayoutFilter').is_hidden()
        assert not errors,errors
        (output/'mercantile-edge-receipt.json').write_text(json.dumps({'browser':browser.version,'offline_frozen_source':str(fixture),'period':'2026-10','pdf_pages':pdf_pages,'xlsx_all_statement_cells_exact':True,'company_year_month_logout_reset':True,'standard_restored_exactly':True,'page_errors':errors,'live_auth_tested':False},indent=2),encoding='utf8')
        browser.close()
