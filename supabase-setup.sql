-- SponsorScope UK: paste all of this into Supabase > SQL Editor > New query, then press Run.
create table if not exists public.sponsorscope (
  user_id uuid primary key default auth.uid() references auth.users(id) on delete cascade,
  main jsonb,
  lock jsonb,
  updated_at timestamptz default now()
);
alter table public.sponsorscope enable row level security;
create policy "Read my own row"   on public.sponsorscope for select using (auth.uid() = user_id);
create policy "Add my own row"    on public.sponsorscope for insert with check (auth.uid() = user_id);
create policy "Change my own row" on public.sponsorscope for update using (auth.uid() = user_id) with check (auth.uid() = user_id);
