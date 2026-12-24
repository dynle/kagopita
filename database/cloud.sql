-- A provisioned schema lets the app role initialize tables without database-wide CREATE.
do $$
begin
    if to_regnamespace('kagopita') is null then
        create schema if not exists kagopita;
    end if;
end
$$;
revoke all on schema kagopita from public;

create table if not exists kagopita.products (
    id text primary key,
    jan_code text not null unique,
    product jsonb not null
);
create table if not exists kagopita.accounts (
    user_id text primary key,
    login_key text not null unique,
    account jsonb not null
);
create table if not exists kagopita.sessions (
    token_hash text primary key,
    user_id text not null references kagopita.accounts(user_id) on delete cascade,
    expires_at timestamptz not null
);
create index if not exists sessions_expiry on kagopita.sessions (expires_at);
create table if not exists kagopita.auth_attempts (
    action text not null,
    ip inet not null,
    count integer not null,
    expires_at timestamptz not null,
    primary key (action, ip)
);
create index if not exists auth_attempts_expiry on kagopita.auth_attempts (expires_at);
create table if not exists kagopita.import_drafts (
    token text primary key,
    user_id text not null references kagopita.accounts(user_id) on delete cascade,
    catalog_version text not null,
    rows jsonb not null,
    expires_at timestamptz not null
);
create table if not exists kagopita.recognition_usage (
    day date not null,
    subject text not null,
    count integer not null,
    primary key (day, subject)
);

-- Pending credentials cannot be used by the login or session queries.
create table if not exists kagopita.pending_signups (
    login_key text primary key,
    token_hash text unique not null,
    account jsonb not null,
    expires_at timestamptz not null
);
