import unittest
from decimal import Decimal
from scripts import financial_gl as gl


class FinancialGLTests(unittest.TestCase):
    def test_reconcile_and_opening(self):
        rows = [dict(source='GL20000', line_id=1, account_index=77, account_number='614-00-00', trx_date='2026-01-02', journal_entry=1, source_document='GJ', reference='', description='', document_number='', transaction_source='', debit='992.91', credit='0.01', voided=False)]
        summaries = [dict(account_index=77, period=0, debit='100', credit='10'), dict(account_index=77, period=1, debit='992.91', credit='.01')]
        payload = gl.build_month('SOL', 2026, 1, rows, summaries)
        account = payload['accounts']['77']
        self.assertEqual(Decimal(account['beginning_balance']), Decimal(90))
        self.assertEqual(Decimal(account['ending_balance']), Decimal('1082.90'))
        self.assertEqual(account['rows'], rows)
        self.assertEqual(gl.envelope(payload)['sha256'], gl.envelope(payload)['sha256'])
        bad = [dict(summaries[1], debit='993.91', credit='1.01')]
        with self.assertRaisesRegex(ValueError, 'reconciliation'):
            gl.build_month('SOL', 2026, 1, rows, bad)


    def test_duplicate_identity_and_missing_summary_rejected(self):
        row = dict(source='GL20000',line_id=1,account_index=77,trx_date='2026-01-01',journal_entry=1,debit='1',credit='0')
        summary = [dict(account_index=77,period=1,debit='2',credit='0')]
        with self.assertRaisesRegex(ValueError,'duplicate'):
            gl.build_month('SOL',2026,1,[row,row],summary)
        with self.assertRaisesRegex(ValueError,'absent'):
            gl.build_month('SOL',2026,1,[row],[])

    def test_scope_and_hash(self):
        for args in [('SOL',2023,1),('BAD',2026,1),('SOL',2026,0),('SOL',2026,13)]:
            with self.assertRaises(ValueError): gl.validate_scope(*args,current_year=2026)
        one=gl.envelope({'b':2,'a':1})
        self.assertEqual(one['sha256'],gl.envelope({'a':1,'b':2})['sha256'])
        self.assertNotEqual(one['sha256'],gl.envelope({'a':1,'b':3})['sha256'])

    def test_publisher_skips_unchanged_and_checks_readback(self):
        from scripts.publish_financial_gl import publish_month
        payload=gl.envelope({'company':'SOL','year':2026,'period':1,'accounts':{}})
        calls=[]
        def unchanged(*args):
            calls.append(args[3]); return {'sha256':payload['sha256'],'account_count':0}
        result=publish_month(payload,'2026-11-16T12:00:00Z',('url','pk','i'),('url','pk','p'),('url','pk','o'),unchanged)
        self.assertEqual(result['status'],'unchanged')
        self.assertEqual(calls,['financial_gl_verify_month'])
        calls.clear()
        def fresh(*args):
            name=args[3];calls.append(name)
            if name=='financial_gl_verify_month':
                return {} if len(calls)==1 else {'sha256':payload['sha256'],'account_count':0}
            return payload['sha256']
        self.assertEqual(publish_month(payload,'2026-11-16T12:00:00Z',('u','pk','i'),('u','pk','p'),('u','pk','o'),fresh)['status'],'published')
        self.assertEqual(calls,['financial_gl_verify_month','financial_gl_stage_month','financial_gl_promote_month','financial_gl_verify_month'])


    def test_hourly_gl_runs_even_if_statements_unchanged_and_fails_closed(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from scripts import hourly_refresh as hourly
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            with patch.object(hourly,'LOCK_FILE',root/'lock'),patch.object(hourly,'STATUS_LOG',root/'status.json'):
                run=lambda args: json.dumps({'source_sha256':'same'})
                calls=[]
                def gl_ok(): calls.append('gl'); return {'published':1}
                self.assertTrue(hourly.refresh(run,lambda:'same',gl_ok))
                self.assertEqual(calls,['gl'])
                self.assertEqual(json.loads((root/'status.json').read_text())['gl']['published'],1)
                def gl_bad(): raise RuntimeError('schema unavailable')
                with self.assertRaisesRegex(RuntimeError,'schema unavailable'):
                    hourly.refresh(run,lambda:'same',gl_bad)
                self.assertFalse(json.loads((root/'status.json').read_text())['ok'])
                self.assertFalse((root/'lock').exists())


if __name__ == '__main__':
    unittest.main()
