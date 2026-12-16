-- 004 · A random order code (like BF-7K3Q9X) that customers see instead of the counting number, so nobody can tell
-- from their order how many orders the restaurant has. The counting number (no) stays for the database only.
--   orders.code    new, filled in for every order (old ones too), unique
--   place_order    same as before, and also returns the code
--   track_order    same as before, and also returns the code
--   telegram_order the alert shows the code
-- Adds only; the site that is live now keeps working (it still gets 'no'). Safe to run twice.

create or replace function public.new_order_code() returns text
language plpgsql volatile set search_path = public as $$
declare
  abc constant text := '23456789ABCDEFGHJKMNPQRSTUVWXYZ';   -- no 0/O, 1/I/L: easy to read out on the phone
  c text;
begin
  loop
    c := 'BF-';
    for i in 1..6 loop c := c || substr(abc, 1 + floor(random() * length(abc))::int, 1); end loop;
    exit when not exists (select 1 from orders where code = c);
  end loop;
  return c;
end $$;
revoke execute on function public.new_order_code() from public, anon, authenticated;

alter table public.orders add column if not exists code text;
update public.orders set code = public.new_order_code() where code is null;
alter table public.orders alter column code set default public.new_order_code();
alter table public.orders alter column code set not null;
create unique index if not exists orders_code on public.orders (code);

create or replace function public.telegram_order(p_order uuid) returns void
language plpgsql security definer set search_path = public, extensions as $$
declare
  tok text; chat text; o record; msg text;
begin
  select value into tok  from private_config where key = 'telegram_bot_token';
  select value into chat from private_config where key = 'telegram_chat_id';
  if coalesce(tok, '') = '' or coalesce(chat, '') = '' then return; end if;
  select * into o from orders where id = p_order;
  msg := '🍲 Нова поръчка ' || coalesce(o.code, '№' || o.no) || ' — ' || to_char(o.total, 'FM999990.00') || ' €' || chr(10)
      || coalesce((select string_agg('• ' || name || ' × ' || qty, chr(10)) from order_items where order_id = p_order), '') || chr(10) || chr(10)
      || '👤 ' || o.customer_name || coalesce(' · ' || nullif(o.company, ''), '') || chr(10)
      || '📞 ' || o.customer_phone || chr(10)
      || '📍 ' || o.delivery_address || chr(10)
      || '🕐 ' || coalesce(nullif(o.delivery_time, ''), 'Възможно най-скоро')
      || coalesce(chr(10) || '📝 ' || nullif(o.delivery_note, ''), '')
      || case when o.invoice then chr(10) || '🧾 Фактура' || coalesce(' — ЕИК ' || nullif(o.eik, ''), '') else '' end;
  perform net.http_post(
    url  := 'https://api.telegram.org/bot' || tok || '/sendMessage',
    body := jsonb_build_object('chat_id', chat, 'text', msg));
exception when others then
  raise notice 'telegram: %', sqlerrm;   -- an alert that fails never stops the order
end $$;
revoke execute on function public.telegram_order(uuid) from public, anon, authenticated;

create or replace function public.place_order(payload jsonb) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  s        record;
  cfg      jsonb;
  admin    boolean := public.is_admin();
  today    date := (now() at time zone 'Europe/Sofia')::date;
  now_t    time := (now() at time zone 'Europe/Sofia')::time;
  c        jsonb := coalesce(payload->'customer', '{}'::jsonb);
  v_name   text := left(btrim(coalesce(c->>'name', '')), 120);
  v_phone  text := left(btrim(coalesce(c->>'phone', '')), 40);
  v_addr   text := left(btrim(coalesce(c->>'address', '')), 300);
  v_pay    text := case when payload->>'payment' = 'card' then 'card' else 'cash' end;
  item     jsonb;
  d        record;
  q        integer;
  sub      numeric := 0;
  fee      numeric := 0;
  n_lines  integer := 0;
  missing  integer := 0;
  o_id     uuid;
  o_no     bigint;
  o_code   text;
begin
  select * into s from settings where id = 1;
  cfg := coalesce(s.data, '{}'::jsonb);

  if s.menu_date is null or s.menu_date < today then raise exception 'menu_closed'; end if;
  if not admin then
    if coalesce((cfg->>'ordering_on')::boolean, true) = false then raise exception 'ordering_off'; end if;
    if s.menu_date = today and coalesce(cfg->>'order_until', '') ~ '^\d{1,2}:\d{2}$' and now_t > (cfg->>'order_until')::time then
      raise exception 'too_late';
    end if;
    if (select count(*) from orders where customer_phone = v_phone and created_at > now() - interval '10 minutes') >= 5 then
      raise exception 'too_many';
    end if;
  end if;
  if v_name = '' or v_addr = '' or length(regexp_replace(v_phone, '\D', '', 'g')) < 6 then raise exception 'missing_fields'; end if;

  insert into orders (for_date, source, customer_name, customer_phone, customer_email, company, delivery_address,
                      delivery_time, delivery_note, invoice, eik, payment_method)
  values (s.menu_date,
          case when admin and payload->>'source' = 'phone' then 'phone' else 'web' end,
          v_name, v_phone,
          nullif(left(btrim(coalesce(c->>'email', '')), 160), ''),
          nullif(left(btrim(coalesce(c->>'company', '')), 160), ''),
          v_addr,
          nullif(left(btrim(coalesce(c->>'time', '')), 60), ''),
          nullif(left(btrim(coalesce(c->>'note', '')), 500), ''),
          coalesce((c->>'invoice')::boolean, false),
          nullif(left(btrim(coalesce(c->>'eik', '')), 20), ''),
          v_pay)
  returning id, no, code into o_id, o_no, o_code;

  -- real prices, and only dishes that are on the menu right now — never what the browser says.
  -- A dish switched off after the customer opened the page stops the whole order ("unavailable"),
  -- so the website can tell them instead of quietly leaving it out.
  for item in select * from jsonb_array_elements(coalesce(payload->'items', '[]'::jsonb)) loop
    if coalesce(item->>'id', '') !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' then
      missing := missing + 1; continue;
    end if;
    select * into d from dishes where id = (item->>'id')::uuid and available;
    if not found then missing := missing + 1; continue; end if;
    q := greatest(1, least(50, coalesce(nullif(item->>'qty', '')::numeric::integer, 1)));
    insert into order_items (order_id, dish_id, name, price, qty) values (o_id, d.id, d.name, d.price, q);
    sub := sub + d.price * q;
    n_lines := n_lines + 1;
  end loop;
  if missing > 0 then raise exception 'unavailable'; end if;                   -- (each of these undoes the order above)
  if n_lines = 0 then raise exception 'empty'; end if;
  if not admin and sub < coalesce((cfg->>'min_order')::numeric, 0) then raise exception 'min_order'; end if;

  fee := coalesce((cfg->>'delivery_fee')::numeric, 0);
  if coalesce((cfg->>'free_from')::numeric, 0) > 0 and sub >= (cfg->>'free_from')::numeric then fee := 0; end if;
  update orders set subtotal = sub, delivery_fee = fee, total = sub + fee where id = o_id;

  perform public.telegram_order(o_id);
  return jsonb_build_object('id', o_id, 'no', o_no, 'code', o_code, 'total', sub + fee, 'for_date', s.menu_date);
end $$;
grant execute on function public.place_order(jsonb) to anon, authenticated;

create or replace function public.track_order(order_id uuid) returns jsonb
language sql stable security definer set search_path = public as $$
  select jsonb_build_object('no', no, 'code', code, 'status', status, 'for_date', for_date, 'total', total,
                            'delivery_time', delivery_time, 'cancel_reason', cancel_reason)
  from orders where id = order_id;
$$;
grant execute on function public.track_order(uuid) to anon, authenticated;
