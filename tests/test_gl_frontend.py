"""Local Edge verification; mocked transport is not a signed-in backend test."""
import csv
import io
import json
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = Path('C:/Users/jonj/OneDrive/Hermes/Documents/Financial GL Drilldown Investigation')

@pytest.fixture
def page():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        page = browser.new_page(accept_downloads=True)
        page.set_content('<button id="trigger">Office Expense</button><select id="companySelect"></select><select id="branchSelect"></select>')
        page.add_style_tag(path=str(ROOT / 'scripts/gl_drilldown.css'))
        page.add_script_tag(path=str(ROOT / 'scripts/gl_drilldown.js'))
        page.evaluate('''() => {
          window.calls=[]; window.delay=0; window.unavailable=false;
          window.report={meta:{company_code:'SOL',company_name:'360 Solutions LLC',fiscal_year:new Date().getFullYear(),fiscal_period:1},comparison:{fiscal_year:new Date().getFullYear()-1}};
          window.account={id:'office',row_type:'account',label:'Office Expense',account_number:'614-00-00',detail:[{account_index:77},{account_index:88},{account_index:77}],prior_detail:[{account_index:99}]};
          window.lines=Array.from({length:1001},(_,i)=>({source:'open',line_id:i,account_index:77,account_number:'614-00-00',trx_date:'2026-01-02',journal_entry:689747+i,source_document:'CMTRX',reference:i===0?'<img src=x onerror="window.pwned=true">':'Reference '+i,description:'Description',document_number:i===0?'=HYPERLINK("evil")':'DOC'+i,transaction_source:'GLTRX',debit:1,credit:0,voided:0}));
          window.client={rpc:async(name,args)=>{calls.push({name,...args});let rows=lines.filter(r=>!args.p_search||Object.values(r).some(v=>String(v).toLowerCase().includes(args.p_search.toLowerCase())));const response={data:{available:!unavailable,status:'not_covered',as_of:'frozen-fixture',rows:rows.slice(args.p_offset,args.p_offset+args.p_limit),total_count:lines.length,filtered_count:rows.length,debit:1001,credit:0,net:1001,beginning_balance:null,ending_balance:null,matched:true,next_offset:args.p_offset+args.p_limit<rows.length?args.p_offset+args.p_limit:null}};if(delay)await new Promise(r=>setTimeout(r,delay));return response}};
          window.drawer=FinancialGL.mount({client,getReport:()=>report});document.getElementById('trigger').onclick=()=>drawer.open(account,'current_period',document.getElementById('trigger'));
        }''')
        yield page
        browser.close()

def test_paging_search_csv_and_safe_source_fields(page):
    page.click('#trigger')
    expect(page.locator('#gl-count')).to_contain_text('1–500 of 1001')
    assert page.evaluate('calls[0].p_accounts') == [77, 88]
    assert page.locator('#gl-rows img').count() == 0
    page.locator('.gl-journal').first.click()
    expect(page.locator('.gl-facts').first).to_be_visible()
    page.click('#gl-next')
    expect(page.locator('#gl-count')).to_contain_text('501–1000')
    page.click('#gl-next')
    expect(page.locator('#gl-count')).to_contain_text('1001–1001')
    expect(page.locator('#gl-next')).to_be_disabled()
    page.click('#gl-prev')
    expect(page.locator('#gl-count')).to_contain_text('501–1000')
    with page.expect_download() as download:
        page.click('#gl-export')
    rows = list(csv.reader(io.StringIO(Path(download.value.path()).read_text(encoding='utf-8-sig'))))
    assert len(rows) == 1002
    assert rows[1][9].startswith("'=HYPERLINK")
    page.fill('#gl-search', 'DOC1000')
    expect(page.locator('#gl-count')).to_contain_text('1–1 of 1 matching / 1001')
    expect(page.locator('#gl-summary')).to_contain_text('$1,001.00')
    assert page.evaluate('window.pwned') is None
    page.keyboard.press('Escape')
    expect(page.locator('dialog')).not_to_be_visible()
    expect(page.locator('#trigger')).to_be_focused()

def test_stale_selection_unavailable_prior_and_eligibility(page):
    assert page.evaluate("FinancialGL.eligible({...account,row_type:'subtotal'},'current_period')") is False
    assert page.evaluate("FinancialGL.eligible(account,'current_ytd')") is False
    assert page.evaluate("FinancialGL.eligible({...account,detail:[]},'current_period')") is False
    page.evaluate('delay=300')
    page.click('#trigger')
    page.evaluate("document.getElementById('companySelect').dispatchEvent(new Event('change'))")
    page.wait_for_timeout(400)
    expect(page.locator('dialog')).not_to_be_visible()
    assert page.locator('#gl-rows tr').count() == 0
    page.evaluate("delay=0; drawer.open(account,'prior_period',document.getElementById('trigger'))")
    expect(page.locator('#gl-count')).to_contain_text('1001')
    assert page.evaluate('calls.at(-1).p_accounts') == [99]
    page.evaluate("drawer.close();report.meta.fiscal_year=2020;drawer.open(account,'current_period',document.getElementById('trigger'))")
    expect(page.locator('#gl-status')).to_contain_text('unavailable for fiscal 2020')
    expect(page.locator('#gl-export')).to_be_disabled()

def test_mobile_and_no_invented_opening(page):
    page.set_viewport_size({'width':320,'height':700})
    page.click('#trigger')
    expect(page.locator('#gl-count')).to_contain_text('1001')
    expect(page.locator('#gl-summary')).not_to_contain_text('Beginning balance')
    assert page.evaluate("FinancialGL.eligible(account,'current_balance')") is True
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert page.locator('dialog').evaluate('(d)=>d.getBoundingClientRect().right<=innerWidth')
    assert page.locator('.gl-table-scroll').evaluate('(d)=>d.scrollWidth>d.clientWidth')
    page.keyboard.press('Escape')
    page.evaluate("unavailable=true")
    page.click('#trigger')
    expect(page.locator('#gl-status')).to_contain_text('GL detail unavailable: not_covered')
    expect(page.locator('#gl-export')).to_be_disabled()

def test_real_office_fixture_and_statement_integration(page):
    if not (EVIDENCE/'office_expense_jan2026.json').exists():
        pytest.skip('Private frozen financial fixture unavailable')
    data=json.loads((EVIDENCE/'office_expense_jan2026.json').read_text())
    lines=[]
    for r in data['rows']:
        lines.append({**r,'trx_date':r['TRXDATE'],'journal_entry':r['JRNENTRY'],'debit':r['DEBITAMT'],'credit':r['CRDTAMNT'],'voided':r['VOIDED'],'account_index':77,'account_number':'614-00-00'})
    page.evaluate('(rows)=>{lines=rows;client.rpc=async(n,a)=>{calls.push(a);return {data:{available:true,rows:lines,total_count:10,filtered_count:10,debit:992.91,credit:.01,net:992.90,matched:true,as_of:"frozen real extract",next_offset:null}}}}',lines)
    page.click('#trigger')
    expect(page.locator('#gl-summary')).to_contain_text('$992.90')
    expect(page.locator('#gl-summary')).to_contain_text('$992.91')
    expect(page.locator('#gl-count')).to_contain_text('1–10 of 10')
    assert page.locator('.gl-journal').count()==10
    page.keyboard.press('Escape')
    html=(ROOT/'index.html').read_text(encoding='utf-8').replace('initialize();','/* isolated frozen-data harness */')
    def route(request):
        path=request.request.url.split('http://financial.local/')[-1].split('?',1)[0]
        if path=='': request.fulfill(body=html,content_type='text/html')
        elif path=='vendor/supabase-2.49.1.min.js': request.fulfill(body='window.supabase={createClient:()=>({auth:{onAuthStateChange:()=>{}}})}',content_type='text/javascript')
        else:
            file=ROOT/path
            if file.is_file(): request.fulfill(path=str(file))
            else: request.abort()
    page.route('http://financial.local/**',route)
    page.goto('http://financial.local/')
    statement=json.loads((EVIDENCE/'sol_january_statement.json').read_text())
    page.evaluate('(payload)=>{state.report=normalizeReport(payload);renderStatements();}',statement)
    assert page.locator('[data-gl-key="current_period"]').count()>0
    assert page.locator('[data-gl-key="current_ytd"]').count()==0
    assert page.locator('.subtotal-row [data-gl-key]').count()==0
    assert page.locator('.section-row [data-gl-key]').count()==0
    assert page.locator('[data-gl-key="current_period"][aria-label*="office" i]').count()>0
    page.evaluate('(rows)=>{SB.rpc=async(n,args)=>{window.actualGLArgs=args;return {data:{available:true,rows,total_count:10,filtered_count:10,debit:992.91,credit:.01,net:992.90,matched:true,as_of:"frozen real extract",next_offset:null}}};document.getElementById("application").classList.remove("hidden");document.getElementById("authGate").classList.add("hidden");}',lines)
    page.locator('[data-gl-key="current_period"][aria-label*="office" i]').click()
    expect(page.locator('#gl-count')).to_contain_text('1–10 of 10')
    assert page.evaluate('actualGLArgs.p_accounts') == [77]
    assert page.evaluate('actualGLArgs.p_year') == 2026
    assert page.evaluate('actualGLArgs.p_period') == 1


def test_export_rejects_truncation_and_request_errors(page):
    page.click('#trigger')
    expect(page.locator('#gl-count')).to_contain_text('1001')
    downloaded=[]
    page.on('download',lambda download:downloaded.append(download))
    page.evaluate("client.rpc=async()=>({data:{available:true,rows:lines.slice(0,500),total_count:1001,filtered_count:1001,next_offset:null}})")
    page.click('#gl-export')
    expect(page.locator('#gl-status')).to_contain_text('Incomplete export; no file downloaded')
    assert not downloaded
    page.evaluate("client.rpc=async()=>({error:{message:'Access denied'}})")
    page.fill('#gl-search','test')
    expect(page.locator('#gl-status')).to_contain_text('GL detail could not be loaded: Access denied')
    expect(page.locator('#gl-export')).to_be_disabled()
    assert page.locator('#gl-rows tr').count()==0
