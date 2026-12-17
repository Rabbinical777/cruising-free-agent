-- 18-digest.sql: lets the weekly email job read who to email (Elite members who opted in). Service role only.
begin;

create table if not exists public.cr_email_log (
  user_id uuid not null,
  kind text not null,            -- 'digest' | 'reminder'
  sent_on date not null default current_date,
  primary key (user_id, kind, sent_on)
);
alter table public.cr_email_log enable row level security;

create or replace function public.cr_digest_recipients()
returns table (user_id uuid, email text, full_name text, interests text[], plan text)
language sql security definer set search_path = '' as $$
  select p.id, u.email::text, p.full_name, p.study_interests, m.plan
    from public.profiles p
    join auth.users u on u.id = p.id
    join public.cr_memberships m on m.user_id = p.id
   where p.weekly_digest = true
     and m.plan = 'elite' and m.status in ('pilot','active')
     and (m.paid_until is null or m.paid_until >= now())
     and u.email is not null;
$$;

create or replace function public.cr_reminder_items()
returns table (user_id uuid, email text, full_name text, title text, deadline date, official_url text)
language sql security definer set search_path = '' as $$
  select s.user_id, u.email::text, p.full_name, v.title, v.deadline, v.official_url
    from public.cr_saved s
    join auth.users u on u.id = s.user_id
    left join public.profiles p on p.id = s.user_id
    join public.cr_verified_items v on v.kind = s.kind and v.item_id = s.item_id
    join public.cr_memberships m on m.user_id = s.user_id
   where m.plan = 'elite' and m.status in ('pilot','active')
     and (m.paid_until is null or m.paid_until >= now())
     and s.reminders = true
     and s.status not in ('Submitted','Awaiting response','Successful','Unsuccessful','Expired')
     and v.deadline between current_date and current_date + 7
     and u.email is not null;
$$;

create or replace function public.cr_digest_new_items(since_days int default 7)
returns table (title text, kind text, deadline date, official_url text, region text)
language sql security definer set search_path = '' as $$
  select v.title, v.kind, v.deadline, v.official_url, v.region
    from public.cr_verified_items v
   where v.kind in ('bursary','scholarship','loan')
     and coalesce(v.auto_added_at, v.verified_at) >= now() - make_interval(days => since_days)
     and (v.deadline is null or v.deadline >= current_date)
   order by coalesce(v.auto_added_at, v.verified_at) desc
   limit 12;
$$;

create or replace function public.cr_log_email(p_user uuid, p_kind text)
returns boolean language plpgsql security definer set search_path = '' as $$
begin
  insert into public.cr_email_log(user_id, kind) values (p_user, p_kind);
  return true;
exception when unique_violation then
  return false;
end $$;

revoke all on function public.cr_digest_recipients() from public, anon, authenticated;
revoke all on function public.cr_reminder_items() from public, anon, authenticated;
revoke all on function public.cr_digest_new_items(int) from public, anon, authenticated;
revoke all on function public.cr_log_email(uuid, text) from public, anon, authenticated;
grant execute on function public.cr_digest_recipients() to service_role;
grant execute on function public.cr_reminder_items() to service_role;
grant execute on function public.cr_digest_new_items(int) to service_role;
grant execute on function public.cr_log_email(uuid, text) to service_role;

commit;
