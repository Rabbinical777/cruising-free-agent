-- 15-agent-maintenance.sql
-- Lets the weekly maintenance step keep Potential listings fresh by itself:
--   * fills in a missing closing date, or rolls an old one to the new date the funder page shows
--   * removes a Potential listing whose page has been "not found" (404/410) three weeks in a row
-- It never touches Verified listings. Only the service role (the GitHub job) can call it.
begin;

alter table public.cr_verified_items add column if not exists checked_at timestamptz;
alter table public.cr_verified_items add column if not exists dead_count int not null default 0;

create or replace function public.cr_agent_update_item(p jsonb)
returns text language plpgsql security definer set search_path = '' as $$
declare
  v_id text := btrim(coalesce(p->>'item_id',''));
  v_deadline date := nullif(p->>'deadline','')::date;
  v_opens text := nullif(left(btrim(coalesce(p->>'opens_note','')),160),'');
  v_dead boolean := coalesce((p->>'dead')::boolean, false);
  v_count int;
begin
  if v_id !~ '^[0-9a-fA-F-]{36}$' then raise exception 'bad id'; end if;
  if v_deadline is not null and (v_deadline < date '2020-01-01' or v_deadline > date '2035-12-31') then raise exception 'bad date'; end if;

  update public.cr_verified_items
     set checked_at = now(),
         dead_count = case when v_dead then dead_count + 1 else 0 end,
         deadline   = coalesce(v_deadline, deadline),
         opens_note = coalesce(v_opens, opens_note)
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
