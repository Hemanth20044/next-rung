-- Next Rung: run this ONCE in Supabase > SQL Editor, after script 04.
-- It lets people delete their own account, and stops one person filling the
-- free database.

begin;

-- Helpers live here, where the web API cannot call them directly.
create schema if not exists private;
revoke all on schema private from public, anon;
grant usage on schema private to authenticated;

-- Runs with extra rights, so it takes no input: it can only delete the caller.
create function private.delete_my_account() returns boolean
    language plpgsql security definer set search_path = '' as $$
begin
    if auth.uid() is null then
        raise exception 'Not signed in' using errcode = '42501';
    end if;
    delete from auth.users where id = auth.uid();
    return true;
end;
$$;
revoke all on function private.delete_my_account() from public, anon;
grant execute on function private.delete_my_account() to authenticated;

create function public.delete_my_account() returns boolean
    language sql security invoker set search_path = '' as $$
    select private.delete_my_account();
$$;
revoke all on function public.delete_my_account() from public, anon;
grant execute on function public.delete_my_account() to authenticated;

-- Refuse new rows once someone has reached the number given to the trigger.
create function private.limit_rows() returns trigger
    language plpgsql set search_path = '' as $$
declare
    used bigint;
begin
    execute format('select count(*) from public.%I where user_id = $1', tg_table_name)
        into used using new.user_id;
    if used >= tg_argv[0]::bigint then
        raise exception 'Row limit reached' using errcode = 'NR001';
    end if;
    return new;
end;
$$;

create trigger limit_rows before insert on public.profile_items
    for each row execute function private.limit_rows(500);
create trigger limit_rows before insert on public.proof_items
    for each row execute function private.limit_rows(200);
create trigger limit_rows before insert on public.job_matches
    for each row execute function private.limit_rows(200);
create trigger limit_rows before insert on public.applications
    for each row execute function private.limit_rows(500);
create trigger limit_rows before insert on public.job_checks
    for each row execute function private.limit_rows(1000);

commit;
