-- 005 · The customer's order email in the site's look: lined-paper background, logo, the dishes with their round
-- photos (a letter in a circle when a dish has no photo), the total, the delivery details, a call button and the
-- "Или ела на място" ending. Pictures come from the site (private_config.site_url); without it the email has none.
-- Replaces public.email_order from 003. Both emails show the order code from 004 instead of the counting number.
-- Safe to run twice.

create or replace function public.bg_date(d date) returns text   -- 2026-12-16 → "сряда, 16 декември"
language sql immutable set search_path = public as $$
  select (array['неделя','понеделник','вторник','сряда','четвъртък','петък','събота'])[extract(dow from d)::int + 1]
      || ', ' || extract(day from d)::int || ' '
      || (array['януари','февруари','март','април','май','юни','юли','август','септември','октомври','ноември','декември'])[extract(month from d)::int]
$$;
revoke execute on function public.bg_date(date) from public, anon, authenticated;

create or replace function public.abs_url(site text, u text) returns text   -- '/img/x.jpg' → 'https://site/img/x.jpg'
language sql immutable set search_path = public as $$
  select case
    when coalesce(u, '') = '' then null
    when u ~* '^https?://' then u
    when coalesce(site, '') = '' then null
    else rtrim(site, '/') || '/' || ltrim(u, '/') end
$$;
revoke execute on function public.abs_url(text, text) from public, anon, authenticated;

create or replace function public.email_order(p_order uuid) returns void
language plpgsql security definer set search_path = public, extensions as $$
declare
  k text; sender text; sname text; site text; s jsonb; o record;
  items text; details text; staff jsonb; hdr jsonb; brand text; phone text; tel text;
  rows_c text; logo text; visit_pic text; hand constant text := '''Pangolin'',''Trebuchet MS'',Arial,sans-serif';
  body constant text := 'Arial,Helvetica,sans-serif';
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
  tel   := regexp_replace(phone, '[^0-9+]', '', 'g');
  logo  := abs_url(site, 'img/logo.png');
  visit_pic := abs_url(site, 'img/krem_supa.jpg');
  hdr := jsonb_build_object('api-key', k, 'content-type', 'application/json', 'accept', 'application/json');

  -- the plain list and details, used by the staff email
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

  -- ───────── to the customer, in the site's look ─────────
  if o.customer_email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$' then
    rows_c := coalesce((select string_agg(format(
        '<tr>'
        || '<td width="68" style="padding:10px 0;border-bottom:1px dotted #D6CDC6;vertical-align:middle">%s</td>'
        || '<td style="padding:10px 8px;border-bottom:1px dotted #D6CDC6;vertical-align:middle;font-family:%s;font-size:16px;line-height:1.35;color:#24211D">'
        ||   '<b>%s</b><br><span style="font-size:14px;color:#7A7064">%s × %s €</span></td>'
        || '<td style="padding:10px 0;border-bottom:1px dotted #D6CDC6;vertical-align:middle;text-align:right;white-space:nowrap;font-family:%s;font-size:16px;font-weight:bold;color:#24211D">%s €</td>'
        || '</tr>',
        case when abs_url(site, d.photo) is not null
          then format('<img src="%s" width="56" height="56" alt="" style="display:block;width:56px;height:56px;border-radius:50%%;object-fit:cover;border:3px solid #FFFFFF;box-shadow:0 2px 6px rgba(60,40,20,.18)">', html_esc(abs_url(site, d.photo)))
          else format('<div style="width:52px;height:52px;line-height:52px;border-radius:50%%;border:2px dashed #C9BFAE;text-align:center;font-family:%s;font-size:24px;color:#2F5E34">%s</div>', hand, html_esc(upper(left(i.name, 1)))) end,
        body, html_esc(i.name), i.qty, eur(i.price), body, eur(i.price * i.qty)), '' order by i.name)
      from order_items i left join dishes d on d.id = i.dish_id where i.order_id = p_order), '');

    perform net.http_post(
      url := 'https://api.brevo.com/v3/smtp/email', headers := hdr,
      body := jsonb_build_object(
        'sender', jsonb_build_object('email', sender, 'name', brand),
        'to', jsonb_build_array(jsonb_build_object('email', o.customer_email, 'name', o.customer_name)),
        'replyTo', jsonb_build_object('email', sender, 'name', brand),
        'subject', format('Поръчка %s е приета — %s', coalesce(o.code, o.no::text), brand),
        'htmlContent',
          '<!doctype html><html lang="bg"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
          || '<meta name="color-scheme" content="light only"><link href="https://fonts.googleapis.com/css2?family=Pangolin&display=swap" rel="stylesheet">'
          || format('<title>Поръчка %s</title></head>', coalesce(o.code, o.no::text))
          || '<body style="margin:0;padding:0;background:#F6F3EC">'
          || format('<div style="display:none;max-height:0;overflow:hidden">Получихме поръчка %s за %s €. Благодарим!</div>', coalesce(o.code, o.no::text), eur(o.total))
          || '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F6F3EC;background-image:repeating-linear-gradient(0deg,transparent 0 39px,#E4DED2 39px 40px)"><tr><td align="center" style="padding:24px 12px">'
          || '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px">'
          -- header: logo, "Храна с душа!", phone
          || '<tr><td style="padding:0 4px 16px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
          || case when logo is not null then format('<td width="76" style="vertical-align:middle"><img src="%s" width="68" height="70" alt="%s" style="display:block;width:68px;height:auto"></td>', html_esc(logo), html_esc(brand)) else '' end
          || format('<td style="vertical-align:middle;font-family:%s;font-size:20px;color:#2F5E34">%s</td>', hand, html_esc(coalesce(nullif(s->>'tagline', ''), brand)))
          || format('<td align="right" style="vertical-align:middle"><a href="tel:%s" style="display:inline-block;padding:8px 14px;border:2px solid #B02A2A;border-radius:14px;font-family:%s;font-size:18px;color:#B02A2A;text-decoration:none;white-space:nowrap">%s</a></td>', tel, hand, html_esc(phone))
          || '</tr></table></td></tr>'
          -- the card
          || '<tr><td style="background:#FFFFFF;border-radius:10px;padding:28px 24px;box-shadow:0 10px 30px rgba(60,40,20,.06)">'
          || format('<p style="margin:0 0 4px;font-family:%s;font-size:18px;color:#B02A2A">%s</p>', hand, initcap(left(bg_date(o.for_date), 1)) || substr(bg_date(o.for_date), 2))
          || format('<h1 style="margin:0 0 10px;font-family:%s;font-weight:normal;font-size:34px;line-height:1.15;color:#24211D">Благодарим, %s!</h1>', hand, html_esc(o.customer_name))
          || format('<p style="margin:0 0 20px;font-family:%s;font-size:16px;line-height:1.55;color:#4A4540">Получихме поръчка <b style="color:#24211D">%s</b> и вече я подготвяме. Ако има нещо за уточняване, ще ви се обадим.</p>', body, coalesce(o.code, o.no::text))
          || format('<h2 style="margin:0 0 4px;font-family:%s;font-weight:normal;font-size:26px;color:#B02A2A">Вашата поръчка</h2>', hand)
          || '<table role="presentation" width="100%" cellpadding="0" cellspacing="0">' || rows_c
          || case when o.delivery_fee > 0 then format('<tr><td></td><td style="padding:10px 8px 0;font-family:%s;font-size:15px;color:#4A4540">Доставка</td><td style="padding:10px 0 0;text-align:right;font-family:%s;font-size:15px;color:#4A4540">%s €</td></tr>', body, body, eur(o.delivery_fee)) else '' end
          || format('<tr><td></td><td style="padding:14px 8px 0;font-family:%s;font-size:24px;color:#24211D">Общо</td><td style="padding:14px 0 0;text-align:right;white-space:nowrap;font-family:%s;font-size:22px;font-weight:bold;color:#2F5E34">%s €</td></tr>', hand, body, eur(o.total))
          || '</table>'
          -- delivery details
          || format('<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" style="margin-top:22px;background:#FAF7F1;border-radius:14px"><tr><td style="padding:16px 18px;font-family:%s;font-size:15px;line-height:1.7;color:#24211D">', body)
          || format('<b style="color:#7A7064">Ден:</b> %s<br><b style="color:#7A7064">Час:</b> %s<br><b style="color:#7A7064">Адрес:</b> %s<br><b style="color:#7A7064">Плащане:</b> %s',
               bg_date(o.for_date), html_esc(coalesce(nullif(o.delivery_time, ''), 'Възможно най-скоро')), html_esc(o.delivery_address),
               case when o.payment_method = 'card' then 'с карта' else 'в брой' end)
          || case when o.invoice then '<br><b style="color:#7A7064">Фактура:</b> да' || coalesce(', ЕИК ' || html_esc(nullif(o.eik, '')), '') else '' end
          || coalesce('<br><b style="color:#7A7064">Бележка:</b> ' || html_esc(nullif(o.delivery_note, '')), '')
          || '</td></tr></table>'
          -- call button
          || format('<table role="presentation" cellpadding="0" cellspacing="0" style="margin-top:22px"><tr><td style="border-radius:14px;background:#2F5E34"><a href="tel:%s" style="display:inline-block;padding:14px 24px;font-family:%s;font-size:16px;font-weight:bold;color:#FFFFFF;text-decoration:none">Въпрос или промяна? Обади се: %s</a></td></tr></table>', tel, body, html_esc(phone))
          || '</td></tr>'
          -- "или ела на място"
          || '<tr><td style="padding-top:20px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#EEEFEF;border-radius:10px;overflow:hidden"><tr>'
          || case when visit_pic is not null then format('<td width="200" style="vertical-align:top"><img src="%s" width="200" alt="" style="display:block;width:200px;height:200px;object-fit:cover"></td>', html_esc(visit_pic)) else '' end
          || format('<td style="padding:20px;vertical-align:middle;font-family:%s;color:#24211D"><p style="margin:0 0 8px;font-size:22px;font-weight:bold">Или ела на място</p>', body)
          || format('<p style="margin:0 0 8px;font-size:15px;line-height:1.5;color:#4A4540">%s%s</p>', html_esc(coalesce(s->>'address', '')), coalesce(', всеки ден ' || html_esc(nullif(s->>'shop_hours', '')), ''))
          || format('<p style="margin:0;font-family:%s;font-size:18px;color:#2F5E34">%s</p></td>', hand, html_esc(coalesce(nullif(s->>'tagline', ''), 'Храна с душа!')))
          || '</tr></table></td></tr>'
          -- footer
          || format('<tr><td style="padding:18px 4px 0;font-family:%s;font-size:13px;line-height:1.6;color:#7A7064">%s · %s · <a href="tel:%s" style="color:#B02A2A">%s</a>%s<br>Получавате това писмо, защото направихте поръчка на сайта ни.</td></tr>',
               body, html_esc(brand), html_esc(coalesce(s->>'address', '')), tel, html_esc(phone),
               case when coalesce(site, '') <> '' then format(' · <a href="%s" style="color:#B02A2A">сайт</a>', html_esc(site)) else '' end)
          || '</table></td></tr></table></body></html>'));
  end if;

  -- ───────── to the staff ─────────
  select jsonb_agg(jsonb_build_object('email', email)) into staff from admin_emails;
  if staff is not null then
    perform net.http_post(
      url := 'https://api.brevo.com/v3/smtp/email', headers := hdr,
      body := jsonb_build_object(
        'sender', jsonb_build_object('email', sender, 'name', brand),
        'to', staff,
        'subject', format('Нова поръчка %s — %s € — %s', coalesce(o.code, o.no::text), eur(o.total), o.customer_name),
        'htmlContent', format('<div style="font-family:Arial,sans-serif;color:#24211D;max-width:560px">'
          || '<h2 style="margin:0 0 8px">Нова поръчка %s</h2>'
          || '<p style="font-size:15px;line-height:1.6;margin:0 0 16px"><b>%s</b>%s<br>Тел.: <a href="tel:%s">%s</a>%s</p>'
          || '%s%s%s</div>',
          coalesce(o.code, o.no::text), html_esc(o.customer_name), coalesce(' · ' || html_esc(nullif(o.company, '')), ''),
          regexp_replace(o.customer_phone, '[^0-9+]', '', 'g'), html_esc(o.customer_phone),
          coalesce('<br>Имейл: ' || html_esc(nullif(o.customer_email, '')), ''),
          items, details,
          case when coalesce(site, '') <> '' then format('<p><a href="%s#admin/orders" style="display:inline-block;padding:12px 20px;background:#2F5E34;color:#FFFFFF;border-radius:12px;text-decoration:none;font-weight:bold">Отвори поръчките в админ панела</a></p>', html_esc(rtrim(site, '/'))) else '' end)));
  end if;
exception when others then
  raise notice 'email_order: %', sqlerrm;   -- an email that fails never stops the order
end $$;
revoke execute on function public.email_order(uuid) from public, anon, authenticated;
