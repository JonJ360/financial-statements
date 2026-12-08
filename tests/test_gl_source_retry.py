"""Source read fences survive concurrent GP posting without weakening controls."""
import datetime as dt
import pytest
from unittest.mock import Mock, patch
from scripts import financial_gl as gl


def summary(amount):
    return [dict(account_index=77, period=1, debit=amount, credit='0')]


def detail(amount):
    return [dict(source='GL20000', line_id=1, account_index=77,
                 account_number='614-00-00', trx_date=dt.date(2026, 1, 2),
                 journal_entry=1, debit=amount, credit='0', voided=False)]


def test_concurrent_posting_restarts_all_three_reads_before_returning():
    connection = object()
    responses = [summary('1'), detail('1'), summary('2'),
                 summary('2'), detail('2'), summary('2')]
    with patch.object(gl, 'query', side_effect=responses) as query, \
         patch('time.sleep') as sleep:
        result = gl.extract_month(connection, 'SOL', 2026, 1)
    assert result['payload']['accounts']['77']['debit'] == '2'
    assert result['payload']['accounts']['77']['rows'][0]['debit'] == '2'
    assert [c.args[1] for c in query.call_args_list] == [gl.SUMMARY_SQL, gl.DETAIL_SQL, gl.SUMMARY_SQL] * 2
    assert all(c.args[0] is connection for c in query.call_args_list)
    assert sleep.call_count == 1
    assert sleep.call_args.args == (1,)
    assert all(c.args[2] == (2026, 1, 2026, 1) for c in query.call_args_list)


def test_stable_source_has_no_added_reads_or_hash_changes():
    with patch.object(gl, 'query', side_effect=[summary('2'), detail('2'), summary('2')]) as query, patch('time.sleep') as sleep:
        result = gl.extract_month(object(), 'SOL', 2026, 1)
    rows = detail('2'); rows[0]['trx_date'] = '2026-01-02'
    assert result == gl.envelope(gl.build_month('SOL', 2026, 1, rows, summary('2')))
    assert query.call_count == 3
    sleep.assert_not_called()


def test_last_allowed_attempt_can_succeed():
    responses = [summary('1'), detail('1'), summary('2'), summary('2'), detail('2'), summary('3'), summary('3'), detail('3'), summary('3')]
    with patch.object(gl, 'query', side_effect=responses) as query, patch('time.sleep') as sleep:
        result = gl.extract_month(object(), 'SOL', 2026, 1)
    assert result['payload']['accounts']['77']['debit'] == '3'
    assert query.call_count == 9
    assert [c.args for c in sleep.call_args_list] == [(1,), (2,)]


def test_continuously_moving_source_is_bounded_and_never_published():
    from scripts import publish_financial_gl as publisher
    connection = Mock()
    credentials = {'supabase_url':'url','publishable_key':'pk','current_ar_ingestion_key':'i','current_ar_promotion_key':'p','operator_verification_key':'o'}
    responses = [summary('1'), detail('1'), summary('2')] * 3
    with patch.object(gl, 'query', side_effect=responses) as query, patch('time.sleep') as sleep, patch.object(publisher, 'connect_company', return_value=connection), patch.object(publisher, 'validate_credentials'), patch.object(publisher, 'publish_month') as publish:
        with pytest.raises(ValueError, match=r'after 3 attempts \(SOL 2026-01\)'):
            publisher.refresh_gl(['SOL'], [(2026, 1)], credentials)
    assert query.call_count == 9
    assert [c.args for c in sleep.call_args_list] == [(1,), (2,)]
    publish.assert_not_called()
    connection.close.assert_called_once()


@pytest.mark.parametrize('boundary', [0, 1, 2])
def test_sql_errors_are_not_retried(boundary):
    responses = [summary('2'), detail('2'), summary('2')][:boundary] + [RuntimeError('SQL unavailable')]
    with patch.object(gl, 'query', side_effect=responses) as query, patch('time.sleep') as sleep:
        with pytest.raises(RuntimeError, match='SQL unavailable'):
            gl.extract_month(object(), 'SOL', 2026, 1)
    assert query.call_count == boundary + 1
    sleep.assert_not_called()


def test_stable_but_unreconciled_source_still_fails_immediately():
    with patch.object(gl, 'query', side_effect=[summary('2'), detail('1'), summary('2')]) as query, patch('time.sleep') as sleep:
        with pytest.raises(ValueError, match='debit/credit reconciliation failed'):
            gl.extract_month(object(), 'SOL', 2026, 1)
    assert query.call_count == 3
    sleep.assert_not_called()


def test_scope_rejection_precedes_reads_and_retries():
    with patch.object(gl, 'query') as query, patch('time.sleep') as sleep:
        with pytest.raises(ValueError, match='outside active-company'):
            gl.extract_month(object(), 'BAD', 2026, 1)
    query.assert_not_called()
    sleep.assert_not_called()
