-- Tradin Market Intel subscription/auth schema. Run in Supabase SQL Editor as project owner.
-- Public clients authenticate with Supabase Auth. They can submit only their own
-- PENDING_REVIEW payment requests and read only their own memberships.
-- No client role can approve requests or create/modify memberships.

create extension if not exists pgcrypto;

create table if not exists public.subscription_plans (
    code text primary key,
    name text not null,
    price_usd numeric(12,2) not null check (price_usd > 0),
    days integer not null check (days between 1 and 3650),
    enabled boolean not null default true
);

insert into public.subscription_plans (code, name, price_usd, days, enabled)
values ('starter', 'Starter', 9.00, 365, true),
       ('pro', 'Pro', 99.00, 365, true),
       ('elite', 'Elite', 999.00, 365, true)
on conflict (code) do update set name=excluded.name, price_usd=excluded.price_usd,
    days=excluded.days, enabled=excluded.enabled;

create table if not exists public.subscription_requests (
    id uuid primary key default gen_random_uuid(),
    user_id uuid references auth.users(id) on delete set null,
    contact_email text not null check (length(contact_email) between 5 and 254),
    plan_code text not null check (length(plan_code) between 2 and 40),
    plan_days integer not null check (plan_days between 1 and 3650),
    plan_price_usd numeric(12,2) not null check (plan_price_usd > 0),
    asset text not null check (asset in ('BTC', 'USDT')),
    network text not null check (network in ('Bitcoin Mainnet','Ethereum ERC-20','BNB Smart Chain BEP-20','Solana SPL')),
    wallet_address text not null,
    amount_received numeric(30,12) not null check (amount_received > 0),
    transaction_hash text not null check (length(transaction_hash) between 64 and 100),
    status text not null default 'PENDING_REVIEW' check (status in ('PENDING_REVIEW','APPROVED','REJECTED')),
    created_at timestamptz not null default now(),
    reviewed_at timestamptz,
    expires_at timestamptz,
    admin_note text,
    unique (network, transaction_hash),
    check ((asset='BTC' and network='Bitcoin Mainnet') or
           (asset='USDT' and network in ('Ethereum ERC-20','BNB Smart Chain BEP-20','Solana SPL')))
);
alter table public.subscription_requests add column if not exists user_id uuid references auth.users(id) on delete set null;
create index if not exists subscription_requests_user_created_idx on public.subscription_requests(user_id, created_at desc);

create table if not exists public.subscription_memberships (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null unique references auth.users(id) on delete cascade,
    plan_code text not null references public.subscription_plans(code),
    starts_at timestamptz not null,
    expires_at timestamptz not null,
    status text not null check (status in ('ACTIVE','EXPIRED','REVOKED')),
    source_request_id uuid unique references public.subscription_requests(id),
    created_at timestamptz not null default now(),
    check (expires_at > starts_at)
);
create index if not exists subscription_memberships_user_status_idx
    on public.subscription_memberships(user_id, status, expires_at desc);

alter table public.subscription_plans enable row level security;
alter table public.subscription_requests enable row level security;
alter table public.subscription_memberships enable row level security;

drop policy if exists "public_submit_subscription_requests" on public.subscription_requests;
drop policy if exists "authenticated_submit_own_pending_request" on public.subscription_requests;
create policy "authenticated_submit_own_pending_request"
on public.subscription_requests for insert to authenticated
with check (
    auth.uid()=user_id and status='PENDING_REVIEW' and reviewed_at is null
    and expires_at is null and admin_note is null
    and exists (select 1 from public.subscription_plans p where p.code=plan_code
                and p.enabled=true and p.price_usd=plan_price_usd and p.days=plan_days)
    and (
      (asset='BTC' and network='Bitcoin Mainnet' and wallet_address='14KrkjyWvtyTYmsShmfK9KprjqmyKkvZDG')
      or (asset='USDT' and network='Ethereum ERC-20' and wallet_address='0xd3d41db7c8941f3d8d3d975baa89abecac5aa266')
      or (asset='USDT' and network='BNB Smart Chain BEP-20' and wallet_address='0xd3d41db7c8941f3d8d3d975baa89abecac5aa266')
      or (asset='USDT' and network='Solana SPL' and wallet_address='HvM5rvjbZZe5WfU63uMS2WJfPVDiKNDjVCNY844CDsxV')
    )
);

drop policy if exists "authenticated_read_enabled_plans" on public.subscription_plans;
create policy "authenticated_read_enabled_plans" on public.subscription_plans
for select to authenticated using (enabled=true);

drop policy if exists "users_read_own_membership" on public.subscription_memberships;
create policy "users_read_own_membership" on public.subscription_memberships
for select to authenticated using (auth.uid()=user_id);

revoke all on public.subscription_plans from anon, authenticated, public;
revoke all on public.subscription_requests from anon, authenticated, public;
revoke all on public.subscription_memberships from anon, authenticated, public;
grant select on public.subscription_plans to authenticated;
grant insert on public.subscription_requests to authenticated;
grant select on public.subscription_memberships to authenticated;

-- No client SELECT/UPDATE/DELETE on payment requests and no client writes to memberships.
-- ADMIN ONLY: after checking recipient, chain, token contract, successful receipt,
-- amount, confirmations and duplicate TXID, replace the UUID below and run in SQL
-- Editor as project owner. Never expose this operation through the app.
--
-- begin;
-- update public.subscription_requests set status='APPROVED', reviewed_at=now()
-- where id='REPLACE-WITH-REQUEST-UUID' and status='PENDING_REVIEW' and user_id is not null;
-- insert into public.subscription_memberships
--   (user_id, plan_code, starts_at, expires_at, status, source_request_id)
-- select user_id, plan_code, now(), now()+make_interval(days=>plan_days), 'ACTIVE', id
-- from public.subscription_requests
-- where id='REPLACE-WITH-REQUEST-UUID' and status='APPROVED'
-- on conflict (user_id) do update set plan_code=excluded.plan_code,
--   starts_at=excluded.starts_at, expires_at=excluded.expires_at,
--   status='ACTIVE', source_request_id=excluded.source_request_id;
-- commit;
