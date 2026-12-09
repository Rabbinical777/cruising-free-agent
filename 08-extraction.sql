-- 08-extraction.sql  (run once in the Supabase SQL Editor, after 07)
-- Claude proposes listings from discovered pages. Nothing here is student-visible:
-- an administrator still has to check each one and click Verify and publish.

create table if not exists public.cr_extraction_log (
  discovery_id uuid primary key references public.bursary_discoveries(id) on delete cascade,
  attempted_at timestamptz not null default now(),
  outcome      text not null,
  n_drafts     integer not null default 0,
  model        text
);

create table if not exists public.cr_extracted_drafts (
  id              uuid primary key default gen_random_uuid(),
  discovery_id    uuid not null references public.bursary_discoveries(id) on delete cascade,
  source_url      text not null,
  title           text not null check (length(title) between 3 and 300),
  provider        text not null check (length(provider) between 2 and 200),
  funding_type    text not null default 'bursary' check (funding_type in ('bursary','scholarship','grant','loan','other')),
  official_url    text not null check (official_url ~ '^https://' and length(official_url) <= 2000),
  application_url text check (application_url is null or application_url ~ '^https://'),
  closing_date    date,
  closing_quote   text,
  amount_text     text,
  fields_of_study text[] not null default '{}',
  description     text,
  evidence_quote  text not null,
  page_status     text not null default 'unknown' check (page_status in ('open','closed','unknown')),
  admin_status    text not null default 'pending' check (admin_status in ('pending','accepted','rejected')),
  opportunity_id  uuid,
  model           text,
  extracted_at    timestamptz not null default now(),
  unique (discovery_id, title)
);

alter table public.cr_extraction_log enable row level security;
alter table public.cr_extracted_drafts enable row level security;
-- No policies: students and anonymous visitors cannot read or write these tables.
-- The checker uses the service role key; administrators use the functions below.
revoke all on public.cr_extraction_log from anon, authenticated;
revoke all on public.cr_extracted_drafts from anon, authenticated;

create or replace function public.cr_admin_extracted()
returns setof public.cr_extracted_drafts language plpgsql security definer set search_path = '' as $$
begin
  if auth.uid() is null or not public.cr_is_admin() then
    raise exception 'Administrator access required'; end if;
  return query select * from public.cr_extracted_drafts
    where admin_status = 'pending'
    order by (case when page_status = 'open' then 0 when page_status = 'unknown' then 1 else 2 end), closing_date nulls last, extracted_at desc
    limit 500;
end $$;

create or replace function public.cr_admin_mark_draft(p_id uuid, p_status text, p_opportunity uuid default null)
returns void language plpgsql security definer set search_path = '' as $$
begin
  if auth.uid() is null or not public.cr_is_admin() then
    raise exception 'Administrator access required'; end if;
  if p_status not in ('accepted','rejected','pending') then raise exception 'Invalid status'; end if;
  update public.cr_extracted_drafts
     set admin_status = p_status, opportunity_id = coalesce(p_opportunity, opportunity_id)
   where id = p_id;
  if not found then raise exception 'Unknown suggestion'; end if;
  insert into public.cr_audit_log(actor, action, target_type, target_id)
  values (auth.uid(), 'mark_suggestion_' || p_status, 'suggestion', p_id::text);
end $$;

revoke all on function public.cr_admin_extracted() from public, anon;
revoke all on function public.cr_admin_mark_draft(uuid, text, uuid) from public, anon;
grant execute on function public.cr_admin_extracted() to authenticated;
grant execute on function public.cr_admin_mark_draft(uuid, text, uuid) to authenticated;
