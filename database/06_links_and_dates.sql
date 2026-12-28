-- Next Rung: run this ONCE in Supabase > SQL Editor, after script 05.
-- It adds links to projects and dates to experience.

begin;

alter table public.profile_items
    add column live_url text check (live_url ~* '^https?://' and char_length(live_url) <= 500),
    add column github_url text
        check (github_url ~* '^https?://' and char_length(github_url) <= 500),
    -- A year (2024) or a year and month (2024-06). An end can also be "present".
    add column start_date text check (start_date ~ '^[0-9]{4}(-(0[1-9]|1[0-2]))?$'),
    add column end_date text check (end_date ~ '^([0-9]{4}(-(0[1-9]|1[0-2]))?|present)$');

-- Only these four can be changed later, so links can be added to older projects.
grant update (live_url, github_url, start_date, end_date)
    on public.profile_items to authenticated;

create policy "Update own items" on public.profile_items
    for update to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);

commit;
