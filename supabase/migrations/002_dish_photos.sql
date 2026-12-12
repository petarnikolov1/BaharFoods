-- 002 · A photo for each dish (optional).
--   dishes.photo   the picture's address: a file in the "dish-photos" storage folder, or one of the site's own
--                  pictures (/img/…). Empty = the dish has no photo and the menu shows it as a plain line.
--   dish-photos    a public storage folder: anyone can look at the pictures, only staff can add, change or remove them.
-- Safe to run twice. Adds only; nothing is renamed or dropped.

alter table public.dishes add column if not exists photo text;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('dish-photos', 'dish-photos', true, 3145728, array['image/jpeg', 'image/png', 'image/webp'])
on conflict (id) do nothing;

drop policy if exists "staff read dish photos" on storage.objects;
create policy "staff read dish photos" on storage.objects for select to authenticated
  using (bucket_id = 'dish-photos' and public.is_admin());
drop policy if exists "staff add dish photos" on storage.objects;
create policy "staff add dish photos" on storage.objects for insert to authenticated
  with check (bucket_id = 'dish-photos' and public.is_admin());
drop policy if exists "staff change dish photos" on storage.objects;
create policy "staff change dish photos" on storage.objects for update to authenticated
  using (bucket_id = 'dish-photos' and public.is_admin()) with check (bucket_id = 'dish-photos' and public.is_admin());
drop policy if exists "staff remove dish photos" on storage.objects;
create policy "staff remove dish photos" on storage.objects for delete to authenticated
  using (bucket_id = 'dish-photos' and public.is_admin());
