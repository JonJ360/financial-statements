-- These read-only functions must assemble metadata, totals and rows from the
-- calling statement's single MVCC snapshot, even during concurrent promotion.
-- STABLE functions retain that snapshot for all nested SELECTs. No grants change.
begin;
alter function public.financial_gl_detail(text,integer,integer,integer[],integer,integer,text) stable;
alter function public.financial_gl_verify_month(text,integer,integer) stable;
commit;
