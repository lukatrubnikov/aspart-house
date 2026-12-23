"""Локальный прототип «Аспарт Хаус» на Python 3.11+."""
from __future__ import annotations

import argparse
import calendar
import html
import json
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, timedelta
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import parse_qs

import аккаунты as accounts
import слоты_записи as booking_slots
import тренерабаза as coach_catalog
import заявки as records
import тренировки as training
from wsgiref.simple_server import make_server

HERE = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("ASPART_DATABASE", HERE / "bookings.sqlite3"))
CHAT_ROLES = {"athlete", "coach"}
CHAT_LIMIT = 1000
PROFILE_PHOTO_LIMIT = 5 * 1024 * 1024
SPORT = "Функциональная тренировка"
MONTHS = ("Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
          "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь")


@dataclass(frozen=True)
class Venue:
    key: str
    name: str
    location: str
    rental: int
    description: str


STUDIO = Venue(
    "studio", "Студия «Темп»", "Хамовники · 0,8 км", 400,
    "Крытый зал для индивидуальных тренировок. Есть инвентарь и раздевалка.",
)
OUTDOORS = Venue(
    "outdoors", "Площадка «Лужники»", "Открытая площадка · 1,3 км", 0,
    "Уличная площадка со спортивным оборудованием. Подходит для занятий на свежем воздухе.",
)
VENUES = {venue.key: venue for venue in (STUDIO, OUTDOORS)}


def connect():
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return closing(db)


def initialize():
    with connect() as db, db:
        accounts.initialize(db)
        coach_catalog.initialize(db)
        booking_slots.initialize(db, coach_catalog.BY_EMAIL)
        records.initialize(db)
        training.initialize(db)


def account_bookings(account):
    with connect() as db:
        return records.participants(db, account["id"])


def booking_url(booking):
    return f'/bookings/{booking["id"]}'


def escape(value):
    return html.escape(str(value), quote=True)


def link(label, url, tone="secondary"):
    return f'<a class="button {tone}" href="{escape(url)}">{escape(label)}</a>'


def submit_button(url, label):
    return (f'<form method="post" action="{url}">'
            f'<button class="button primary">{escape(label)}</button></form>')


def detail(title, text):
    return f'<div><strong>{escape(title)}</strong><p>{escape(text)}</p></div>'


def card(content, tone=""):
    return f'<section class="card {tone}">{content}</section>'


def heading(kicker, title, subtitle="", hero=False, cover=False):
    content = f'<small>{escape(kicker)}</small><h1>{escape(title)}</h1>'
    if subtitle:
        content += f'<p>{escape(subtitle)}</p>'
    return card(content, "hero cover" if cover else "hero") if hero else f'<section class="heading">{content}</section>'


def tile(title, text, url, badge="", tone=""):
    kicker = f'<small>{escape(badge)}</small>' if badge else ""
    return f'<a class="card tile {tone}" href="{escape(url)}">{kicker}{detail(title, text)}</a>'


def note(text):
    return f'<p class="note">{escape(text)}</p>'


NAV_ICONS = {
    "Главная": "M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3z",
    "Тренеры": "M4 9v6m4-9v12m8-12v12m4-9v6M8 12h8",
    "Чат": "M4 4h16a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H9l-5 4v-4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM8 10h8m-8 3h6",
    "Расписание": "M4 6h16v15H4zM8 3v5m8-5v5M4 11h16m-12 5h2m4 0h2",
    "Дневник": "M6 3h14v18H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zm1 0v18m4-13h5m-5 4h5",
    "Доступность": "M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0zM12 8v4l3 2",
}


def nav_icon(label):
    return (f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            f'<path d="{NAV_ICONS[label]}"/></svg>')


def chat_tab(account, active):
    if not account or account["role"] not in CHAT_ROLES:
        return ""
    role = account["role"]
    with connect() as db:
        count = sum(row["count"] for row in records.unread(db, account["id"]))
    selected = ' aria-current="page"' if active else ""
    hidden = " hidden" if not count else ""
    return f"""<a href="/{role}/chat" class="chat-tab" data-chat-role="{role}" aria-label="Чат" title="Чат" aria-describedby="chat-unread"{selected}>
{nav_icon("Чат")}
<span id="chat-unread" class="chat-badge" aria-live="polite" aria-label="Непрочитанных: {count}"{hidden}>{count}</span></a>"""


def profile_avatar(account, large=False):
    style = "profile-avatar large" if large else "profile-avatar"
    if account["has_photo"]:
        return f'<img class="{style}" src="/account/photo" alt="">'
    initials = "".join(word[0].upper() for word in account["name"].split()[:2])
    return f'<span class="{style}" aria-hidden="true">{escape(initials)}</span>'


def bottom_navigation(account, active, chat_active):
    role = account["role"]
    if role == "athlete":
        left = (("/athlete/home", "Главная"), ("/search", "Тренеры"))
        right = (("/athlete/schedule", "Расписание"), ("/athlete/journal", "Дневник"))
    elif role == "coach":
        left = (("/coach/bookings", "Главная"),)
        right = (("/coach/schedule", "Расписание"),)
    else:
        left = (("/venue/bookings", "Главная"),)
        right = (("/venue/availability", "Доступность"),)

    def tabs(links):
        items = []
        for url, label in links:
            selected = ' aria-current="page"' if url == active else ""
            items.append(f'<a href="{url}" aria-label="{label}" title="{label}"{selected}>{nav_icon(label)}</a>')
        return "".join(items)

    columns = len(left) + len(right) + (role in CHAT_ROLES)
    return (f'<nav class="bottom-nav" style="--tabs: {columns}" aria-label="Основное меню">'
            f'{tabs(left)}{chat_tab(account, chat_active)}{tabs(right)}</nav>')


def layout(content, footer="", back="", *, account=None, chat_active=False, active_tab=None, back_below=False):
    back_link = f'<a class="back" href="{escape(back)}" aria-label="Назад">‹</a>' if back else ""
    if back and back_below:
        back_link = f'<a class="back back-below" href="{escape(back)}"><span aria-hidden="true">←</span> Назад</a>'
    header_back = "" if back_below else back_link
    below_header = back_link if back_below else ""
    actions = f'<footer aria-label="Действия">{footer}</footer>' if footer else ""
    navigation = bottom_navigation(account, active_tab, chat_active) if account else ""
    profile = ""
    if account:
        avatar = profile_avatar(account) if account["has_photo"] else (
            '<svg class="profile-avatar" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.6" stroke-linecap="round" aria-hidden="true">'
            '<circle cx="12" cy="8" r="3.2"/><path d="M5 19a7 7 0 0 1 14 0"/></svg>'
        )
        profile = f'<a class="profile-link" href="/account" aria-label="Профиль" title="Профиль">{avatar}</a>'
    page_class = ' class="with-bottom-nav"' if navigation else ""
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#111014"><link rel="stylesheet" href="/style.css"><script src="/chat.js" defer></script><title>Аспарт Хаус</title></head>
<body><main{page_class}><header><div class="header-brand"><strong>АСПАРТ / ХАУС</strong>{profile}</div>{header_back}<span class="chip">МОСКВА</span></header>
{below_header}{content}{actions}{navigation}</main></body></html>"""


def lesson(venue, coach, venue_account, coach_rate, starts_at):
    price = coach_catalog.rubles
    rows = (("Тренер", coach), ("Площадка", venue.name), ("Организатор", venue_account),
            ("Тренировка", price(coach_rate)), ("Аренда площадки", price(venue.rental)))
    fields = "".join(f'<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>'
                     for label, value in rows if value)
    total = price(coach_rate + venue.rental)
    return card(f'<h2>{escape(SPORT)}</h2><p class="lesson-time">'
                f'{escape(booking_slots.display_time(starts_at))} · 50 минут</p>'
                f'<dl class="lesson-details">{fields}<div class="lesson-total">'
                f'<dt>Итого</dt><dd>{total}</dd></div></dl>', "lesson")


def agreements(venue, stage):
    statuses = [
        ("Спортсмен", "Условия приняты", bool(stage)),
        ("Тренер", "Подтверждено", stage in ("venue", "confirmed")),
    ]
    if venue.rental:
        statuses.append(("Площадка", "Подтверждено", stage == "confirmed"))
    rows = (f'<div class="status {"accepted" if approved else "pending"}"><strong>{role}</strong>'
            f'<span>{label if approved else "Ждём ответа"}</span></div>'
            for role, label, approved in statuses)
    return card("".join(rows))


def role_home(role):
    return "/athlete/home" if role == "athlete" else f"/{role}/bookings"


def welcome():
    return layout(
        heading("МОСКВА · ХАМОВНИКИ", "СПОРТ\nБЛИЖЕ",
                "Тренер и площадка рядом с домом.", hero=True, cover=True),
        link("Создать аккаунт", "/register", "primary") + link("Войти", "/login"),
    )


def auth_form(path, values=None, error=""):
    values = values or {}
    signup = path == "/register"
    title = "Создать аккаунт" if signup else "Войти"
    feedback = f'<p class="chat-error" role="alert">{escape(error)}</p>' if error else ""
    identity = ""
    if signup:
        options = '<option value="">Выберите роль</option>'
        for role, name in accounts.ROLES.items():
            selected = " selected" if values.get("role") == role else ""
            options += f'<option value="{role}"{selected}>{name}</option>'
        identity = f"""<label for="name">Имя или название площадки</label>
<input id="name" name="name" value="{escape(values.get('name', ''))}" autocomplete="name" maxlength="80" required>
<label for="role">Роль в приложении</label><select id="role" name="role" required>{options}</select>"""
    password_options = 'autocomplete="new-password" minlength="8"' if signup else 'autocomplete="current-password"'
    form = f"""<form class="auth-form" method="post" action="{path}">{feedback}{identity}
<label for="email">Электронная почта</label>
<input id="email" name="email" type="email" value="{escape(values.get('email', ''))}" autocomplete="email" maxlength="254" required>
<label for="password">Пароль</label>
<input id="password" name="password" type="password" {password_options} maxlength="128" required>
<button class="button primary">{title}</button></form>"""
    switch = link("Уже есть аккаунт? Войти", "/login", "plain") if signup else link("Создать аккаунт", "/register", "plain")
    return layout(heading("АККАУНТ", title) + card(form) + switch
                 , back="/")


def account_page(account, *, saved=False, error="", name=None):
    role = account["role"]
    panel = link("Администрирование", "/admin") if is_admin(account) else ""
    feedback = f'<p class="chat-error" role="alert">{escape(error)}</p>' if error else ""
    if saved:
        feedback = '<p class="profile-saved" role="status">Профиль обновлён</p>'
    form = f"""<form class="auth-form" method="post" action="/account" enctype="multipart/form-data">
{profile_avatar(account, large=True)}
<label for="profile-name">Имя</label>
<input id="profile-name" name="name" autocomplete="name" value="{escape(account["name"] if name is None else name)}" maxlength="80" required>
<label for="profile-photo">Фото профиля</label>
<input id="profile-photo" name="photo" type="file" accept="image/jpeg,image/png,image/webp">
<p>JPEG, PNG или WebP до 5 МБ.</p>
{feedback}
<button class="button primary">Сохранить профиль</button></form>"""
    return layout(heading("АККАУНТ", "Профиль")
                  + card(detail(accounts.ROLES[role], account["email"])) + card(form) + panel,
                  '<form method="post" action="/logout"><button class="button secondary">Выйти</button></form>',
                  back=role_home(role), account=account, back_below=True)


def profile_submit(env, start, account):
    def invalid(message, name=None):
        return respond(start, "400 Bad Request", account_page(account, error=message, name=name).encode())

    content_type = env.get("CONTENT_TYPE", "")
    try:
        size = int(env.get("CONTENT_LENGTH") or "0")
    except ValueError:
        size = 0
    if not 0 < size <= PROFILE_PHOTO_LIMIT + 8192:
        return invalid("Выберите фото размером до 5 МБ.")
    if not content_type.lower().startswith("multipart/form-data;") or "\n" in content_type or "\r" in content_type:
        return invalid("Не удалось прочитать форму профиля.")
    body = env["wsgi.input"].read(size)
    form = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("latin-1") + b"\r\n\r\n" + body)
    if not form.is_multipart() or form.defects:
        return invalid("Не удалось прочитать форму профиля.")
    fields = {part.get_param("name", header="content-disposition"): part for part in form.iter_parts()}
    name_part = fields.get("name")
    name = " ".join((name_part.get_payload(decode=True) or b"").decode("utf-8", errors="replace").split()) if name_part else ""
    if not 1 <= len(name) <= 80:
        return invalid("Укажите имя длиной от 1 до 80 символов.")
    photo = None
    photo_part = fields.get("photo")
    if photo_part and photo_part.get_filename():
        image = photo_part.get_payload(decode=True) or b""
        if len(image) > PROFILE_PHOTO_LIMIT:
            return invalid("Выберите фото размером до 5 МБ.", name)
        if image.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif image.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif image.startswith(b"RIFF") and image[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            return invalid("Выберите изображение в формате JPEG, PNG или WebP.", name)
        photo = (mime, image)
    with connect() as db, db:
        accounts.update_profile(db, account["id"], name, photo)
    return redirect(start, "/account?saved=1")


def auth_submit(env, start, path, token):
    values = {key: items[0] for key, items in read_form(env, 8192).items()}
    email = values.get("email", "").strip().casefold()
    password = values.get("password", "")
    valid_login = len(email) <= 254 and accounts.EMAIL.fullmatch(email) and 8 <= len(password) <= 128
    error = ""
    account_id = None
    if path == "/register":
        name = values.get("name", "").strip()
        role = values.get("role")
        if not (valid_login and 1 <= len(name) <= 80 and role in accounts.ROLES and not email.endswith(".invalid")):
            error = "Укажите имя, роль, корректную почту и пароль от 8 до 128 символов."
        else:
            account_id = accounts.register(DATABASE, name, email, password, role)
            if account_id is None:
                error = "На эту почту уже зарегистрирован аккаунт."
    else:
        if valid_login:
            account_id = accounts.authenticate(DATABASE, email, password)
        if account_id is None:
            error = "Проверьте почту и пароль."
    if error:
        return respond(start, "400 Bad Request", auth_form(path, values, error).encode())
    fresh = accounts.start_session(DATABASE, account_id, token)
    if not fresh:
        return respond(start, "403 Forbidden", auth_form(path, values, "Вход недоступен.").encode())
    account = accounts.current_account(DATABASE, fresh)
    return redirect(start, role_home(account["role"]) if account else "/", accounts.session_cookies(fresh, env))


def catalog_filters(query):
    filters = parse_qs(query)
    focus = filters.get("focus", [""])[0]
    raw_price = filters.get("max_price", [""])[0].strip()
    focuses = dict.fromkeys(profile.focus for profile in coach_catalog.PROFILES)
    if focus not in focuses:
        focus = ""
    price = int(raw_price) if raw_price.isascii() and raw_price.isdecimal() and len(raw_price) <= 7 else None
    options = '<option value="">Все виды</option>'
    for label in focuses:
        selected = " selected" if focus == label else ""
        options += f'<option value="{escape(label)}"{selected}>{escape(label)}</option>'
    feedback = '<p class="chat-error" role="alert">Укажите максимальную цену целым числом.</p>' if raw_price and price is None else ""
    form = f"""<form class="auth-form catalog-filter" method="get" action="/search">
<label for="focus">Вид тренировки</label><select id="focus" name="focus">{options}</select>
<label for="max-price">Максимальная цена, ₽</label>
<input id="max-price" name="max_price" type="number" inputmode="numeric" min="0" max="9999999" step="1"
 value="{escape(raw_price)}" placeholder="Например, 1500">
{feedback}<button class="button primary">Применить фильтры</button>
{link("Сбросить фильтры", "/search", "plain") if focus or raw_price else ""}
</form>"""
    return card(form), focus, price


def search(account, query=""):
    blocks = ((10, 13, 57, 38), (77, 10, 87, 56), (186, 2, 70, 44), (271, 3, 68, 67),
              (16, 71, 77, 50), (107, 83, 56, 39), (185, 66, 74, 57), (275, 87, 72, 35),
              (0, 141, 55, 49), (68, 135, 94, 57), (185, 143, 69, 55), (270, 144, 50, 45))
    rectangles = "".join(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8"/>'
                         for x, y, w, h in blocks)
    map_view = f"""<section class="map" aria-label="Схема площадок в Хамовниках">
<svg aria-hidden="true" viewBox="0 0 350 208" preserveAspectRatio="none">{rectangles}
<path d="M0 164 350 113 350 143 0 198Z"/></svg><small>ХАМОВНИКИ</small>
<a class="chip studio" href="/studio/terms">Студия «Темп»</a>
<a class="chip outdoors" href="/outdoors/terms">Лужники</a></section>"""
    places = "".join(
        tile(venue.name, venue.location, f"/{venue.key}/terms", "Площадка бесплатно" if not venue.rental else coach_catalog.rubles(venue.rental) + " за площадку", "soft")
        for venue in VENUES.values()
    )
    filters, focus, price = catalog_filters(query)
    with connect() as db:
        active = {coach["email"] for coach in records.options(db, "coach")}
    coaches = "".join(coach_card(profile) for profile in coach_catalog.PROFILES
                      if profile.email in active and (not focus or profile.focus == focus)
                      and (price is None or profile.rate <= price))
    if not coaches:
        coaches = card(detail("Тренеры не найдены", "Измените вид тренировки или максимальную цену."))
    return layout(heading("МОСКВА / ХАМОВНИКИ", "Тренеры рядом", "Радиус 2 км") + map_view
                  + '<h2 class="section-title">Тренеры</h2>' + filters + coaches
                  + note("Оценки в каталоге демонстрационные.")
                  + '<h2 class="section-title">Площадки</h2>' + places, link("Мои заявки", "/athlete/bookings"),
                  account=account, active_tab="/search")


def coach_rating(profile):
    value = escape(profile.rating.replace(".", ","))
    return (f'<span class="coach-rating" aria-label="Демонстрационная оценка {value} из 5">'
            f'<span aria-hidden="true">★</span> {value}</span>')


def portrait(profile, *, large=False):
    size = 240 if large else 76
    loading = "eager" if large or profile.slug == "anna" else "lazy"
    return (f'<img class="coach-photo" src="/portraits/{profile.slug}.jpg" '
            f'width="{size}" height="{size}" alt="" loading="{loading}">')


def coach_card(profile):
    return (f'<a class="card coach-card" href="/coaches/{profile.slug}">{portrait(profile)}'
            f'<div><strong>{escape(profile.name)}</strong><p>{escape(profile.focus)}</p>'
            f'<p class="coach-price">от {coach_catalog.rubles(profile.rate)} за занятие</p></div>'
            f'{coach_rating(profile)}</a>')


def venue_choice(venue, coach_id, coach_rate):
    price = coach_catalog.rubles(venue.rental) if venue.rental else "Бесплатно"
    charge = f'{price} за аренду' if venue.rental else price
    total = coach_catalog.rubles(coach_rate + venue.rental)
    return (f'<a class="card tile venue-choice" href="/{venue.key}/terms?coach={coach_id}">'
            f'<div class="venue-choice-title"><strong>{escape(venue.name)}</strong>'
            f'<span class="chip {"waiting" if venue.rental else "approved"}">{charge}</span></div>'
            f'<p>{escape(venue.description)}</p><p>{escape(venue.location)}</p>'
            f'<p class="venue-total">С тренером · {total} за занятие</p></a>')


def coach_profile(account, profile):
    booking = ""
    if account["role"] == "athlete":
        with connect() as db:
            coach = db.execute("SELECT id FROM accounts WHERE email=? AND role='coach'", (profile.email,)).fetchone()
        if coach:
            booking = '<h2 class="section-title">Где тренироваться</h2>' + "".join(
                venue_choice(venue, coach["id"], profile.rate) for venue in VENUES.values()
            )
    content = (
        f'<section class="hero profile-hero">{portrait(profile, large=True)}'
        f'<div class="profile-copy"><small>{escape(profile.focus.upper())}</small>'
        f'<h1>{escape(profile.name)}</h1>'
        f'<p>{coach_catalog.rubles(profile.rate)} / занятие · 50 минут</p></div>'
        f'{coach_rating(profile)}</section>'
        + '<h2 class="section-title">Персональная тренировка</h2>'
        + f'<p>{escape(profile.bio)}</p>'
        + note("Демонстрационный профиль и оценка. Подтверждение тренером доступно для реальных аккаунтов.")
    )
    return layout(content + booking, back="/search" if account["role"] == "athlete" else "/", account=account)


def select_account(label, field, roster, selected=None):
    choices = []
    for row in roster:
        is_selected = " selected" if row["id"] == selected else ""
        rate = f' · {coach_catalog.rubles(coach_catalog.rate_for(row["email"]))}' if field == "coach" else ""
        choices.append(f'<option value="{row["id"]}"{is_selected}>{escape(row["name"])}{rate}</option>')
    return (f'<label for="{field}">{label}</label><select required name="{field}" id="{field}">'
            f'<option value="">Выберите</option>{"".join(choices)}</select>')


def terms(account, venue, error="", selected_coach=None, selected_day="", selected_venue=None):
    current = booking_slots.now()
    day = booking_slots.booking_day(selected_day, current) or current.date()
    last_day = current.date() + timedelta(days=booking_slots.BOOKING_DAYS)
    with connect() as db:
        coaches = records.options(db, "coach")
        venues = records.options(db, "venue") if venue.rental else []
        valid_venue = not venue.rental or any(row["id"] == selected_venue for row in venues)
        chosen = next((row for row in coaches if row["id"] == selected_coach), None)
        free = records.free_slots(db, account["id"], selected_coach, venue.key, selected_venue, day, current) if (
            chosen and valid_venue
        ) else []
    price = coach_catalog.rubles(coach_catalog.rate_for(chosen["email"]) + venue.rental) if chosen else None
    content = heading("НОВОЕ ЗАНЯТИЕ", venue.name, f"{price} за занятие" if price else venue.description)
    if venue.rental:
        content += note(f"Аренда площадки · {coach_catalog.rubles(venue.rental)} к ставке тренера.")
    if error:
        content += f'<p class="chat-error" role="alert">{escape(error)}</p>'
    if not coaches:
        content += card(detail("Тренеров пока нет", "Доступное время появится после регистрации тренера."))
        return layout(content, back="/search", account=account)

    if venue.rental and not venues:
        content += card(detail("Площадка пока недоступна", "Для записи нужен зарегистрированный представитель площадки."))
        return layout(content, back="/search", account=account)

    url = f"/{venue.key}/terms"
    representative = select_account("Представитель площадки", "venue", venues, selected_venue) if venue.rental else ""
    content += card(f"""<form class="auth-form" method="get" action="{url}">
{select_account("Тренер", "coach", coaches, selected_coach)}{representative}
<label for="booking-day">Дата тренировки</label>
<input id="booking-day" name="day" type="date" value="{day}" min="{current.date()}" max="{last_day}" required>
<button class="button secondary">Показать свободное время</button></form>""")
    if chosen and valid_venue:
        content += '<h2 class="section-title">Свободное время</h2>'
        if not free:
            content += card(detail("На эту дату свободных слотов нет", "Выберите другую дату или других участников."))
        else:
            venue_field = f'<input type="hidden" name="venue" value="{selected_venue}">' if venue.rental else ""
            slots = "".join(
                f'<button class="button secondary" type="submit" name="start" value="{start}">{start[-5:]}</button>'
                for start in free
            )
            content += card(f"""<form class="auth-form" method="post" action="{url}">
<input type="hidden" name="coach" value="{chosen['id']}">{venue_field}
{note("Нажмите на время, чтобы отправить заявку. Слот резервируется сразу.")}
<div class="slot-grid">{slots}</div></form>""")
        content += note("Время Москвы. Длительность занятия — 50 минут.")
    return layout(content, back="/search", account=account)


STAGE_LABELS = {"coach": "Ждём решения тренера", "venue": "Ждём решения площадки", "confirmed": "Подтверждено"}


def training_cards(bookings, account):
    return "".join(tile(VENUES[b["venue_key"]].name,
                        (b["coach"] if account["role"] == "athlete" else b["athlete"]) + " · " + booking_slots.display_time(b["starts_at"]),
                        booking_url(b), STAGE_LABELS[b["stage"]]) for b in sorted(bookings, key=lambda row: row["starts_at"]))


WEEKDAYS = ("Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье")


def availability_page(account, values=None, error="", saved=False):
    if values is None:
        with connect() as db:
            hours = booking_slots.weekly_hours(db, account["id"])
        values = {}
        for day, (opens, closes) in hours.items():
            values.update({f"open-{day}": "1", f"from-{day}": booking_slots.format_minute(opens),
                           f"to-{day}": booking_slots.format_minute(closes)})
    rows = []
    for day, name in enumerate(WEEKDAYS):
        checked = " checked" if values.get(f"open-{day}") == "1" else ""
        opens = escape(values.get(f"from-{day}", "09:00"))
        closes = escape(values.get(f"to-{day}", "18:00"))
        rows.append(f"""<fieldset class="availability-day">
<legend>{name}</legend>
<label class="availability-toggle"><input type="checkbox" name="open-{day}" value="1"{checked}>Доступен</label>
<div class="availability-hours"><label>С <input type="time" name="from-{day}" value="{opens}"></label>
<label>До <input type="time" name="to-{day}" value="{closes}"></label></div></fieldset>""")
    feedback = f'<p class="chat-error" role="alert">{escape(error)}</p>' if error else ""
    if saved:
        feedback = '<p role="status">График сохранён.</p>'
    form = (f'<form class="auth-form" method="post" action="/{account["role"]}/availability">'
            f'{feedback}{"".join(rows)}<button class="button primary">Сохранить график</button></form>')
    return layout(heading("КАБИНЕТ", "Доступность", "График повторяется каждую неделю. Время Москвы.")
                  + card(form) + note("Изменения применяются к новым записям. Занятия в расписании сохраняются."),
                  back=f'/{account["role"]}/bookings', account=account)


def availability_submit(account, env, start):
    values = {key: items[0] for key, items in read_form(env, 4096).items()}
    # Unchecked days have no open-* field. An entirely empty request is not a schedule.
    if not values:
        return respond(start, "400 Bad Request",
                       availability_page(account, error="Не удалось прочитать график.").encode())
    hours = {}
    for day, name in enumerate(WEEKDAYS):
        if values.get(f"open-{day}") == "1":
            opens = booking_slots.parse_minute(values.get(f"from-{day}", ""))
            closes = booking_slots.parse_minute(values.get(f"to-{day}", ""))
            if opens is None or closes is None or opens >= closes:
                return respond(start, "400 Bad Request", availability_page(
                    account, values, f"{name}: укажите время начала и более позднее время окончания."
                ).encode())
            hours[day] = (opens, closes)
    with connect() as db, db:
        booking_slots.save_hours(db, account["id"], hours)
    return redirect(start, f'/{account["role"]}/availability?saved=1')


def booking_list(account):
    role = account["role"]
    content = training_cards(account_bookings(account), account) or card(
        detail("Заявок пока нет", "Здесь появятся занятия, в которых вы участвуете."))
    schedule_link = link("Моё расписание", f"/{role}/schedule") if role in CHAT_ROLES else ""
    availability_link = link("Доступность", f"/{role}/availability") if role in {"coach", "venue"} else ""
    return layout(heading("КАБИНЕТ", "Мои заявки", account["name"]) + content,
                  availability_link + schedule_link,
                  back="/search" if role == "athlete" else "", account=account, active_tab=f"/{role}/bookings")


def schedule(account):
    athlete = account["role"] == "athlete"
    confirmed = [b for b in account_bookings(account) if b["stage"] == "confirmed"]
    content = training_cards(confirmed, account) or card(
        detail("Подтверждённых тренировок пока нет", "Занятия появятся здесь после согласования."))
    footer = link("Календарь тренировок", "/athlete/calendar") if athlete else link("Доступность", "/coach/availability")
    return layout(heading("КАБИНЕТ СПОРТСМЕНА" if athlete else "КАБИНЕТ ТРЕНЕРА", "Моё расписание")
                  + content, footer, back=f'/{account["role"]}/bookings', account=account,
                  active_tab=f'/{account["role"]}/schedule', back_below=True)


def athlete_home(account):
    bookings = account_bookings(account)
    current = booking_slots.now().strftime("%Y-%m-%dT%H:%M")
    scheduled = sorted((b for b in bookings if b["stage"] == "confirmed" and b["starts_at"] >= current),
                       key=lambda b: b["starts_at"])
    pending = sum(b["stage"] != "confirmed" for b in bookings)
    upcoming = (training_cards(scheduled, account) if scheduled else
                card(detail("Ближайших тренировок нет", "Выберите тренера и площадку, чтобы запланировать занятие.")))
    intro = heading("ЛИЧНЫЙ КАБИНЕТ", "Привет, " + account["name"], hero=True)
    stats = (f'<div class="home-actions">'
             f'{tile("Мои заявки", f"На согласовании: {pending}", "/athlete/bookings")}'
             f'{tile("Календарь", "Даты тренировок", "/athlete/calendar")}</div>')
    return layout(intro + '<h2 class="section-title">Ближайшее занятие</h2>' + upcoming
                  + link("Найти тренера", "/search", "primary") + stats
                  + tile("Программы тренировок", "Готовые планы для самостоятельных занятий", "/athlete/programs", tone="soft"),
                  account=account, active_tab="/athlete/home")


def programs_page(account):
    tiles = "".join(tile(program.title, program.description, f"/athlete/programs/{slug}",
                         f"{program.focus} · {program.minutes} мин")
                    for slug, program in training.PROGRAMS.items())
    return layout(heading("САМОСТОЯТЕЛЬНЫЕ ЗАНЯТИЯ", "Программы") + tiles,
                  back="/athlete/home", account=account)


def program_page(account, slug, program):
    blocks = "".join(card(detail(title, description)) for title, description in program.blocks)
    return layout(heading(program.focus.upper(), program.title, f"{program.minutes} мин · {program.description}", hero=True)
                  + blocks, link("Записать в дневник", f"/athlete/journal?program={slug}", "primary"),
                  back="/athlete/programs", account=account)


def journal(account, values=None, error=""):
    values = values or {}
    current = training.today()
    title = escape(values.get("title", ""))
    minutes = escape(values.get("minutes", ""))
    day = escape(values.get("day", current.isoformat()))
    message = escape(values.get("note", ""))
    feedback = f'<p class="chat-error" role="alert">{escape(error)}</p>' if error else ""
    form = f"""<form method="post" action="/athlete/journal" class="auth-form">
{feedback}<label for="training-name">Название</label>
<input id="training-name" name="title" value="{title}" maxlength="80" required>
<div class="journal-fields"><div><label for="training-day">Дата</label>
<input id="training-day" name="day" type="date" value="{day}" min="1900-01-01" max="{current}" required></div>
<div><label for="training-minutes">Минуты</label>
<input id="training-minutes" name="minutes" type="number" inputmode="numeric" min="1" max="600" value="{minutes}" required></div></div>
<label for="training-note">Заметка</label>
<textarea id="training-note" name="note" rows="2" maxlength="500">{message}</textarea>
<button class="button primary">Сохранить занятие</button></form>"""
    with connect() as db:
        entries = training.entries(db, account["id"])
    history = "".join(
        card(detail(entry["title"], f'{date.fromisoformat(entry["day"]):%d.%m.%Y} · {entry["minutes"]} мин')
             + (f'<p class="journal-note">{escape(entry["note"])}</p>' if entry["note"] else ""))
        for entry in entries
    )
    return layout(heading("ЛИЧНЫЕ ЗАПИСИ", "Дневник тренировок") + card(form)
                  + '<h2 class="section-title">История</h2>' + (history or card(note("Записей пока нет."))),
                  account=account, active_tab="/athlete/journal")


def journal_submit(account, env, start):
    values = {key: items[0] for key, items in read_form(env, 8192).items()}
    title = values.get("title", "").strip()
    message = values.get("note", "").strip()
    minutes = positive_id(values.get("minutes", ""))
    try:
        day = date.fromisoformat(values.get("day", ""))
    except ValueError:
        day = None
    if not (1 <= len(title) <= 80 and len(message) <= 500 and 1 <= minutes <= 600
            and day and date(1900, 1, 1) <= day <= training.today()):
        return respond(start, "400 Bad Request",
                       journal(account, values, "Проверьте название, дату и длительность от 1 до 600 минут.").encode())
    with connect() as db, db:
        training.add_entry(db, account["id"], day, title, minutes, message)
    return redirect(start, "/athlete/journal")


def calendar_url(day):
    return f"/athlete/calendar?day={day.isoformat()}"


def month_controls(day):
    previous = date(day.year - (day.month == 1), 12 if day.month == 1 else day.month - 1, 1)
    following = date(day.year + (day.month == 12), 1 if day.month == 12 else day.month + 1, 1)
    return (f'<nav class="month-nav" aria-label="Выбор месяца">'
            f'<a href="{calendar_url(previous)}" aria-label="Предыдущий месяц">‹</a>'
            f'<h2>{MONTHS[day.month - 1]} {day.year}</h2>'
            f'<a href="{calendar_url(following)}" aria-label="Следующий месяц">›</a></nav>')


def calendar_grid(selected, training_days):
    weekdays = "".join(f"<span>{label}</span>" for label in ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"))
    cells = []
    for week in calendar.Calendar().monthdayscalendar(selected.year, selected.month):
        for number in week:
            if not number:
                cells.append('<span aria-hidden="true"></span>')
                continue
            day = selected.replace(day=number)
            marked = day.isoformat() in training_days
            current = ' aria-current="date"' if day == selected else ""
            classes = "training-day" if marked else ""
            label = f"{number:02d}.{day.month:02d}.{day.year}" + (" · есть тренировки" if marked else "")
            cells.append(f'<a class="{classes}" href="{calendar_url(day)}" aria-label="{label}"{current}>{number}</a>')
    return f'<div class="calendar-grid">{weekdays}{"".join(cells)}</div>'


def training_calendar(account, query):
    raw = parse_qs(query).get("day", [""])[0]
    try:
        selected = date.fromisoformat(raw)
        if not 2 <= selected.year <= 9998:
            selected = training.today()
    except ValueError:
        selected = training.today()
    venues = [b for b in account_bookings(account) if b['stage'] == 'confirmed']
    controls = month_controls(selected) + calendar_grid(selected, {b["starts_at"][:10] for b in venues})
    selected_cards = training_cards([b for b in venues if b["starts_at"][:10] == selected.isoformat()], account)
    day_title = f'<h2 class="day-title">{selected:%d.%m.%Y}</h2>'
    return layout(heading("КАБИНЕТ СПОРТСМЕНА", "Календарь тренировок")
                  + card(controls) + day_title
                  + (selected_cards or card(detail("Тренировок нет", "На эту дату нет подтверждённых занятий."))),
                  back="/athlete/schedule", account=account, active_tab="/athlete/schedule")


def booking_page(account, booking):
    role = account["role"]
    venue = VENUES[booking["venue_key"]]
    stage = booking["stage"]
    url = booking_url(booking)
    if stage == "confirmed":
        title = "До встречи\nна тренировке" if venue.rental else "Встречаемся\nв Лужниках"
        intro = heading("ЗАНЯТИЕ ПОДТВЕРЖДЕНО", title, hero=True)
    elif role == stage:
        title = "Новая заявка" if role == "coach" else "Запрос на зал"
        intro = heading("КАБИНЕТ ТРЕНЕРА" if role == "coach" else "КАБИНЕТ ПЛОЩАДКИ",
                        title, f'Заявка от {booking["athlete"]}')
    else:
        intro = heading("ЗАЯВКА ОТПРАВЛЕНА", STAGE_LABELS[stage], venue.name)
    content = (intro + lesson(venue, booking["coach"], booking["venue_account"], booking["coach_rate"], booking["starts_at"]) + agreements(venue, stage))
    footer = ""
    if role == stage and role in {"coach", "venue"}:
        label = "Подтвердить время и цену" if role == "coach" else f"Подтвердить аренду · {coach_catalog.rubles(venue.rental)}"
        footer += submit_button(url, label)
    if role in CHAT_ROLES:
        footer += link("Открыть переписку", url + "/chat")
    return layout(content, footer, back=f"/{role}/bookings", account=account)


def chat_messages(account, booking_id):
    with connect() as db, db:
        rows = records.read_chat(db, booking_id, account["id"])
    if not rows:
        return card(detail("Сообщений пока нет", "Напишите первое сообщение."))
    messages = []
    for row in rows:
        author = row["author_id"]
        style = "system" if author is None else "own" if author == account["id"] else "incoming"
        label = "Уведомление" if author is None else "Вы" if style == "own" else row["name"]
        messages.append(f'<article class="chat-message {style}"><small>{escape(label)}</small>'
                        f'<p>{escape(row["body"])}</p></article>')
    return "".join(messages)


def chat_list(account):
    with connect() as db:
        counts = {row["booking_id"]: row["count"] for row in records.unread(db, account["id"])}
    items = "".join(tile(b["coach"] if account["role"] == "athlete" else b["athlete"],
                         VENUES[b["venue_key"]].name + " · " + booking_slots.display_time(b["starts_at"]), booking_url(b) + "/chat",
                         f'Непрочитанных: {counts[b["id"]]}' if b["id"] in counts else "")
                    for b in account_bookings(account))
    return layout(heading("ПЕРЕПИСКА", "Чаты") + (items or card(
        detail("Переписок пока нет", "Чат открывается после отправки заявки."))),
        back=f'/{account["role"]}/bookings', account=account, chat_active=True)


def chat_page(account, booking, error=""):
    chat_path = booking_url(booking) + "/chat"
    peer = booking["coach"] if account["role"] == "athlete" else booking["athlete"]
    feedback = f'<p class="chat-error" role="alert">{escape(error)}</p>' if error else ""
    form = f"""<form class="chat-form" method="post" action="{chat_path}">
<label for="message">Сообщение</label>{feedback}
<textarea id="message" name="message" rows="2" maxlength="{CHAT_LIMIT}" required placeholder="Написать сообщение…"></textarea>
<button class="button primary">Отправить</button></form>"""
    history = chat_messages(account, booking["id"])
    return layout(heading("ПЕРЕПИСКА", peer, booking_slots.display_time(booking["starts_at"]))
                  + f'<section class="chat-history" data-history-url="{chat_path}/history" aria-live="polite">{history}</section>',
                  form, back=f'/{account["role"]}/chat', account=account, chat_active=True)


def is_admin(account):
    with connect() as db:
        return bool(db.execute("SELECT 1 FROM administrators WHERE account_id=?", (account["id"],)).fetchone())


def admin_page(account):
    with connect() as db:
        users = db.execute("""SELECT a.id, a.name, a.email, a.role, a.blocked, r.account_id AS admin FROM accounts a
            LEFT JOIN administrators r ON r.account_id=a.id ORDER BY a.id DESC""").fetchall()
        bookings = db.execute(records.DETAILS + " ORDER BY b.id DESC").fetchall()
    people = []
    for user in users:
        status = "Заблокирован" if user["blocked"] else "Активен"
        description = " · ".join((user["email"], accounts.ROLES[user["role"]], status))
        if user["admin"]:
            description += " · Администратор"
        controls = ""
        if user["id"] != account["id"]:
            action = "unblock" if user["blocked"] else "block"
            label = "Разблокировать" if user["blocked"] else "Заблокировать"
            controls = (f'<form method="post" action="/admin/users/{user["id"]}/{action}">'
                        f'<button class="button {"secondary" if user["blocked"] else "danger"}"'
                        f' aria-label="{label} {escape(user["name"])}">{label}</button></form>')
        people.append(card(detail(user["name"], description) + controls))
    people = "".join(people)
    requests = "".join(card(detail(
        f'№{b["id"]} · {VENUES[b["venue_key"]].name} · {STAGE_LABELS[b["stage"]]}',
        " · ".join(filter(None, (b["athlete"], b["coach"], b["venue_account"]))))) for b in bookings)
    return layout(heading("АДМИНИСТРИРОВАНИЕ", "Панель администратора")
                  + f'<h2>Пользователи · {len(users)}</h2>' + people
                  + f'<h2>Заявки · {len(bookings)}</h2>' + (requests or card(note("Заявок пока нет."))),
                  back="/account", account=account)


def positive_id(raw):
    return int(raw) if raw.isascii() and raw.isdigit() and 0 < len(raw) <= 18 else 0


def read_form(env, limit):
    try:
        length = int(env.get("CONTENT_LENGTH") or "0")
    except ValueError:
        length = 0
    if not 0 < length <= limit:
        return {}
    return parse_qs(env["wsgi.input"].read(length).decode("utf-8", errors="replace"))


def redirect(start, url, cookies=()):
    headers = [("Location", url), ("Cache-Control", "no-store")]
    headers.extend(("Set-Cookie", cookie) for cookie in cookies)
    start("303 See Other", headers)
    return [b""]


def application(env, start):
    path = env["PATH_INFO"]
    method = env["REQUEST_METHOD"]
    assets = {"/style.css": ("дизайн.css", "text/css"), "/chat.js": ("чат.js", "text/javascript")}
    if method == "GET" and path in assets:
        filename, mime = assets[path]
        return respond(start, "200 OK", (HERE / filename).read_bytes(), f"{mime}; charset=utf-8")

    if method == "GET" and path == "/welcome.jpg":
        image = HERE / "welcome.jpg"
        return respond(start, "200 OK", image.read_bytes(), "image/jpeg")

    if method == "GET" and path.startswith("/portraits/"):
        slug = path.removeprefix("/portraits/").removesuffix(".jpg")
        image = HERE / "portraits" / f"{slug}.jpg"
        if path.endswith(".jpg") and slug in coach_catalog.BY_SLUG and image.is_file():
            return respond(start, "200 OK", image.read_bytes(), "image/jpeg")
        return respond(start, "404 Not Found", b"Photo not found", "text/plain")

    origin = env.get("HTTP_ORIGIN")
    expected = f'{env["wsgi.url_scheme"]}://{env.get("HTTP_HOST", env["SERVER_NAME"])}'
    if method == "POST" and ((origin and origin != expected) or env.get("HTTP_SEC_FETCH_SITE") == "cross-site"):
        return respond(start, "403 Forbidden", b"Cross-site request")

    token = accounts.session_token(env)
    account = accounts.current_account(DATABASE, token)
    if method == "GET" and path == "/":
        if account:
            return redirect(start, role_home(account["role"]))
        return respond(start, "200 OK", welcome().encode())
    if path in {"/login", "/register"}:
        if account:
            return redirect(start, role_home(account["role"]))
        if method == "GET":
            return respond(start, "200 OK", auth_form(path).encode())
        if method == "POST":
            return auth_submit(env, start, path, token)
    if path == "/logout" and method == "POST":
        accounts.end_session(DATABASE, token)
        return redirect(start, "/", accounts.session_cookies("", env))
    if not account:
        return redirect(start, "/login")
    if path == "/account":
        if method == "POST":
            return profile_submit(env, start, account)
        if method == "GET":
            saved = parse_qs(env.get("QUERY_STRING", "")).get("saved") == ["1"]
            return respond(start, "200 OK", account_page(account, saved=saved).encode())
    if path == "/account/photo" and method == "GET":
        with connect() as db:
            photo = accounts.profile_photo(db, account["id"])
        if photo:
            return respond(start, "200 OK", photo["image"], photo["mime"])
        return respond(start, "404 Not Found", b"Photo not found", "text/plain")

    role = account["role"]
    parts = path.strip("/").split("/")
    if path == "/admin" and method == "GET":
        if not is_admin(account):
            return respond(start, "403 Forbidden", b"Forbidden")
        return respond(start, "200 OK", admin_page(account).encode())

    if method == "POST" and len(parts) == 4 and parts[:2] == ["admin", "users"] and parts[3] in {"block", "unblock"}:
        target_id = positive_id(parts[2])
        if not accounts.set_blocked(DATABASE, account["id"], target_id, parts[3] == "block"):
            return respond(start, "403 Forbidden", b"Forbidden")
        return redirect(start, "/admin")

    if role in {"coach", "venue"} and path == f"/{role}/availability":
        if method == "POST":
            return availability_submit(account, env, start)
        if method == "GET":
            saved = parse_qs(env.get("QUERY_STRING", "")).get("saved") == ["1"]
            return respond(start, "200 OK", availability_page(account, saved=saved).encode())

    if len(parts) >= 2 and parts[0] == "bookings":
        booking_id = positive_id(parts[1])
        with connect() as db:
            booking = records.booking_for(db, booking_id, account["id"])
        if booking:
            tail = parts[2:]
            url = booking_url(booking)
            if not tail and method == "GET":
                return respond(start, "200 OK", booking_page(account, booking).encode())
            if not tail and method == "POST" and role in {"coach", "venue"}:
                with connect() as db, db:
                    records.approve(db, booking, account["id"], role)
                return redirect(start, url)
            if role in CHAT_ROLES and tail == ["chat"]:
                if method == "GET":
                    return respond(start, "200 OK", chat_page(account, booking).encode())
                if method == "POST":
                    message = read_form(env, CHAT_LIMIT * 12 + 80).get("message", [""])[0].strip()
                    if not 0 < len(message) <= CHAT_LIMIT:
                        return respond(start, "400 Bad Request",
                                       chat_page(account, booking, "Введите сообщение до 1000 символов.").encode())
                    with connect() as db, db:
                        db.execute("INSERT INTO booking_messages (booking_id,author_id,body) VALUES (?,?,?)",
                                   (booking_id, account["id"], message))
                    return redirect(start, url + "/chat")
            if role in CHAT_ROLES and tail == ["chat", "history"] and method == "GET":
                return respond(start, "200 OK", chat_messages(account, booking_id).encode())

    if method == "GET" and len(parts) == 2 and parts[0] == "coaches":
        profile = coach_catalog.BY_SLUG.get(parts[1])
        if profile:
            with connect() as db:
                visible = db.execute("SELECT 1 FROM accounts WHERE email=? AND blocked=0", (profile.email,)).fetchone()
            if visible:
                return respond(start, "200 OK", coach_profile(account, profile).encode())

    if role == "athlete" and len(parts) == 2 and parts[0] in VENUES and parts[1] == "terms":
        venue = VENUES[parts[0]]
        if method == "GET":
            query = parse_qs(env.get("QUERY_STRING", ""))
            coach_id = positive_id(query.get("coach", [""])[0])
            day = query.get("day", [""])[0]
            venue_id = positive_id(query.get("venue", [""])[0]) if venue.rental else None
            return respond(start, "200 OK", terms(
                account, venue, selected_coach=coach_id, selected_day=day, selected_venue=venue_id
            ).encode())
        if method == "POST":
            form = read_form(env, 256)
            coach_id = positive_id(form.get("coach", [""])[0])
            venue_id = positive_id(form.get("venue", [""])[0]) if venue.rental else None
            start_at = form.get("start", [""])[0]
            try:
                label = booking_slots.display_time(start_at)
            except ValueError:
                return respond(start, "400 Bad Request",
                               terms(account, venue, "Выберите дату и свободное время.", coach_id, selected_venue=venue_id).encode())
            with connect() as db, db:
                booking_id = records.create(db, account["id"], coach_id, venue.key, venue_id, start_at,
                                            f"Новая заявка · {venue.name} · {label}.")
            if booking_id:
                return redirect(start, f"/bookings/{booking_id}")
            return respond(start, "409 Conflict", terms(
                account, venue, "Слот или один из участников уже недоступен. Выберите другое время.",
                coach_id, start_at[:10], venue_id).encode())

    if role == "athlete":
        if path == "/athlete/journal":
            if method == "POST":
                return journal_submit(account, env, start)
            if method == "GET":
                selection = parse_qs(env.get("QUERY_STRING", "")).get("program", [""])[0]
                program = training.PROGRAMS.get(selection)
                values = {"title": program.title, "minutes": program.minutes} if program else None
                return respond(start, "200 OK", journal(account, values).encode())
        if method == "GET" and len(parts) == 3 and parts[:2] == ["athlete", "programs"]:
            program = training.PROGRAMS.get(parts[2])
            if program:
                return respond(start, "200 OK", program_page(account, parts[2], program).encode())

    if method == "GET":
        routes = {f"/{role}/bookings": lambda: booking_list(account)}
        if role in CHAT_ROLES:
            routes[f"/{role}/chat"] = lambda: chat_list(account)
            routes[f"/{role}/schedule"] = lambda: schedule(account)
            if path == f"/{role}/chat-count":
                with connect() as db:
                    count = sum(row["count"] for row in records.unread(db, account["id"]))
                return respond(start, "200 OK", json.dumps({"count": count}).encode(), "application/json")
        if role == "athlete":
            routes["/athlete/home"] = lambda: athlete_home(account)
            routes["/athlete/programs"] = lambda: programs_page(account)
            routes["/search"] = lambda: search(account, env.get("QUERY_STRING", ""))
            routes["/athlete/calendar"] = lambda: training_calendar(account, env.get("QUERY_STRING", ""))
        if path in routes:
            return respond(start, "200 OK", routes[path]().encode("utf-8"))
    return respond(start, "404 Not Found", layout(heading("АСПАРТ / ХАУС", "Страница не найдена"),
                                                  link("На главную", "/")).encode("utf-8"))


def respond(start, status, body, content_type="text/html; charset=utf-8"):
    start(status, [("Content-Type", content_type), ("Content-Length", str(len(body))),
                   ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")])
    return [body]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--grant-admin", metavar="EMAIL", help="Разрешить доступ к админ-панели существующему аккаунту")
    args = parser.parse_args()
    initialize()
    if args.grant_admin:
        with connect() as db, db:
            user = db.execute("SELECT id FROM accounts WHERE email=?", (args.grant_admin.strip().casefold(),)).fetchone()
            if not user:
                parser.error("Сначала зарегистрируйте аккаунт с этой почтой")
            db.execute("INSERT OR IGNORE INTO administrators VALUES (?)", (user["id"],))
        print("Админ-панель доступна в меню «Аккаунт».")
        raise SystemExit(0)
    with make_server(args.host, args.port, application) as server:
        print(f"Аспарт Хаус → http://{args.host}:{args.port}", flush=True)
        server.serve_forever()
