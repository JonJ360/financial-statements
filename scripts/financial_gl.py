"""Bounded read-only GP GL extraction; no source writes and no secret output."""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import json
import time
from decimal import Decimal
from pathlib import Path
try:
    from scripts.financial_sync import ACTIVE_COMPANIES, connect_company
    from scripts.publish_financials import canonical_json
except ModuleNotFoundError:
    from financial_sync import ACTIVE_COMPANIES, connect_company
    from publish_financials import canonical_json

COMPANIES = {c.code: c for c in ACTIVE_COMPANIES}


def validate_scope(company, year, period, current_year=None):
    now = current_year or dt.date.today().year
    if company not in COMPANIES or type(year) is not int or year not in range(now-2, now+1) or type(period) is not int or not 1 <= period <= 12:
        raise ValueError('outside active-company / rolling three-year / monthly scope')


def money(value):
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError('nonfinite money')
    return result


def build_month(company, year, period, rows, summaries):
    validate_scope(company, year, period)
    accounts = {}
    for row in summaries:
        key = str(int(row['account_index']))
        a = accounts.setdefault(key, {'rows': [], 'debit': Decimal(0), 'credit': Decimal(0), 'beginning_balance': Decimal(0)})
        if int(row['period']) < period:
            a['beginning_balance'] += money(row['debit'])-money(row['credit'])
        elif int(row['period']) == period:
            a['debit'] += money(row['debit']); a['credit'] += money(row['credit'])
    identities = set()
    for row in rows:
        identity = row['source'], int(row['line_id'])
        if row['source'] not in ('GL20000', 'GL30000') or identity in identities:
            raise ValueError('duplicate/invalid source line identity')
        identities.add(identity)
        key = str(int(row['account_index']))
        if key not in accounts:
            raise ValueError('detail account absent from summary reconciliation')
        accounts[key]['rows'].append(row)
    for a in accounts.values():
        debit = sum((money(r['debit']) for r in a['rows']), Decimal(0))
        credit = sum((money(r['credit']) for r in a['rows']), Decimal(0))
        if debit != a['debit'] or credit != a['credit']:
            raise ValueError('debit/credit reconciliation failed')
        a['ending_balance'] = a['beginning_balance'] + debit-credit
        a['rows'].sort(key=lambda r: (r['trx_date'], r['journal_entry'], r['source'], r['line_id']))
        for key in ('debit','credit','beginning_balance','ending_balance'):
            a[key] = str(a[key])
    return {'company': company, 'year': year, 'period': period, 'accounts': accounts}


def envelope(payload):
    text = canonical_json(payload)
    return {'payload': payload, 'canonical': text, 'sha256': hashlib.sha256(text.encode('utf-8')).hexdigest()}


def query(connection, sql, params):
    cursor = connection.cursor()
    try:
        cursor.execute(sql, params)
        names = [d[0] for d in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]
    finally:
        cursor.close()


SUMMARY_SQL = """
WITH s AS (
 SELECT ACTINDX,YEAR1,PERIODID,DEBITAMT,CRDTAMNT FROM dbo.GL10110
 WHERE Ledger_ID=1 AND YEAR1=? AND PERIODID BETWEEN 0 AND ?
 UNION ALL
 SELECT h.ACTINDX,h.YEAR1,h.PERIODID,h.DEBITAMT,h.CRDTAMNT FROM dbo.GL10111 h
 WHERE h.Ledger_ID=1 AND h.YEAR1=? AND h.PERIODID BETWEEN 0 AND ?
 AND NOT EXISTS (SELECT 1 FROM dbo.GL10110 c WHERE c.Ledger_ID=1 AND c.YEAR1=h.YEAR1 AND c.PERIODID=h.PERIODID AND c.ACTINDX=h.ACTINDX)
)
SELECT ACTINDX account_index,PERIODID period,SUM(DEBITAMT) debit,SUM(CRDTAMNT) credit
FROM s GROUP BY ACTINDX,PERIODID OPTION(MAXDOP 1)
"""
DETAIL_SQL = """
SELECT d.source,d.line_id,d.ACTINDX account_index,RTRIM(n.ACTNUMST) account_number,
 d.TRXDATE trx_date,d.JRNENTRY journal_entry,RTRIM(d.SOURCDOC) source_document,
 RTRIM(d.REFRENCE) reference,RTRIM(d.DSCRIPTN) description,RTRIM(d.ORDOCNUM) document_number,
 RTRIM(d.TRXSORCE) transaction_source,d.DEBITAMT debit,d.CRDTAMNT credit,d.VOIDED voided
FROM (
 SELECT 'GL20000' source,DEX_ROW_ID line_id,ACTINDX,TRXDATE,JRNENTRY,SOURCDOC,REFRENCE,DSCRIPTN,ORDOCNUM,TRXSORCE,DEBITAMT,CRDTAMNT,VOIDED
 FROM dbo.GL20000 WHERE Ledger_ID=1 AND OPENYEAR=? AND PERIODID=? AND PERIODID>0
 UNION ALL
 SELECT 'GL30000',DEX_ROW_ID,ACTINDX,TRXDATE,JRNENTRY,SOURCDOC,REFRENCE,DSCRIPTN,ORDOCNUM,TRXSORCE,DEBITAMT,CRDTAMNT,VOIDED
 FROM dbo.GL30000 WHERE Ledger_ID=1 AND HSTYEAR=? AND PERIODID=? AND PERIODID>0
) d LEFT JOIN dbo.GL00105 n ON n.ACTINDX=d.ACTINDX
ORDER BY d.ACTINDX,d.TRXDATE,d.JRNENTRY,d.source,d.line_id OPTION(MAXDOP 1)
"""


def extract_month(connection, company, year, period):
    validate_scope(company, year, period)
    # Retry only a moving source, never reconciliation or SQL errors. Each attempt
    # discards all prior reads and repeats the same full summary/detail fence.
    sort = lambda records: sorted(records, key=lambda r: (r['account_index'], r['period']))
    for attempt in range(3):
        summaries = query(connection, SUMMARY_SQL, (year,period,year,period))
        rows = query(connection, DETAIL_SQL, (year,period,year,period))
        after = query(connection, SUMMARY_SQL, (year,period,year,period))
        if sort(summaries) == sort(after):
            break
        if attempt == 2:
            raise ValueError(f'source summary changed during extraction after 3 attempts ({company} {year}-{period:02d}); retry next refresh')
        time.sleep(attempt + 1)
    for row in rows:
        row['trx_date'] = row['trx_date'].isoformat()[:10]
        row['debit'] = str(row['debit']); row['credit'] = str(row['credit'])
        row['voided'] = bool(row['voided'])
    return envelope(build_month(company, year, period, rows, summaries))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--company', required=True, choices=sorted(COMPANIES))
    parser.add_argument('--year', required=True, type=int)
    parser.add_argument('--period', required=True, type=int)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    validate_scope(args.company,args.year,args.period)
    connection = connect_company(COMPANIES[args.company])
    try:
        connection.timeout = 90
        result = extract_month(connection,args.company,args.year,args.period)
    finally:
        connection.close()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({'sha256':result['sha256'],'accounts':len(result['payload']['accounts'])}))
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
