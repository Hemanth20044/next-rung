-- Next Rung: run this ONCE in Supabase > SQL Editor, after script 02.
-- It adds the private table behind the application tracker.

begin;

create table public.applications (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null default auth.uid()
        references auth.users (id) on delete cascade,
    -- Filled in when it came from a saved match.
    job_id uuid,
    title text not null check (char_length(title) between 1 and 200),
    company text not null default '' check (char_length(company) <= 200),
    status text not null default 'saved' check (
        status in ('saved', 'applied', 'interview', 'offer', 'rejected', 'withdrawn')
    ),
    next_step text not null default '' check (char_length(next_step) <= 200),
    deadline date,
    notes text not null default '' check (char_length(notes) <= 2000),
    -- Only text the person approved is ever stored here.
    approved_text text not null default '' check (char_length(approved_text) <= 20000),
    created_at timestamptz not null default now(),
    unique (user_id, job_id)
);

alter table public.applications enable row level security;

revoke all on public.applications from anon, authenticated;
grant select, insert, delete on public.applications to authenticated;
grant update (title, company, status, next_step, deadline, notes, approved_text)
    on public.applications to authenticated;

create policy "Read own applications" on public.applications
    for select to authenticated using ((select auth.uid()) = user_id);
create policy "Add own applications" on public.applications
    for insert to authenticated with check ((select auth.uid()) = user_id);
create policy "Update own applications" on public.applications
    for update to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);
create policy "Delete own applications" on public.applications
    for delete to authenticated using ((select auth.uid()) = user_id);

commit;
