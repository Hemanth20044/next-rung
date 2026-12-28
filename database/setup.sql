-- Next Rung: run this ONCE in Supabase > SQL Editor.
-- It creates the table for saved profile items and locks it down so each
-- signed-in person can only reach their own rows.

begin;

create table public.profile_items (
    id uuid primary key default gen_random_uuid(),
    -- The database fills in the owner. Deleting an account deletes its rows.
    user_id uuid not null default auth.uid()
        references auth.users (id) on delete cascade,
    category text not null
        check (category in ('education', 'skills', 'projects', 'experience')),
    title text not null check (char_length(title) between 1 and 200),
    details text not null default '' check (char_length(details) <= 2000),
    created_at timestamptz not null default now()
);

create index profile_items_user_id_idx on public.profile_items (user_id);

alter table public.profile_items enable row level security;

-- Signed-out visitors get nothing. Signed-in users get only these actions.
revoke all on public.profile_items from anon, authenticated;
grant select, insert, delete on public.profile_items to authenticated;

create policy "Read own items" on public.profile_items
    for select to authenticated
    using ((select auth.uid()) = user_id);

create policy "Add own items" on public.profile_items
    for insert to authenticated
    with check ((select auth.uid()) = user_id);

create policy "Delete own items" on public.profile_items
    for delete to authenticated
    using ((select auth.uid()) = user_id);

commit;
