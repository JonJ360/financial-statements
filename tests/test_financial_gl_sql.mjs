import {pathToFileURL} from 'node:url';
import path from 'node:path';
import fs from 'node:fs';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
const {PGlite}=await import(pathToFileURL(path.join(process.env.PGLITE_PACKAGE,'dist/index.js')));
const repo=process.env.FINANCIAL_REPO.replace(/\\/g,'/');
const db=new PGlite();
await db.exec(`create role dashboard_user;create role anon;create role authenticated;create role service_role bypassrls;create role ar_current_ingest;create role ar_current_promoter;create role ar_current_operator;
create schema auth;grant usage on schema auth to public;
create function auth.uid() returns uuid language sql as $$select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;
create function auth.role() returns text language sql as $$select current_setting('request.jwt.claim.role',true)$$;
alter default privileges in schema public grant all on tables to anon,authenticated,service_role;`);
await db.exec(fs.readFileSync(repo+'/supabase/migrations/202611160001_financial_gl_detail.sql','utf8'));
await db.exec(fs.readFileSync(repo+'/supabase/migrations/202611160002_financial_gl_consistent_read_snapshot.sql','utf8'));
const readSnapshots=(await db.query("select proname,provolatile from pg_proc where proname in ('financial_gl_detail','financial_gl_verify_month') order by proname")).rows;
assert.equal(readSnapshots.length,2);assert.ok(readSnapshots.every(x=>x.provolatile==='s'),'Every nested read must use the calling statement snapshot');
const hash=x=>crypto.createHash('sha256').update(x).digest('hex');
const row={source:'GL20000',line_id:1,account_index:77,account_number:'614-00-00',trx_date:'2026-01-02',journal_entry:23,source_document:'GJ',reference:'100%_literal',description:'office',document_number:'',transaction_source:'GL',debit:'992.91',credit:'0.01',voided:true};
const payload={company:'SOL',year:2026,period:1,accounts:{77:{rows:[row],debit:'992.91',credit:'0.01',beginning_balance:'90',ending_balance:'1082.90'}}};
async function role(r){await db.exec('reset role');await db.query("select set_config('request.jwt.claim.role',$1,false)",[r]);await db.exec('set role '+r);}
async function stage(p=payload){let canonical=JSON.stringify(p);await role('ar_current_ingest');return (await db.query('select financial_gl_stage_month($1,$2,$3) h',[canonical,hash(canonical),'2026-11-16T12:00:00Z'])).rows[0].h;}
// Synthetic expired GL coordinates exercise retention without touching statement history.
await db.exec(`insert into public.financial_gl_month values('SOL',2023,1,'expired',now());
insert into public.financial_gl_account values('SOL',2023,1,77,'{"rows":[]}'::jsonb);
insert into public.financial_gl_stage values('SOL',2023,1,repeat('0',64),'{}'::jsonb,now());`);
let h=await stage();await role('ar_current_promoter');await db.query('select financial_gl_promote_month($1,$2,$3,$4)',['SOL',2026,1,h]);
await db.exec('reset role');
assert.equal((await db.query('select count(*)::int n from public.financial_gl_stage')).rows[0].n,0,'Consumed staging payloads must not duplicate serving data');
for(const table of ['financial_gl_month','financial_gl_account','financial_gl_stage'])assert.equal((await db.query('select count(*)::int n from '+table+' where year=2023')).rows[0].n,0,'Expired GL history must be pruned');
await role('ar_current_operator');let verify=(await db.query("select financial_gl_verify_month('SOL',2026,1) v")).rows[0].v;assert.equal(verify.sha256,h);assert.equal(verify.account_count,1);
await role('authenticated');await assert.rejects(db.query("select financial_gl_detail('SOL',2026,1,array[77])"));
await db.query("select set_config('request.jwt.claim.sub','b605d98f-498e-4a94-94cf-e055ed2b5fcc',false)");
const detail=async(search='',offset=0,limit=500,accounts=[77])=>(await db.query('select financial_gl_detail($1,$2,$3,$4,$5,$6,$7) v',['SOL',2026,1,accounts,offset,limit,search])).rows[0].v;
let d=await detail();assert.equal(d.available,true);assert.equal(d.debit,992.91);assert.equal(d.credit,.01);assert.equal(d.beginning_balance,90);assert.equal(d.ending_balance,1082.90);assert.equal(d.rows[0].voided,true);assert.equal(d.total_count,1);assert.equal((await detail('%_')).filtered_count,1);assert.equal((await detail('%%%%')).filtered_count,0);assert.equal((await detail('',0,500,[999])).available,false);await assert.rejects(detail('',0,501));await assert.rejects(detail('',-1));
for(const r of ['anon','authenticated','service_role','ar_current_ingest','ar_current_promoter','ar_current_operator']){
 await role(r);
 for(const table of ['financial_gl_stage','financial_gl_month','financial_gl_account']){
  await assert.rejects(db.query('select * from '+table));await assert.rejects(db.query('truncate '+table));
 }
 if(r!=='ar_current_ingest') await assert.rejects(db.query('select financial_gl_stage_month($1,$2,$3)',[JSON.stringify(payload),h,'2026-11-16']));
}
let bad=structuredClone(payload);bad.accounts[77].debit='993.91';bad.accounts[77].credit='1.01';await assert.rejects(stage(bad));
bad=structuredClone(payload);bad.accounts[77].rows.push(row);await assert.rejects(stage(bad));
bad=structuredClone(payload);bad.year=2023;await assert.rejects(stage(bad));
h=await stage();await role('ar_current_promoter');await db.query("select financial_gl_promote_month('SOL',2026,1,$1)",[h]);await db.exec('reset role');assert.equal((await db.query('select count(*)::int n from financial_gl_account')).rows[0].n,1);
if(process.env.GL_FIXTURE){
 const real=JSON.parse(fs.readFileSync(process.env.GL_FIXTURE,'utf8'));
 await role('ar_current_ingest');
 await db.query('select financial_gl_stage_month($1,$2,$3)',[real.canonical,real.sha256,'2026-11-16T12:01:00Z']);
 await role('ar_current_promoter');await db.query("select financial_gl_promote_month('SOL',2026,1,$1)",[real.sha256]);
 await role('ar_current_operator');const proof=(await db.query("select financial_gl_verify_month('SOL',2026,1) v")).rows[0].v;
 assert.equal(proof.accounts['77'].count,10);assert.equal(proof.accounts['77'].debit,992.91);assert.equal(proof.accounts['77'].credit,.01);
 await role('authenticated');const realDetail=await detail();assert.equal(realDetail.rows.length,10);assert.equal(realDetail.net,992.9);
 console.log(JSON.stringify({realSourceFixture:true,account:77,rows:10,debit:proof.accounts['77'].debit,credit:proof.accounts['77'].credit}));
}
console.log(JSON.stringify({passed:true,atomic_publication:true,exact_owner:true,all_role_table_denials:true,truncate_denied:true,service_role_denied:true,dual_amount_reconciliation:true,void_retained:true,literal_search:true,scope_caps:true,idempotent:true,stable_snapshot_reads:true,consumed_stage_removed:true,rolling_retention:true}));
await db.close();
