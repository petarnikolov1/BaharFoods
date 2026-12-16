-- 003 · An email on every new order: one to the customer (when the order has an email) and one to every staff
-- email (public.admin_emails). Sent through Brevo (brevo.com, free plan: 300 emails a day) with pg_net.
-- Stays off until private_config has these rows (put in by the owner in Supabase › SQL Editor, never in a file):
--   brevo_api_key   the Brevo API key
--   mail_from       the sender address verified in Brevo
--   mail_from_name  optional, the name people see (default: the restaurant name from the settings)
--   site_url        optional, the site address, for the "open the admin" link in the staff email
-- A mail that fails never stops an order. Safe to run twice. Adds only.

create or replace function public.html_esc(t text) returns text
language sql immutable set search_path = public as $$
  select replace(replace(replace(replace(t, '&', '&amp;'), '<', '&lt;'), '>', '&gt;'), '"', '&quot;')   -- null stays null
$$;
revoke execute on function public.html_esc(text) from public, anon, authenticated;

create or replace function public.eur(n numeric) returns text   -- 12.4 → 12,40
language sql immutable set search_path = public as $$ select replace(to_char(n, 'FM999990.00'), '.', ',') $$;
revoke execute on function public.eur(numeric) from public, anon, authenticated;

create or replace function public.email_order(p_order uuid) returns void
language plpgsql security definer set search_path = public, extensions as $$
declare
  k text; sender text; sname text; site text; s jsonb; o record;
  items text; details text; staff jsonb; hdr jsonb; brand text; phone text;
begin
  select value into k      from private_config where key = 'brevo_api_key';
  select value into sender from private_config where key = 'mail_from';
  if coalesce(k, '') = '' or coalesce(sender, '') = '' then return; end if;
  select value into sname from private_config where key = 'mail_from_name';
  select value into site  from private_config where key = 'site_url';
  select data into s from settings where id = 1;
  select * into o from orders where id = p_order;
  if not found then return; end if;
  brand := coalesce(nullif(sname, ''), s->>'name', 'Bahar Foods');
  phone := coalesce(s->>'phone', '');

  items := coalesce((select string_agg(format(
      '<tr><td style="padding:6px 0;border-bottom:1px solid #eee">%s × %s</td><td style="padding:6px 0;border-bottom:1px solid #eee;text-align:right;white-space:nowrap">%s €</td></tr>',
      html_esc(i.name), i.qty, eur(i.price * i.qty)), '' order by i.name)
    from order_items i where i.order_id = p_order), '');
  items := '<table style="width:100%;border-collapse:collapse;font-size:15px">' || items
    || case when o.delivery_fee > 0 then format('<tr><td style="padding:6px 0">Доставка</td><td style="padding:6px 0;text-align:right">%s €</td></tr>', eur(o.delivery_fee)) else '' end
    || format('<tr><td style="padding:10px 0;font-weight:bold">Общо</td><td style="padding:10px 0;text-align:right;font-weight:bold;white-space:nowrap">%s €</td></tr></table>', eur(o.total));
  details := format('<p style="font-size:15px;line-height:1.6;margin:16px 0">'
      || '<b>Ден:</b> %s<br><b>Час:</b> %s<br><b>Адрес:</b> %s<br><b>Плащане:</b> %s%s%s</p>',
      to_char(o.for_date, 'DD.MM.YYYY'),
      html_esc(coalesce(nullif(o.delivery_time, ''), 'Възможно най-скоро')),
      html_esc(o.delivery_address),
      case when o.payment_method = 'card' then 'с карта' else 'в брой' end,
      case when o.invoice then '<br><b>Фактура:</b> да' || coalesce(', ЕИК ' || html_esc(nullif(o.eik, '')), '') else '' end,
      coalesce('<br><b>Бележка:</b> ' || html_esc(nullif(o.delivery_note, '')), ''));
  hdr := jsonb_build_object('api-key', k, 'content-type', 'application/json', 'accept', 'application/json');

  -- to the customer
  if o.customer_email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$' then
    perform net.http_post(
      url := 'https://api.brevo.com/v3/smtp/email', headers := hdr,
      body := jsonb_build_object(
        'sender', jsonb_build_object('email', sender, 'name', brand),
        'to', jsonb_build_array(jsonb_build_object('email', o.customer_email, 'name', o.customer_name)),
        'replyTo', jsonb_build_object('email', sender, 'name', brand),
        'subject', format('Поръчка №%s е приета — %s', o.no, brand),
        'htmlContent', format('<div style="font-family:Arial,sans-serif;color:#24211D;max-width:560px">'
          || '<h2 style="margin:0 0 8px">Благодарим, %s!</h2>'
          || '<p style="font-size:15px;line-height:1.6;margin:0 0 16px">Получихме поръчка <b>№%s</b>. Ще ви се обадим, ако има нещо за уточняване.</p>'
          || '%s%s<p style="font-size:15px;line-height:1.6">Въпроси или промяна: <a href="tel:%s">%s</a>.</p>'
          || '<p style="font-size:15px;margin-top:24px">%s<br><span style="color:#7A7064">%s</span></p></div>',
          html_esc(o.customer_name), o.no, items, details,
          regexp_replace(phone, '[^0-9+]', '', 'g'), html_esc(phone), html_esc(brand), html_esc(coalesce(s->>'address', '')))));
  end if;

  -- to the staff
  select jsonb_agg(jsonb_build_object('email', email)) into staff from admin_emails;
  if staff is not null then
    perform net.http_post(
      url := 'https://api.brevo.com/v3/smtp/email', headers := hdr,
      body := jsonb_build_object(
        'sender', jsonb_build_object('email', sender, 'name', brand),
        'to', staff,
        'subject', format('Нова поръчка №%s — %s € — %s', o.no, eur(o.total), o.customer_name),
        'htmlContent', format('<div style="font-family:Arial,sans-serif;color:#24211D;max-width:560px">'
          || '<h2 style="margin:0 0 8px">Нова поръчка №%s</h2>'
          || '<p style="font-size:15px;line-height:1.6;margin:0 0 16px"><b>%s</b>%s<br>Тел.: <a href="tel:%s">%s</a>%s</p>'
          || '%s%s%s</div>',
          o.no, html_esc(o.customer_name), coalesce(' · ' || html_esc(nullif(o.company, '')), ''),
          regexp_replace(o.customer_phone, '[^0-9+]', '', 'g'), html_esc(o.customer_phone),
          coalesce('<br>Имейл: ' || html_esc(nullif(o.customer_email, '')), ''),
          items, details,
          case when coalesce(site, '') <> '' then format('<p><a href="%s#admin">Отвори админ панела</a></p>', html_esc(site)) else '' end)));
  end if;
exception when others then
  raise notice 'email_order: %', sqlerrm;   -- an email that fails never stops the order
end $$;
revoke execute on function public.email_order(uuid) from public, anon, authenticated;

-- Runs when the order is committed, so its dishes are already there.
create or replace function public.email_order_on_insert() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  perform public.email_order(new.id);
  return null;
end $$;
revoke execute on function public.email_order_on_insert() from public, anon, authenticated;

drop trigger if exists orders_email on public.orders;
create constraint trigger orders_email after insert on public.orders
  deferrable initially deferred for each row execute function public.email_order_on_insert();
