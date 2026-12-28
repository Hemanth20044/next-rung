// Runs the real database scripts on a temporary Postgres inside Node.js, then acts
// as two users and a visitor who try to reach each other's data.
// Optional. Needs Node.js:  cd tests/database, then npm install, then npm test
import { PGlite } from "@electric-sql/pglite";
import fs from "node:fs";

const folder = new URL("../../database/", import.meta.url);
const files = fs.readdirSync(folder).filter((f) => f.endsWith(".sql"));
files.sort((a, b) => (a === "setup.sql" ? -1 : b === "setup.sql" ? 1 : a.localeCompare(b)));
const scripts = files.map((f) => fs.readFileSync(new URL(f, folder), "utf8"));

const A = "00000000-0000-0000-0000-00000000000a";
const B = "00000000-0000-0000-0000-00000000000b";
const db = new PGlite();
// The parts of Supabase the scripts rely on, including its generous defaults.
await db.exec(`
  create role anon; create role authenticated; create schema auth;
  create table auth.users (id uuid primary key);
  create function auth.uid() returns uuid language sql stable as
    $$ select nullif(current_setting('request.sub', true), '')::uuid $$;
  grant usage on schema auth, public to anon, authenticated;
  alter default privileges in schema public grant all on tables to anon, authenticated;
  insert into auth.users values ('${A}'), ('${B}');`);
for (const script of scripts) await db.exec(script);

// The columns each table needs. A new table must be added here.
const rows = {
  profile_items: { category: "skills", title: "x" },
  proof_items: { kind: "project", title: "x" },
  job_matches: { job_id: A, job_title: "x", source: "pdf", requirements: "[]" },
  applications: { title: "x" },
  job_checks: { job_key: "k", fingerprint: "a".repeat(64), requirements: "[]" },
};
const DENIED = "42501";
let failures = 0;

function check(name, got, wanted) {
  const ok = got === wanted;
  if (!ok) failures++;
  console.log(ok ? "ok  " : "FAIL", name, ok ? "" : `got ${got}, wanted ${wanted}`);
}

async function as(role, user, sql) {
  await db.exec(`set request.sub = '${user}'; set role ${role}`);
  try {
    const result = await db.query(sql);
    return result.rows.length || result.affectedRows || 0;
  } catch (error) {
    return error.code;
  } finally {
    await db.exec("reset role");
  }
}

function insert(table, extra = {}) {
  const values = { ...rows[table], ...extra };
  const quoted = Object.values(values).map((v) => `'${v}'`);
  return `insert into ${table} (${Object.keys(values)}) values (${quoted})`;
}

const found = await db.query("select tablename from pg_tables where schemaname = 'public'");
const tables = found.rows.map((r) => r.tablename).sort();
check("every table is tested", tables.join(), Object.keys(rows).sort().join());

for (const t of Object.keys(rows)) {
  const me = "authenticated";
  check(`${t}: A adds`, await as(me, A, insert(t)), 1);
  check(`${t}: B adds`, await as(me, B, insert(t)), 1);
  check(`${t}: A cannot add as B`, await as(me, A, insert(t, { user_id: B })), DENIED);
  check(`${t}: A sees only own`, await as(me, A, `select * from ${t}`), 1);
  check(`${t}: A cannot delete B's`, await as(me, A, `delete from ${t} where user_id = '${B}'`), 0);
  check(`${t}: A cannot change owner`, await as(me, A, `update ${t} set user_id = '${B}'`), DENIED);
  check(`${t}: A cannot empty it`, await as(me, A, `truncate ${t}`), DENIED);
  check(`${t}: visitor cannot read`, await as("anon", "", `select * from ${t}`), DENIED);
  check(`${t}: visitor cannot add`, await as("anon", "", insert(t, { user_id: A })), DENIED);
}
const changed = "update applications set notes = 'x' where user_id = ";
check("A cannot edit B's application", await as("authenticated", A, `${changed}'${B}'`), 0);
const site = "update profile_items set live_url = 'https://a.com' where user_id = ";
check("A adds a link to A's project", await as("authenticated", A, `${site}'${A}'`), 1);
check("A cannot add a link to B's", await as("authenticated", A, `${site}'${B}'`), 0);
check("titles cannot be changed", await as("authenticated", A, "update profile_items set title = 'y'"), DENIED);
for (const change of ["live_url = 'javascript:x'", "start_date = '2024-13'", "start_date = 'present'"]) {
  check(`refused: ${change}`, await as("authenticated", A, `update profile_items set ${change}`), "23514");
}
const link = "insert into proof_items (kind, title, url) values ('link', 'x', 'javascript:x')";
check("unsafe links are refused", await as("authenticated", A, link), "23514");

for (const t of Object.keys(rows)) {
  check(`${t}: A deletes own`, await as("authenticated", A, `delete from ${t} where user_id = '${A}'`), 1);
}
const many = (n) =>
  `insert into profile_items (category, title) select 'skills', 'x' from generate_series(1, ${n})`;
check("a person can save up to the limit", await as("authenticated", A, many(500)), 500);
check("nobody can go past the limit", await as("authenticated", A, many(1)), "NR001");
check("one big save cannot skip the limit", await as("authenticated", B, many(501)), "NR001");

const remove = "select public.delete_my_account()";
const direct = "select private.delete_my_account()";
check("visitor cannot delete accounts", await as("anon", "", remove), DENIED);
check("visitor cannot reach the helper", await as("anon", "", direct), DENIED);
check("deleting needs a real person", await as("authenticated", "", remove), DENIED);
check("B deletes B's account", await as("authenticated", B, remove), 1);
const people = await db.query("select id from auth.users");
check("only B's account is gone", people.rows.map((r) => r.id).join(), A);
await db.exec("delete from profile_items where user_id = '" + A + "'");
for (const t of Object.keys(rows)) {
  const left = await db.query(`select 1 from ${t}`);
  check(`${t}: removing an account removes its rows`, left.rows.length, 0);
}
console.log(failures ? `${failures} FAILED` : "All passed");
process.exit(failures ? 1 : 0);
