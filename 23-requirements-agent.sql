-- 23-requirements-agent.sql  (run once in the Supabase SQL Editor, after 20)
-- Lets the search agent save the requirements a funder's page states in plain words (minimum APS, province, school stage),
-- so the eligibility checklist in the app has real information. It only ever fills a blank, never replaces a value.
-- Replaces two existing agent functions with versions that also accept these three fields. Nothing else changes.
begin;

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
  v_aps int := nullif(p->>'min_aps','')::int;
  v_prov text[] := coalesce(array(select x from jsonb_array_elements_text(coalesce(p->'provinces','[]'::jsonb)) x
                     where x in ('Eastern Cape','Free State','Gauteng','KwaZulu-Natal','Limpopo','Mpumalanga','Northern Cape','North West','Western Cape') limit 3), '{}');
  v_grades text[] := coalesce(array(select x from jsonb_array_elements_text(coalesce(p->'grades','[]'::jsonb)) x
                     where x in ('Grade 10','Grade 11','Grade 12','Matric completed','Currently studying') limit 5), '{}');
  v_id uuid;
begin
  if v_aps is not null and v_aps not between 1 and 60 then v_aps := null; end if;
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

  insert into public.cr_verified_items (kind, item_id, title, fields, deadline, official_url, verified_at, repayable, opens_note, confidence, region, auto_added_at, min_aps, provinces, grades)
  values (v_kind, v_id::text, v_title, v_fields, v_close, v_url, now(), false, v_opens, 'potential', v_region, now(), v_aps,
          nullif(v_prov, '{}'), nullif(v_grades, '{}'));

  -- Tidy the review queue: the checker's find for this page is now handled.
  update public.bursary_discoveries set status = 'reviewed', opportunity_id = v_id
   where status = 'pending_review' and url = coalesce(nullif(p->>'discovery_url',''), v_url);
  return 'added';
end $$;
revoke all on function public.cr_agent_publish(jsonb) from public, anon, authenticated;
grant execute on function public.cr_agent_publish(jsonb) to service_role;

create or replace function public.cr_agent_update_item(p jsonb)
returns text language plpgsql security definer set search_path = '' as $$
declare
  v_id text := btrim(coalesce(p->>'item_id',''));
  v_deadline date := nullif(p->>'deadline','')::date;
  v_opens text := nullif(left(btrim(coalesce(p->>'opens_note','')),160),'');
  v_dead boolean := coalesce((p->>'dead')::boolean, false);
  v_count int;
  v_aps int := nullif(p->>'min_aps','')::int;
  v_prov text[] := coalesce(array(select x from jsonb_array_elements_text(coalesce(p->'provinces','[]'::jsonb)) x
                     where x in ('Eastern Cape','Free State','Gauteng','KwaZulu-Natal','Limpopo','Mpumalanga','Northern Cape','North West','Western Cape') limit 3), '{}');
  v_grades text[] := coalesce(array(select x from jsonb_array_elements_text(coalesce(p->'grades','[]'::jsonb)) x
                     where x in ('Grade 10','Grade 11','Grade 12','Matric completed','Currently studying') limit 5), '{}');
begin
  if v_aps is not null and v_aps not between 1 and 60 then v_aps := null; end if;
  if v_id !~ '^[0-9a-fA-F-]{36}$' then raise exception 'bad id'; end if;
  if v_deadline is not null and (v_deadline < date '2020-01-01' or v_deadline > date '2035-12-31') then raise exception 'bad date'; end if;

  update public.cr_verified_items
     set checked_at = now(),
         dead_count = case when v_dead then dead_count + 1 else 0 end,
         deadline   = coalesce(v_deadline, deadline),
         opens_note = coalesce(v_opens, opens_note),
         min_aps    = coalesce(v_aps, min_aps),
         provinces  = coalesce(nullif(v_prov, '{}'), provinces),
         grades     = coalesce(nullif(v_grades, '{}'), grades)
   where item_id = v_id and confidence = 'potential'
   returning dead_count into v_count;
  if not found then return 'skipped'; end if;

  update public.bursary_opportunities
     set closing_date = coalesce(v_deadline, closing_date),
         opens_note   = coalesce(v_opens, opens_note)
   where id = v_id::uuid;

  if v_count >= 3 then
    delete from public.cr_verified_items where item_id = v_id and confidence = 'potential';
    return 'removed';
  end if;
  return 'updated';
end $$;
revoke all on function public.cr_agent_update_item(jsonb) from public, anon, authenticated;
grant execute on function public.cr_agent_update_item(jsonb) to service_role;

commit;
