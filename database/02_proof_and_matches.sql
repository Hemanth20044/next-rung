-- Next Rung: run this ONCE in Supabase > SQL Editor, after setup.sql.
-- It adds two private tables: things you add yourself, and saved matches.

begin;

create table public.proof_items (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null default auth.uid()
        references auth.users (id) on delete cascade,
    kind text not null check (kind in ('project', 'link', 'certificate')),
    title text not null check (char_length(title) between 1 and 200),
    details text not null default '' check (char_length(details) <= 1000),
    url text check (url ~* '^https?://' and char_length(url) <= 2000),
    -- When the app last opened the link. Empty means "My claim".
    link_worked_at timestamptz check (link_worked_at is null or url is not null),
    created_at timestamptz not null default now(),
    check (kind <> 'link' or url is not null)
);

create table public.job_matches (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null default auth.uid()
        references auth.users (id) on delete cascade,
    -- Every match for the same job shares one job_id.
    job_id uuid not null,
    job_title text not null check (char_length(job_title) between 1 and 200),
    source text not null check (source in ('profile', 'pdf')),
    requirements jsonb not null check (
        jsonb_typeof(requirements) = 'array'
        and octet_length(requirements::text) <= 200000
    ),
    created_at timestamptz not null default now()
);

create index proof_items_user_id_idx on public.proof_items (user_id);
create index job_matches_user_id_idx on public.job_matches (user_id);

alter table public.proof_items enable row level security;
alter table public.job_matches enable row level security;

revoke all on public.proof_items, public.job_matches from anon, authenticated;
grant select, insert, delete on public.proof_items, public.job_matches to authenticated;
-- Only the link result can be changed later, nothing else.
grant update (link_worked_at) on public.proof_items to authenticated;

create policy "Read own proof" on public.proof_items
    for select to authenticated using ((select auth.uid()) = user_id);
create policy "Add own proof" on public.proof_items
    for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "Update own proof" on public.proof_items
    for update to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);
create policy "Delete own proof" on public.proof_items
    for delete to authenticated using ((select auth.uid()) = user_id);

create policy "Read own matches" on public.job_matches
    for select to authenticated using ((select auth.uid()) = user_id);
create policy "Add own matches" on public.job_matches
    for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "Delete own matches" on public.job_matches
    for delete to authenticated using ((select auth.uid()) = user_id);

commit;
