-- WantedClip accounts, usage and switches.
--
-- Run this ONCE in Supabase: open your project, SQL Editor, New query, paste ALL of this, press Run.
-- It is safe to run again later (it only adds what is missing and replaces the functions).
--
-- What it makes:
--   profiles      one row per account: email, which computer, whether it is switched off, the monthly limit, the rule checks
--   usage_daily   how many projects were started and clips exported on each day
--   audit_log     what the owner changed (who was switched off, limits, resets)
--
-- Nobody can read or write these tables directly (not even with the public key). The app only talks to the wc_* functions below, and each one
-- only lets a person see and change their OWN row, except the wc_admin_* ones, which only work for an account marked is_admin.
-- You make yourself the owner afterwards with the one line at the bottom of this file.

create table if not exists public.profiles (
  id              uuid primary key references auth.users (id) on delete cascade,
  email           text not null default '',
  created_at      timestamptz not null default now(),
  consent_at      timestamptz,
  device_id       text unique,                       -- a one-way code of the computer; one account per computer
  app_version     text not null default '',
  last_seen       timestamptz,
  disabled        boolean not null default false,
  disabled_reason text not null default '',
  disabled_at     timestamptz,
  export_limit_month integer check (export_limit_month is null or export_limit_month >= 0),   -- clips per month, empty = no limit
  is_admin        boolean not null default false,
  status          jsonb not null default '{}'::jsonb -- the rule checks the app reports: credit_line, channel, mark_on, code, os
);

create table if not exists public.usage_daily (
  user_id        uuid not null references public.profiles (id) on delete cascade,
  day            date not null,
  projects       integer not null default 0,
  clips_exported integer not null default 0,
  primary key (user_id, day)
);

create table if not exists public.audit_log (
  id        bigserial primary key,
  at        timestamptz not null default now(),
  admin_id  uuid,
  user_id   uuid,
  action    text not null,
  detail    jsonb not null default '{}'::jsonb
);

alter table public.profiles    enable row level security;
alter table public.usage_daily enable row level security;
alter table public.audit_log   enable row level security;

drop policy if exists "read own profile" on public.profiles;
create policy "read own profile" on public.profiles for select to authenticated using (id = auth.uid());

-- Supabase hands new tables to everyone by default: take that away, then give back only "read my own row".
revoke all on public.profiles, public.usage_daily, public.audit_log from anon, authenticated;
revoke all on sequence public.audit_log_id_seq from anon, authenticated;
grant select on public.profiles to authenticated;

-- ------------------------------------------------------------------------------------------------ helpers
create or replace function public.wc_is_admin() returns boolean
language sql stable security definer set search_path = public, pg_temp
as $$ select coalesce((select is_admin from public.profiles where id = auth.uid()), false) $$;

create or replace function public.wc_new_user() returns trigger
language plpgsql security definer set search_path = public, pg_temp
as $$
begin
  insert into public.profiles (id, email) values (new.id, coalesce(new.email, '')) on conflict (id) do nothing;
  return new;
end $$;

drop trigger if exists wc_on_user_created on auth.users;
create trigger wc_on_user_created after insert on auth.users for each row execute function public.wc_new_user();

-- ------------------------------------------------------------------------------------------------ what the app calls
-- Called when the app starts, after signing in, and every little while. Sends the usage that is waiting, checks the account, and answers with
-- whether it may be used: {"ok": true, "limit": 40, "used_month": 7, ...} or {"ok": false, "code": "disabled" | "device_taken" | "other_device", ...}.
create or replace function public.wc_check_in(p_device text, p_version text, p_status jsonb, p_projects integer, p_clips integer, p_consent boolean)
returns jsonb
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  uid uuid := auth.uid();
  me public.profiles%rowtype;
  other uuid;
  used integer;
  clean jsonb;
  today date := (now() at time zone 'utc')::date;
  month_start date := date_trunc('month', now() at time zone 'utc')::date;
begin
  if uid is null then
    raise exception 'not signed in' using errcode = '28000';
  end if;
  insert into public.profiles (id, email)
    select uid, coalesce((select email from auth.users where id = uid), '') on conflict (id) do nothing;
  select * into me from public.profiles where id = uid for update;
  p_device := left(coalesce(p_device, ''), 64);

  -- one account for each computer (the owner may use any number of computers)
  if not me.is_admin then
    if p_device = '' then
      return jsonb_build_object('ok', false, 'code', 'no_device', 'message', 'This computer could not be recognised, so it cannot be used with an account.');
    end if;
    if me.device_id is null then
      select id into other from public.profiles where device_id = p_device and id <> uid;
      if other is not null then
        return jsonb_build_object('ok', false, 'code', 'device_taken', 'message', 'This computer already has an account. Sign in with that one.');
      end if;
      begin
        update public.profiles set device_id = p_device where id = uid;
      exception when unique_violation then
        return jsonb_build_object('ok', false, 'code', 'device_taken', 'message', 'This computer already has an account. Sign in with that one.');
      end;
      me.device_id := p_device;
    elsif me.device_id <> p_device then
      return jsonb_build_object('ok', false, 'code', 'other_device', 'message', 'This account belongs to another computer. Each computer has one account. Ask the owner to reset it if you changed computer.');
    end if;
  end if;

  -- only these facts are kept, in these shapes
  p_status := coalesce(p_status, '{}'::jsonb);
  clean := jsonb_strip_nulls(jsonb_build_object(
    'credit_line', case when jsonb_typeof(p_status -> 'credit_line') = 'boolean' then p_status -> 'credit_line' end,
    'mark_on',     case when jsonb_typeof(p_status -> 'mark_on') = 'boolean' then p_status -> 'mark_on' end,
    'code',        case when jsonb_typeof(p_status -> 'code') = 'string' then to_jsonb(left(p_status ->> 'code', 20)) end,
    'channel',     case when jsonb_typeof(p_status -> 'channel') = 'string' then to_jsonb(left(p_status ->> 'channel', 80)) end,
    'os',          case when jsonb_typeof(p_status -> 'os') = 'string' then to_jsonb(left(p_status ->> 'os', 20)) end));

  update public.profiles
     set last_seen = now(), app_version = left(coalesce(p_version, ''), 20), status = case when clean = '{}'::jsonb then status else clean end,
         consent_at = case when coalesce(p_consent, false) and consent_at is null then now() else consent_at end
   where id = uid;

  if me.disabled then
    return jsonb_build_object('ok', false, 'code', 'disabled', 'reason', me.disabled_reason,
      'message', 'This account was switched off by the owner.' || case when me.disabled_reason <> '' then ' Reason: ' || me.disabled_reason else '' end);
  end if;

  insert into public.usage_daily (user_id, day, projects, clips_exported)
    values (uid, today, least(greatest(coalesce(p_projects, 0), 0), 500), least(greatest(coalesce(p_clips, 0), 0), 2000))
    on conflict (user_id, day) do update
      set projects = public.usage_daily.projects + excluded.projects,
          clips_exported = public.usage_daily.clips_exported + excluded.clips_exported;
  select coalesce(sum(clips_exported), 0) into used from public.usage_daily where user_id = uid and day >= month_start;
  return jsonb_build_object('ok', true, 'limit', me.export_limit_month, 'used_month', used, 'is_admin', me.is_admin, 'email', me.email);
end $$;

-- "Delete my account and data" (Settings in the app). Removes the sign-in and, with it, the profile and the usage.
create or replace function public.wc_delete_me() returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
begin
  if auth.uid() is null then
    raise exception 'not signed in' using errcode = '28000';
  end if;
  delete from auth.users where id = auth.uid();
end $$;

-- ------------------------------------------------------------------------------------------------ the owner's dashboard (is_admin only)
create or replace function public.wc_admin_users(p_search text default '') returns jsonb
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  if not public.wc_is_admin() then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return coalesce((
    select jsonb_agg(to_jsonb(t) order by t.last_seen desc nulls last, t.created_at desc)
    from (
      select p.id, p.email, p.created_at, p.last_seen, p.app_version, left(coalesce(p.device_id, ''), 8) as device,
             p.disabled, p.disabled_reason, p.export_limit_month as "limit", p.is_admin, p.status,
             coalesce(sum(u.projects), 0)::int as projects,
             coalesce(sum(u.clips_exported), 0)::int as clips_total,
             coalesce(sum(u.clips_exported) filter (where u.day >= (now() at time zone 'utc')::date - 6), 0)::int as clips_7d,
             coalesce(sum(u.clips_exported) filter (where u.day >= (now() at time zone 'utc')::date - 29), 0)::int as clips_30d
        from public.profiles p
        left join public.usage_daily u on u.user_id = p.id
       where coalesce(p_search, '') = ''
          or p.email ilike '%' || p_search || '%'
          or p.status ->> 'channel' ilike '%' || p_search || '%'
          or left(coalesce(p.device_id, ''), 8) ilike p_search || '%'
       group by p.id
       limit 500
    ) t), '[]'::jsonb);
end $$;

create or replace function public.wc_admin_summary() returns jsonb
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  if not public.wc_is_admin() then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return jsonb_build_object(
    'accounts', (select count(*) from public.profiles),
    'new_7d', (select count(*) from public.profiles where created_at > now() - interval '7 days'),
    'active_7d', (select count(*) from public.profiles where last_seen > now() - interval '7 days'),
    'disabled', (select count(*) from public.profiles where disabled),
    'clips_30d', (select coalesce(sum(clips_exported), 0) from public.usage_daily where day >= (now() at time zone 'utc')::date - 29));
end $$;

create or replace function public.wc_admin_set_disabled(p_user uuid, p_disabled boolean, p_reason text default '') returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
begin
  if not public.wc_is_admin() then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  if exists (select 1 from public.profiles where id = p_user and is_admin) then
    raise exception 'an owner account cannot be switched off' using errcode = '42501';
  end if;
  update public.profiles
     set disabled = coalesce(p_disabled, false), disabled_reason = case when coalesce(p_disabled, false) then left(coalesce(p_reason, ''), 200) else '' end,
         disabled_at = case when coalesce(p_disabled, false) then now() else null end
   where id = p_user;
  insert into public.audit_log (admin_id, user_id, action, detail)
    values (auth.uid(), p_user, case when coalesce(p_disabled, false) then 'disable' else 'enable' end, jsonb_build_object('reason', left(coalesce(p_reason, ''), 200)));
end $$;

create or replace function public.wc_admin_set_limit(p_user uuid, p_limit integer) returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
begin
  if not public.wc_is_admin() then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  update public.profiles set export_limit_month = case when p_limit is null or p_limit < 0 then null else p_limit end where id = p_user;
  insert into public.audit_log (admin_id, user_id, action, detail) values (auth.uid(), p_user, 'limit', jsonb_build_object('limit', p_limit));
end $$;

-- Lets a person who changed computer sign in on the new one (their old computer is forgotten).
create or replace function public.wc_admin_reset_device(p_user uuid) returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
begin
  if not public.wc_is_admin() then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  update public.profiles set device_id = null where id = p_user;
  insert into public.audit_log (admin_id, user_id, action) values (auth.uid(), p_user, 'reset_device');
end $$;

-- ------------------------------------------------------------------------------------------------ who may call what
revoke all on function public.wc_is_admin() from public, anon;
revoke all on function public.wc_new_user() from public, anon, authenticated;
revoke all on function public.wc_check_in(text, text, jsonb, integer, integer, boolean) from public, anon;
revoke all on function public.wc_delete_me() from public, anon;
revoke all on function public.wc_admin_users(text) from public, anon;
revoke all on function public.wc_admin_summary() from public, anon;
revoke all on function public.wc_admin_set_disabled(uuid, boolean, text) from public, anon;
revoke all on function public.wc_admin_set_limit(uuid, integer) from public, anon;
revoke all on function public.wc_admin_reset_device(uuid) from public, anon;
grant execute on function public.wc_is_admin() to authenticated;
grant execute on function public.wc_check_in(text, text, jsonb, integer, integer, boolean) to authenticated;
grant execute on function public.wc_delete_me() to authenticated;
grant execute on function public.wc_admin_users(text) to authenticated;
grant execute on function public.wc_admin_summary() to authenticated;
grant execute on function public.wc_admin_set_disabled(uuid, boolean, text) to authenticated;
grant execute on function public.wc_admin_set_limit(uuid, integer) to authenticated;
grant execute on function public.wc_admin_reset_device(uuid) to authenticated;

-- ------------------------------------------------------------------------------------------------ make yourself the owner
-- First sign up in the app with your own email. Then run this ONE line (with your email) in the SQL Editor:
--
--   update public.profiles set is_admin = true where email = 'you@example.com';
--
-- Nobody can do that from the app: only you, here, with your Supabase login.
