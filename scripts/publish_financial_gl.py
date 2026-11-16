"""Publish reconciled account-month GL payloads with existing role providers.

Default extracts only the current fiscal month for every active company. Initial
backfill: --all-years (fixed rolling three years; no old financial history deletion).
Use --year/--period for bounded repairs. No new schedule or credentials are created.
"""
from __future__ import annotations
import argparse
import datetime as dt
import json
import time
from pathlib import Path
try:
    from scripts.financial_gl import COMPANIES, extract_month, validate_scope
    from scripts.financial_sync import connect_company
    from scripts.publish_financials import rpc, load_credentials, validate_credentials
except ModuleNotFoundError:
    from financial_gl import COMPANIES, extract_month, validate_scope
    from financial_sync import connect_company
    from publish_financials import rpc, load_credentials, validate_credentials

DEFAULT_CREDENTIALS = Path(r'C:\Users\jonj\AppData\Local\hermes\arcrm\credentials\current-ar.json')


def publish_month(envelope, as_of, ingest, promoter, operator, rpc_call=rpc):
    p = envelope['payload']
    coords = {'p_company': p['company'], 'p_year': p['year'], 'p_period': p['period']}
    # Read-back proves idempotent reuse: unchanged payload never crosses network again.
    before = rpc_call(*operator, 'financial_gl_verify_month', coords)
    if before and before.get('sha256') == envelope['sha256']:
        return {'company':p['company'],'year':p['year'],'period':p['period'],'status':'unchanged','sha256':envelope['sha256']}
    rpc_call(*ingest, 'financial_gl_stage_month', {'p_canonical':envelope['canonical'],'p_sha256':envelope['sha256'],'p_as_of':as_of})
    rpc_call(*promoter, 'financial_gl_promote_month', {**coords,'p_sha256':envelope['sha256']})
    after = rpc_call(*operator, 'financial_gl_verify_month', coords)
    if not after or after.get('sha256') != envelope['sha256'] or int(after.get('account_count',-1)) != len(p['accounts']):
        raise RuntimeError('GL publication read-back mismatch')
    return {'company':p['company'],'year':p['year'],'period':p['period'],'status':'published','sha256':envelope['sha256']}


def refresh_gl(companies=None, periods=None, credentials=None):
    today = dt.date.today()
    companies = companies or sorted(COMPANIES)
    periods = periods or [(today.year,today.month)]
    credentials = credentials or load_credentials(DEFAULT_CREDENTIALS)
    validate_credentials(credentials)
    credentials = [(credentials['supabase_url'],credentials['publishable_key'],credentials[key]) for key in ('current_ar_ingestion_key','current_ar_promotion_key','operator_verification_key')]
    result = []
    for company in companies:
        connection = connect_company(COMPANIES[company])
        try:
            connection.timeout = 90
            for year,period in periods:
                validate_scope(company,year,period)
                as_of = dt.datetime.now(dt.timezone.utc).isoformat()
                payload = extract_month(connection,company,year,period)
                result.append(publish_month(payload,as_of,*credentials))
        finally:
            connection.close()
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--company',action='append',choices=sorted(COMPANIES))
    parser.add_argument('--year',type=int)
    parser.add_argument('--period',type=int)
    parser.add_argument('--all-years',action='store_true')
    parser.add_argument('--hourly',action='store_true',help='Current/previous month plus one rotating historical month (36-hour coverage)')
    parser.add_argument('--credentials',type=Path,default=DEFAULT_CREDENTIALS)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args(argv)
    now=dt.date.today()
    if args.all_years and (args.year or args.period): parser.error('--all-years cannot combine with month selection')
    if bool(args.year)!=bool(args.period): parser.error('--year and --period required together')
    if args.hourly and (args.all_years or args.year or args.period): parser.error('--hourly cannot combine with other scope selection')
    periods=[(year,period) for year in range(now.year-2,now.year+1) for period in range(1,13)] if args.all_years else ([(args.year,args.period)] if args.year else None)
    if args.hourly:
        scope=[(year,period) for year in range(now.year-2,now.year+1) for period in range(1,13)]
        previous=now.replace(day=1)-dt.timedelta(days=1)
        periods=sorted({(now.year,now.month),(previous.year,previous.month),scope[int(dt.datetime.now(dt.timezone.utc).timestamp()//3600)%36]})
    started=time.monotonic()
    result=refresh_gl(args.company,periods,load_credentials(args.credentials))
    report={'months':len(result),'published':sum(r['status']=='published' for r in result),'unchanged':sum(r['status']=='unchanged' for r in result),'seconds':round(time.monotonic()-started,2),'results':result}
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='results'}))
    return 0

if __name__=='__main__':
    raise SystemExit(main())
