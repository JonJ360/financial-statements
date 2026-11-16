-- Additive, bounded GL serving store. Does not modify financial statement history.
begin;
create table public.financial_gl_stage (
 company text not null, year integer not null, period integer not null,
 sha256 text not null check(sha256 ~ '^[0-9a-f]{64}$'), payload jsonb not null,
 as_of timestamptz not null, primary key(company,year,period)
);
create table public.financial_gl_month (
 company text not null, year integer not null, period integer not null,
 sha256 text not null, as_of timestamptz not null, primary key(company,year,period)
);
create table public.financial_gl_account (
 company text not null, year integer not null, period integer not null,
 account_index integer not null, payload jsonb not null,
 primary key(company,year,period,account_index),
 foreign key(company,year,period) references public.financial_gl_month
);
alter table public.financial_gl_stage enable row level security;
alter table public.financial_gl_stage force row level security;
alter table public.financial_gl_month enable row level security;
alter table public.financial_gl_month force row level security;
alter table public.financial_gl_account enable row level security;
alter table public.financial_gl_account force row level security;
revoke all on public.financial_gl_stage,public.financial_gl_month,public.financial_gl_account
 from public,anon,authenticated,service_role,ar_current_ingest,ar_current_promoter,ar_current_operator,dashboard_user;

create function public.financial_gl_scope(p_company text,p_year integer,p_period integer)
returns boolean language sql stable set search_path='' as $$
 select coalesce(p_company=any(array['BBMTS','DMERC','FFCAP','FTSOL','LPPAR','MILT','OLH','OPAT','OZAK1','OZDEV','RDSC','REB','RRCOF','RSS','SEAMX','SFAB','SOL','SPFAR','UNIFO','UUFGO','VGA','VPENG','SMI'])
 and p_year between extract(year from current_date)::int-2 and extract(year from current_date)::int
 and p_period between 1 and 12,false)
$$;
revoke all on function public.financial_gl_scope(text,integer,integer) from public,anon,authenticated,service_role;

create function public.financial_gl_stage_month(p_canonical text,p_sha256 text,p_as_of timestamptz)
returns text language plpgsql security definer set search_path='' as $$
declare v jsonb; a record; r jsonb; d numeric; c numeric; n integer; distinct_n integer;
begin
 if auth.role() is distinct from 'ar_current_ingest' then raise exception 'access denied' using errcode='42501'; end if;
 if p_canonical is null or octet_length(p_canonical)>32000000 or p_sha256 is null or p_sha256 !~ '^[0-9a-f]{64}$'
 or p_as_of is null or p_as_of>now()+interval '5 minutes' then raise exception 'invalid envelope'; end if;
 -- SHA-256 built into PostgreSQL; avoids dependence on extension schema placement.
 if encode(sha256(convert_to(p_canonical,'UTF8')),'hex')<>p_sha256 then raise exception 'hash mismatch'; end if;
 v:=p_canonical::jsonb;
 if not public.financial_gl_scope(v->>'company',(v->>'year')::int,(v->>'period')::int)
 or jsonb_typeof(v->'accounts') is distinct from 'object' then raise exception 'invalid scope/accounts'; end if;
 for a in select * from jsonb_each(v->'accounts') loop
  if a.key !~ '^[1-9][0-9]*$' or jsonb_typeof(a.value->'rows') is distinct from 'array'
   or not (a.value ?& array['debit','credit','beginning_balance','ending_balance'])
   or coalesce(a.value->>'debit','') !~ '^-?[0-9]+(\.[0-9]+)?$'
   or coalesce(a.value->>'credit','') !~ '^-?[0-9]+(\.[0-9]+)?$'
   or coalesce(a.value->>'beginning_balance','') !~ '^-?[0-9]+(\.[0-9]+)?$'
   or coalesce(a.value->>'ending_balance','') !~ '^-?[0-9]+(\.[0-9]+)?$'
   then raise exception 'invalid account'; end if;
  select coalesce(sum((x->>'debit')::numeric),0),coalesce(sum((x->>'credit')::numeric),0),count(*),count(distinct (x->>'source',x->>'line_id'))
   into d,c,n,distinct_n from jsonb_array_elements(a.value->'rows') x;
  if n<>distinct_n or d is distinct from (a.value->>'debit')::numeric or c is distinct from (a.value->>'credit')::numeric
   or (a.value->>'ending_balance')::numeric is distinct from (a.value->>'beginning_balance')::numeric+d-c
   then raise exception 'account reconciliation failed'; end if;
  for r in select * from jsonb_array_elements(a.value->'rows') loop
   if not (r ?& array['source','line_id','account_index','account_number','trx_date','journal_entry','source_document','reference','description','document_number','transaction_source','debit','credit','voided'])
    or (r->>'account_index')::int is distinct from a.key::int
    or coalesce(r->>'source','') not in ('GL20000','GL30000')
    or (r->>'line_id')::bigint is null or (r->>'trx_date')::date is null
    or coalesce(r->>'debit','') !~ '^-?[0-9]+(\.[0-9]+)?$' or coalesce(r->>'credit','') !~ '^-?[0-9]+(\.[0-9]+)?$'
    or (r->>'journal_entry')::bigint is null
    or jsonb_typeof(r->'voided') is distinct from 'boolean'
    then raise exception 'invalid detail row'; end if;
  end loop;
 end loop;
 if exists(select 1 from jsonb_each(v->'accounts') global_account cross join lateral jsonb_array_elements(global_account.value->'rows') global_row
 group by global_row->>'source',global_row->>'line_id' having count(*)>1) then raise exception 'duplicate source identity across accounts'; end if;
 insert into public.financial_gl_stage(company,year,period,sha256,payload,as_of)
 values(v->>'company',(v->>'year')::int,(v->>'period')::int,p_sha256,v,p_as_of)
 on conflict(company,year,period) do update set sha256=excluded.sha256,payload=excluded.payload,as_of=excluded.as_of
 where public.financial_gl_stage.as_of<=excluded.as_of;
 return p_sha256;
end $$;

create function public.financial_gl_promote_month(p_company text,p_year int,p_period int,p_sha256 text)
returns text language plpgsql security definer set search_path='' as $$
declare s public.financial_gl_stage%rowtype; old public.financial_gl_month%rowtype;
begin
 if auth.role() is distinct from 'ar_current_promoter' then raise exception 'access denied' using errcode='42501'; end if;
 if not public.financial_gl_scope(p_company,p_year,p_period) then raise exception 'invalid scope'; end if;
 perform pg_advisory_xact_lock(hashtextextended('financial_gl:'||p_company||':'||p_year||':'||p_period,0));
 select * into s from public.financial_gl_stage where company=p_company and year=p_year and period=p_period for update;
 if not found or s.sha256 is distinct from p_sha256 then raise exception 'stage hash mismatch'; end if;
 select * into old from public.financial_gl_month where company=p_company and year=p_year and period=p_period;
 if found and old.as_of>s.as_of then raise exception 'stale publication'; end if;
 insert into public.financial_gl_month values(p_company,p_year,p_period,p_sha256,s.as_of)
 on conflict(company,year,period) do update set sha256=excluded.sha256,as_of=excluded.as_of;
 if old.sha256 is distinct from p_sha256 then
  insert into public.financial_gl_account(company,year,period,account_index,payload)
  select p_company,p_year,p_period,a.key::int,a.value from jsonb_each(s.payload->'accounts') a
  on conflict(company,year,period,account_index) do update set payload=excluded.payload
  where public.financial_gl_account.payload is distinct from excluded.payload;
  delete from public.financial_gl_account a where a.company=p_company and a.year=p_year and a.period=p_period
   and not (s.payload->'accounts' ? a.account_index::text);
 end if;
 -- Drop the consumed stage so the serving population is not retained twice.
 delete from public.financial_gl_stage where company=p_company and year=p_year and period=p_period;
 -- Rolling retention applies ONLY to this new GL store, never statement history.
 delete from public.financial_gl_account where year<extract(year from current_date)::int-2;
 delete from public.financial_gl_month where year<extract(year from current_date)::int-2;
 delete from public.financial_gl_stage where year<extract(year from current_date)::int-2;
 return p_sha256;
end $$;

create function public.financial_gl_verify_month(p_company text,p_year int,p_period int)
returns jsonb language plpgsql security definer set search_path='' as $$
declare v jsonb;
begin
 if auth.role() is distinct from 'ar_current_operator' then raise exception 'access denied' using errcode='42501'; end if;
 select jsonb_build_object('sha256',m.sha256,'as_of',m.as_of,'account_count',
 (select count(*) from public.financial_gl_account a where a.company=p_company and a.year=p_year and a.period=p_period),
 'accounts',coalesce((select jsonb_object_agg(a.account_index::text,jsonb_build_object(
 'count',jsonb_array_length(a.payload->'rows'),'debit',(a.payload->>'debit')::numeric,'credit',(a.payload->>'credit')::numeric,
 'beginning_balance',(a.payload->>'beginning_balance')::numeric,'ending_balance',(a.payload->>'ending_balance')::numeric))
 from public.financial_gl_account a where a.company=p_company and a.year=p_year and a.period=p_period),'{}'::jsonb))
 into v from public.financial_gl_month m where m.company=p_company and m.year=p_year and m.period=p_period;
 return coalesce(v,'{}'::jsonb);
end $$;

create function public.financial_gl_detail(p_company text,p_year int,p_period int,p_accounts int[],p_offset int default 0,p_limit int default 500,p_search text default '')
returns jsonb language plpgsql security definer set search_path='' as $$
declare stamp timestamptz; ac integer; wanted integer; tc bigint; fc bigint; d numeric; c numeric; b numeric; e numeric; result jsonb; pat text;
begin
 if auth.uid() is distinct from 'b605d98f-498e-4a94-94cf-e055ed2b5fcc'::uuid then raise exception 'access denied' using errcode='42501'; end if;
 if p_offset is null or p_offset<0 or p_offset>2000000 or p_limit is null or p_limit<1 or p_limit>500
 or p_accounts is null or cardinality(p_accounts)<1 or cardinality(p_accounts)>500 or array_position(p_accounts,null) is not null
 or p_search is null or length(p_search)>200 then raise exception 'invalid pagination/account/search'; end if;
 select count(distinct x) into wanted from unnest(p_accounts) x;
 select m.as_of into stamp from public.financial_gl_month m where m.company=p_company and m.year=p_year and m.period=p_period;
 select count(*),coalesce(sum((a.payload->>'debit')::numeric),0),coalesce(sum((a.payload->>'credit')::numeric),0),
 coalesce(sum((a.payload->>'beginning_balance')::numeric),0),coalesce(sum((a.payload->>'ending_balance')::numeric),0)
 into ac,d,c,b,e from public.financial_gl_account a where a.company=p_company and a.year=p_year and a.period=p_period and a.account_index=any(p_accounts);
 if not public.financial_gl_scope(p_company,p_year,p_period) or stamp is null or ac<>wanted then
 return jsonb_build_object('available',false,'status','not_available','as_of',stamp,'rows','[]'::jsonb,'total_count',0,'filtered_count',0,'debit',null,'credit',null,'net',null,'beginning_balance',null,'ending_balance',null,'next_offset',null,'matched',false,'year',p_year,'period',p_period);
 end if;
 -- strpos implements literal, case-insensitive substring search: %, _ and backslash are not wildcards.
 pat:=lower(p_search);
 with lines as materialized (
 select r.value row from public.financial_gl_account a cross join lateral jsonb_array_elements(a.payload->'rows') r
 where a.company=p_company and a.year=p_year and a.period=p_period and a.account_index=any(p_accounts)
 ), filtered as materialized (select row from lines where pat='' or strpos(lower(concat_ws(' ',row->>'account_number',row->>'journal_entry',row->>'source_document',row->>'reference',row->>'description',row->>'document_number',row->>'transaction_source',row->>'trx_date')),pat)>0),
 paged as (select row from filtered order by row->>'trx_date',(row->>'journal_entry')::bigint,row->>'source',(row->>'line_id')::bigint offset p_offset limit p_limit)
 select (select count(*) from lines),(select count(*) from filtered),coalesce((select jsonb_agg(row) from paged),'[]'::jsonb) into tc,fc,result;
 return jsonb_build_object('available',true,'status','available','as_of',stamp,'rows',result,'total_count',tc,'filtered_count',fc,
 'debit',d,'credit',c,'net',d-c,'beginning_balance',b,'ending_balance',e,'next_offset',case when p_offset+p_limit<fc then p_offset+p_limit else null end,'matched',true,'year',p_year,'period',p_period);
end $$;

revoke all on function public.financial_gl_stage_month(text,text,timestamptz),public.financial_gl_promote_month(text,int,int,text),public.financial_gl_verify_month(text,int,int),public.financial_gl_detail(text,int,int,int[],int,int,text)
 from public,anon,authenticated,service_role,ar_current_ingest,ar_current_promoter,ar_current_operator,dashboard_user;
grant execute on function public.financial_gl_stage_month(text,text,timestamptz) to ar_current_ingest;
grant execute on function public.financial_gl_promote_month(text,int,int,text) to ar_current_promoter;
grant execute on function public.financial_gl_verify_month(text,int,int) to ar_current_operator;
grant execute on function public.financial_gl_detail(text,int,int,int[],int,int,text) to authenticated;
commit;
