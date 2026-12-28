-- Next Rung: run this ONCE in Supabase > SQL Editor, after script 03.
-- It remembers AI job checks, so the same check is never paid for twice and the
-- app can count how many were used today. Adverts themselves are not stored.

begin;

create table public.job_checks (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null default auth.uid()
        references auth.users (id) on delete cascade,
    job_key text not null check (char_length(job_key) between 1 and 300),
    -- Changes when the advert, your profile or the AI model changes.
    fingerprint text not null check (char_length(fingerprint) = 64),
    requirements jsonb not null check (
        jsonb_typeof(requirements) = 'array'
        and octet_length(requirements::text) <= 200000
    ),
    created_at timestamptz not null default now(),
    unique (user_id, job_key, fingerprint)
);

alter table public.job_checks enable row level security;

revoke all on public.job_checks from anon, authenticated;
grant select, insert, delete on public.job_checks to authenticated;

create policy "Read own checks" on public.job_checks
    for select to authenticated using ((select auth.uid()) = user_id);
create policy "Add own checks" on public.job_checks
    for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "Delete own checks" on public.job_checks
    for delete to authenticated using ((select auth.uid()) = user_id);

commit;
