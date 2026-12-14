-- 14-agent-listings.sql  (run once in the Supabase SQL Editor, after 07, 09 and 10)
-- For the search agent:
--  1. region ('south_africa' or 'abroad') on opportunities and on what students see.
--  2. cr_agent_publish(json): the ONLY way the agent adds a listing. Service role only.
--     It checks every field, always publishes as "potential", and never touches an existing listing.
--  3. cr_admin_new_this_week(): what the agent added recently, for your weekly review (admin only).
-- Removing an agent listing uses the existing Unpublish. The row stays, so the agent never re-adds it.
begin;

alter table public.bursary_opportunities add column if not exists region text not null default 'south_africa';
alter table public.cr_verified_items     add column if not exists region text not null default 'south_africa';
alter table public.bursary_opportunities add column if not exists auto_added_at timestamptz;
alter table public.cr_verified_items     add column if not exists auto_added_at timestamptz;
alter table public.bursary_opportunities drop constraint if exists bursary_opportunities_region_check;
alter table public.bursary_opportunities add constraint bursary_opportunities_region_check check (region in ('south_africa','abroad'));
alter table public.cr_verified_items drop constraint if exists cr_verified_items_region_check;
alter table public.cr_verified_items add constraint cr_verified_items_region_check check (region in ('south_africa','abroad'));

create or replace function public.cr_agent_publish(p jsonb)
returns text language plpgsql security definer set search_path = '' as $$
declare
  v_title text := btrim(coalesce(p->>'title',''));
  v_provider text := btrim(coalesce(p->>'provider',''));
  v_url text := btrim(coalesce(p->>'official_url',''));
  v_kind text := coalesce(nullif(p->>'kind',''),'bursary');
  v_region text := coalesce(nullif(p->>'region',''),'south_africa');
  v_close date := nullif(p->>'closing_date','')::date;
  v_opens text := nullif(btrim(coalesce(p->>'opens_note','')),'');
  v_desc text := nullif(btrim(coalesce(p->>'description','')),'');
  v_fields text[] := coalesce(array(select left(btrim(x),60) from jsonb_array_elements_text(coalesce(p->'fields_of_study','[]'::jsonb)) x limit 12), '{}');
  v_id uuid;
begin
  if length(v_title) not between 3 and 300 then raise exception 'bad title'; end if;
  if length(v_provider) not between 2 and 200 then raise exception 'bad provider'; end if;
  if v_url !~ '^https://[^/ ]+\.[^/ ]+' or length(v_url) > 2000 then raise exception 'bad url'; end if;
  if v_kind not in ('bursary','scholarship') then raise exception 'bad kind'; end if;
  if v_region not in ('south_africa','abroad') then raise exception 'bad region'; end if;
  if v_close is not null and (v_close < date '2020-01-01' or v_close > date '2035-12-31') then raise exception 'bad date'; end if;
  if v_opens is not null and length(v_opens) > 160 then v_opens := left(v_opens, 160); end if;
  if v_desc is not null and length(v_desc) > 600 then v_desc := left(v_desc, 600); end if;

  -- Never change something that already exists (listed, hand-entered, or removed by you).
  if exists (select 1 from public.bursary_opportunities where official_url = v_url) then return 'exists'; end if;

  insert into public.bursary_opportunities
    (title, provider, funding_year, official_url, source_url, fields_of_study, closing_date,
     funding_type, description, opens_note, region, auto_added_at, discovery_source)
  values (v_title, v_provider, extract(year from coalesce(v_close, current_date))::int, v_url, v_url, v_fields, v_close,
          v_kind, v_desc, v_opens, v_region, now(), 'admin')
  returning id into v_id;

  insert into public.cr_verified_items (kind, item_id, title, fields, deadline, official_url, verified_at, repayable, opens_note, confidence, region, auto_added_at)
  values (v_kind, v_id::text, v_title, v_fields, v_close, v_url, now(), false, v_opens, 'potential', v_region, now());

  -- Tidy the review queue: the checker's find for this page is now handled.
  update public.bursary_discoveries set status = 'reviewed', opportunity_id = v_id
   where status = 'pending_review' and url = coalesce(nullif(p->>'discovery_url',''), v_url);
  return 'added';
end $$;
revoke all on function public.cr_agent_publish(jsonb) from public, anon, authenticated;
grant execute on function public.cr_agent_publish(jsonb) to service_role;

create or replace function public.cr_admin_new_this_week()
returns table (kind text, item_id text, title text, official_url text, deadline date, region text, auto_added_at timestamptz)
language plpgsql stable security definer set search_path = '' as $$
begin
  if auth.uid() is null or not public.cr_is_admin() then raise exception 'Administrator access required'; end if;
  return query
    select v.kind, v.item_id, v.title, v.official_url, v.deadline, v.region, v.auto_added_at
      from public.cr_verified_items v
     where v.auto_added_at > now() - interval '14 days'
     order by v.auto_added_at desc;
end $$;
revoke all on function public.cr_admin_new_this_week() from public, anon;
grant execute on function public.cr_admin_new_this_week() to authenticated;

commit;
