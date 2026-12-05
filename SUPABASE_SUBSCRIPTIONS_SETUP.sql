-- Tradin Market Intel: durable crypto subscription payment requests.
-- Run once in the Supabase SQL Editor for the project used by Streamlit.
-- Public users can INSERT requests only. They cannot read, update, or activate them.

create extension if not exists pgcrypto;

create table if not exists public.subscription_requests (
    id uuid primary key default gen_random_uuid(),
    contact_email text not null check (length(contact_email) between 5 and 254),
    plan_code text not null check (length(plan_code) between 2 and 40),
    plan_days integer not null check (plan_days between 1 and 3650),
    plan_price_usd numeric(12,2) not null check (plan_price_usd > 0),
    asset text not null check (asset in ('BTC', 'USDT')),
    network text not null check (network in (
        'Bitcoin Mainnet',
        'Ethereum ERC-20',
        'BNB Smart Chain BEP-20',
        'Solana SPL'
    )),
    check (
        (asset = 'BTC' and network = 'Bitcoin Mainnet')
        or (asset = 'USDT' and network in (
            'Ethereum ERC-20', 'BNB Smart Chain BEP-20', 'Solana SPL'
        ))
    ),
    wallet_address text not null,
    amount_received numeric(30,12) not null check (amount_received > 0),
    transaction_hash text not null check (length(transaction_hash) between 64 and 100),
    status text not null default 'PENDING_REVIEW'
        check (status in ('PENDING_REVIEW', 'APPROVED', 'REJECTED')),
    created_at timestamptz not null default now(),
    reviewed_at timestamptz,
    expires_at timestamptz,
    admin_note text,
    unique (network, transaction_hash)
);

alter table public.subscription_requests enable row level security;

drop policy if exists "public_submit_subscription_requests"
    on public.subscription_requests;

create policy "public_submit_subscription_requests"
    on public.subscription_requests
    for insert
    to anon
    with check (
        status = 'PENDING_REVIEW'
        and reviewed_at is null
        and expires_at is null
        and admin_note is null
        and plan_price_usd > 0
        and amount_received > 0
    );

-- Deliberately do not create public SELECT, UPDATE, or DELETE policies.
-- Review and activate requests only from the Supabase dashboard as an admin.

-- Grant only the INSERT privilege to the public anonymous role.
-- RLS still enforces PENDING_REVIEW-only submissions.
revoke all on table public.subscription_requests from anon, authenticated, public;
grant insert on table public.subscription_requests to anon;
