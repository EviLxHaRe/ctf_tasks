import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from html import escape
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIServer, make_server

ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("DATA_DIR", ROOT / "data")) / "doors_md5.sqlite3"
PROJECT_NAME = "Project_IDOR"
SPECIAL_DOOR = "door"
FLAG = os.environ.get("FLAG", "")
if not FLAG.strip():
    raise RuntimeError("Set the FLAG environment variable before starting the application.")


def door_handle(name):
    return hashlib.md5(name.strip().lower().encode()).hexdigest()[:16]

CLUE = "Чтобы выбрать нужную дверь, надо быть дверью"
ROOMS = {
    "cacao": ("chocolate", "От стен тянет горьким какао. С ручки медленно срывается тёмная капля."),
    "mycelium": ("rot", "Под половицами шевелится грибница. У порога остался влажный отпечаток босой ступни."),
    "caldera": ("lava", "В чёрной корке проступают алые трещины. За каждой слышно ровное дыхание."),
    "widow": ("web", "Паутина дрожит, хотя в комнате нет сквозняка. Что-то тяжёлое спускается по нити."),
    "ossuary": ("bone", "В стену вделана кость с зарубками. Последняя ещё белая."),
    "latch": ("plank", "На столе лежит защёлка, снятая с этой двери."),
    "brass": ("copper", "В латунной ручке отражается пустой коридор."),
    "attic": ("web", "Лестница под потолком сложена изнутри."),
    "frame": ("confessional", "На косяке карандашом отмечали чей-то рост."),
    "hinge": ("iron", "На подоконнике стоит маслёнка для петель."),
    "oak": ("plank", "От двери пахнет свежей дубовой стружкой."),
    "glass": ("mirror", "В цветном стекле застряло утреннее солнце."),
    "cellar": ("rot", "Ступени уходят в прохладный погреб."),
    "bolt": ("iron", "Засов отполирован множеством рук."),
    "amber": ("wax", "В янтарной вставке застыл крошечный мотылёк."),
    "archive": ("bone", "На полках лежат планы предыдущих этажей."),
    "birch": ("thorn", "Под ковриком белеет полоска бересты."),
    "bell": ("copper", "Колокольчик звенит уже после того, как дверь закрылась."),
    "linen": ("teeth", "На спинке стула сохнет льняное полотенце."),
    "rust": ("lava", "На полу остался рыжий след от старого ключа."),
    "clock": ("wax", "Часы над входом отстают на один удар."),
    "copper": ("copper", "К медной пластинке приколота квитанция слесаря."),
    "porch": ("web", "За порогом стоит пара мокрых сапог."),
    "cedar": ("root", "В шкафу хранятся кедровые шишки."),
    "ivory": ("bone", "Белую краску обновляли столько раз, что замочная скважина исчезла."),
    "loft": ("chocolate", "Под балкой на верёвке качается фонарь."),
    "slate": ("mirror", "На грифельной доске мелом нарисована ручка двери."),
    "forge": ("lava", "На верстаке остыла недокованная петля."),
    "velvet": ("velvet", "Бархатная штора глушит звуки коридора."),
}

COOKIE_NAME = "door_session"
COOKIE_ATTRS = "Path=/; HttpOnly; SameSite=Lax"
if os.environ.get("HTTPS_COOKIES") == "1":
    COOKIE_ATTRS += "; Secure"
SESSION_TTL = 7 * 24 * 3600
NOTE_LIMIT = 1000
NAME = re.compile(r"[A-Za-z0-9_-]{2,32}")
STATIC = ROOT / "static"
ASSETS = {
    "/static/doors.css": (STATIC / "doors.css", "text/css; charset=utf-8"),
    "/static/type/cormorant.ttf": (STATIC / "type" / "cormorant.ttf", "font/ttf"),
}
for image in (STATIC / "doors").glob("*.webp"):
    ASSETS[f"/static/doors/{image.name}"] = (image, "image/webp")


def initialize():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE)) as db, db:
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS players (
                name TEXT PRIMARY KEY COLLATE NOCASE,
                salt BLOB NOT NULL,
                digest BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS doors (
                uid TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                owner TEXT REFERENCES players(name) ON DELETE CASCADE,
                material TEXT NOT NULL DEFAULT 'plank',
                body TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                name TEXT NOT NULL REFERENCES players(name) ON DELETE CASCADE,
                expires INTEGER NOT NULL
            );
        """)
        db.execute(
            """INSERT OR IGNORE INTO doors (uid, name, owner, material, body, note)
               VALUES (?, ?, NULL, 'gold', ?, ?)""",
            (door_handle(SPECIAL_DOOR), SPECIAL_DOOR, "Служебная дверь архива.", FLAG),
        )
        db.execute("UPDATE doors SET note=? WHERE name=?", (FLAG, SPECIAL_DOOR))
        for room, (material, text) in ROOMS.items():
            db.execute(
                """INSERT OR IGNORE INTO doors (uid, name, owner, material, body, note)
                   VALUES (?, ?, NULL, ?, ?, '')""",
                (door_handle(room), room, material, text),
            )


def art(material, *, lazy=False):
    plate = '<span class="plate" lang="en">DOOR</span>' if material == "gold" else ""
    loading = ' loading="lazy"' if lazy else ""
    return (
        f'<span class="door-art"><img src="/static/doors/{material}.webp" alt=""'
        f' width="384" height="512"{loading}>{plate}</span>'
    )


def page(title, content, player=None, *, show_edition=True):
    nav = '<span class="edition">WEB / CTF</span>' if show_edition else ""
    if player:
        nav = (
            f'<div class="account"><span>{escape(player)}</span>'
            '<form action="/logout" method="post"><button class="link">Выйти</button></form></div>'
        )
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)} · {PROJECT_NAME}</title>
      <link rel="stylesheet" href="/static/doors.css"></head><body>
      <header><a class="brand" href="/hall" aria-label="{PROJECT_NAME}, в коридор"><i aria-hidden="true"></i>{PROJECT_NAME}</a>{nav}</header>
      <main>{content}</main></body></html>"""


def reception(login=False, error="", name="", note=""):
    action = "login" if login else "register"
    title = "С возвращением" if login else "Создайте дверь"
    submit = "Войти в коридор" if login else "Создать дверь"
    aside = ("Впервые здесь?", "/register", "Создать дверь") if login else ("Уже есть дверь?", "/login", "Войти")
    hint = "" if login else '<small id="rules">2–32 символа. Латиница, цифры, дефис и подчёркивание.</small>'
    note_field = "" if login else f"""<label for="note">Личная заметка <span>необязательно</span></label>
      <textarea name="note" id="note" maxlength="{NOTE_LIMIT}" rows="3" aria-describedby="note-help">{escape(note)}</textarea>
      <small id="note-help">Видна только вам в вашей комнате. До {NOTE_LIMIT} символов.</small>"""
    described = "" if login else 'aria-describedby="rules"'
    error = f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    return page(
        title,
        f"""<section class="reception">
      <div class="exhibit vestibule">{art("velvet")}</div>
      <div class="desk"><h1>{title}</h1>
      <p class="intro">{"Введите имя и пароль своей двери." if login else "Дайте своей двери имя, чтобы войти в общий коридор."}</p>
      <form method="post" action="/{action}" class="fields">
      <label for="name">Имя двери</label><input id="name" name="name" required maxlength="32" autocomplete="username"
      value="{escape(name, quote=True)}" {described}>{hint}
      <label for="password">Пароль</label><input id="password" name="password" type="password"
      required maxlength="128" {"minlength=8" if not login else ""} autocomplete="{'current-password' if login else 'new-password'}">
      {'' if login else '<small>От 8 символов.</small>'}{note_field}{error}<button class="primary">{submit}</button></form>
      <p class="switch">{aside[0]} <a href="{aside[1]}">{aside[2]}</a></p></div></section>""",
        show_edition=login,
    )


def door_url(uid):
    return f"/door/{uid}/"


def corridor(player, own_uid, room_uids):
    cards = [
        f'<a class="card personal" href="{door_url(own_uid)}">' + art("plank")
        + f'<span class="caption">Моя дверь <small>#{own_uid}</small></span></a>'
    ]
    for nick, (material, _) in ROOMS.items():
        uid = room_uids.get(nick)
        if uid is None:
            continue
        cards.append(
            f'<a class="card" href="{door_url(uid)}" aria-label="Подойти к двери {nick}">'
            + art(material, lazy=True)
            + f'<span class="caption">{nick} <small>#{uid}</small></span></a>'
        )
    return page(
        "Коридор",
        f"""<section class="hall"><div class="hall-stage">
      <div class="hall-copy"><h1>Коридор</h1><blockquote class="clue">«{CLUE}»</blockquote>
      <p class="intro">Ручка каждой двери — отпечаток её имени.</p></div>
      <div class="hall-art" role="img" aria-label="В глубине коридора стоит золотая дверь с табличкой DOOR">
        <picture><source media="(max-width: 700px)" srcset="/static/doors/gold.webp">
        <img src="/static/doors/golden-hall.webp" alt="" fetchpriority="high"></picture>
        <span class="plate" aria-hidden="true">DOOR</span>
      </div></div>
      <h2 class="row-heading">Двери коридора</h2><div class="gallery">{''.join(cards)}</div></section>""",
        player,
    )


def landing(player, title, content, material="plank"):
    special = material == "gold"
    return page(
        title,
        f"""<section class="reception"><div class="exhibit {'beacon' if special else 'vestibule'}">
      {art(material)}</div>
      <div class="desk"><a class="back" href="/hall">В коридор</a>
      <h1 class="nameplate">{escape(title)}</h1>{content}</div></section>""",
        player,
    )


def visit_door(db, send, uid, player):
    row = db.execute(
        "SELECT uid, name, owner, material, body, note FROM doors WHERE uid=?", (uid,)
    ).fetchone()
    if row is None:
        return response(
            send,
            "404 Not Found",
            page("Нет такой двери", '<section class="hall"><h1>Нет такой двери</h1><a href="/hall">В коридор</a></section>', player),
        )
    uid, name, owner, material, body, note = row
    if name.lower() == SPECIAL_DOOR:
        content = (
            '<p class="intro">Коридор признал в вас дверь. Теперь вам открыты другие комнаты.</p>'
            f'<code class="flag">{escape(note)}</code>'
        )
        return response(send, "200 OK", landing(player, "DOOR", content, "gold"))
    own = bool(owner and owner.lower() == player.lower())
    content = '<p class="intro">Это ваша комната.</p>' if own else '<p class="intro">В комнате висит именная табличка.</p>'
    if note:
        content += (
            '<section class="paper"><h2>Личная заметка</h2>'
            f'<p>{escape(note)}</p></section>'
        )
    elif body:
        content += f'<p class="intro">{escape(body)}</p>'
    return response(send, "200 OK", landing(player, name, content, material))


def response(send, status, body=b"", headers=()):
    if isinstance(body, str):
        body = body.encode()
    send(
        status,
        [
            ("Content-Type", "text/html; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
            ("Content-Security-Policy",
             "default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; "
             "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"),
            *headers,
        ],
    )
    return [body]


def redirect(send, path, cookie=None):
    headers = [("Location", path), ("Referrer-Policy", "no-referrer")]
    if cookie:
        headers.append(("Set-Cookie", cookie))
    return response(send, "303 See Other", headers=headers)


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def read_form(env):
    length = int(env.get("CONTENT_LENGTH") or "0")
    if not 0 <= length <= 16384 or env.get("CONTENT_TYPE", "").split(";")[0] != "application/x-www-form-urlencoded":
        raise ValueError
    raw = env["wsgi.input"].read(length)
    pairs = parse_qs(raw.decode(), max_num_fields=8)
    return {key: values[0] for key, values in pairs.items()}


def app(env, send):
    path, method = env["PATH_INFO"], env["REQUEST_METHOD"]
    if method not in ("GET", "POST"):
        return response(send, "405 Method Not Allowed", headers=[("Allow", "GET, POST")])
    if path.startswith("/static/") and method == "GET":
        asset = ASSETS.get(path)
        if asset is None:
            return response(send, "404 Not Found")
        file, mime = asset
        body = file.read_bytes()
        send("200 OK", [("Content-Type", mime), ("Content-Length", str(len(body))), ("Cache-Control", "public, max-age=3600")])
        return [body]
    fields = {}
    if method == "POST":
        try:
            fields = read_form(env)
        except ValueError:
            return response(send, "400 Bad Request")
    cookies = SimpleCookie()
    try:
        cookies.load(env.get("HTTP_COOKIE", ""))
    except CookieError:
        pass
    cookie = cookies.get(COOKIE_NAME)
    token_id = token_digest(cookie.value) if cookie else ""
    now = int(time.time())
    with closing(sqlite3.connect(DATABASE, timeout=10)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        row = db.execute(
            "SELECT name FROM sessions WHERE token=? AND expires>?", (token_id, now)
        ).fetchone()
        player = row[0] if row else None

        if path == "/" and method == "GET":
            return redirect(send, "/hall" if player else "/register")

        if path in ("/register", "/login"):
            if player:
                return redirect(send, "/hall")
            login = path == "/login"
            if method == "GET":
                return response(send, "200 OK", reception(login))
            name = fields.get("name", "").strip()
            password = fields.get("password", "")
            note = "" if login else fields.get("note", "").replace("\r\n", "\n").replace("\r", "\n")
            if len(note) > NOTE_LIMIT:
                return response(send, "400 Bad Request", reception(False, f"Сократите заметку до {NOTE_LIMIT} символов.", name, note))
            if not NAME.fullmatch(name) or not 1 <= len(password) <= 128:
                return response(send, "400 Bad Request", reception(login, "Проверьте имя двери и пароль.", name, note))
            if login:
                saved = db.execute("SELECT name, salt, digest FROM players WHERE name=?", (name,)).fetchone()
                salt = saved[1] if saved else bytes(16)
            else:
                if name.lower() in ROOMS or name.lower() == SPECIAL_DOOR:
                    return response(send, "400 Bad Request", reception(False, "Это имя нельзя использовать для новой двери.", name, note))
                if len(password) < 8:
                    return response(send, "400 Bad Request", reception(False, "Пароль слишком короткий.", name, note))
                salt = secrets.token_bytes(16)
            digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)
            if login:
                if not saved or not hmac.compare_digest(digest, saved[2]):
                    return response(send, "403 Forbidden", reception(True, "Имя или пароль не подошли.", name))
                name = saved[0]
            else:
                try:
                    db.execute("INSERT INTO players VALUES (?,?,?)", (name, salt, digest))
                    db.execute(
                        """INSERT INTO doors (uid, name, owner, material, body, note)
                           VALUES (?,?,?, 'plank', ?, ?)""",
                        (door_handle(name), name, name, "Ваша дверь.", note),
                    )
                except sqlite3.IntegrityError:
                    db.execute("DELETE FROM players WHERE name=?", (name,))
                    return response(send, "409 Conflict", reception(False, "Это имя двери занято.", name, note))
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            db.execute(
                "INSERT INTO sessions VALUES (?,?,?)",
                (token_digest(token), name, now + SESSION_TTL),
            )
            return redirect(send, "/hall", f"{COOKIE_NAME}={token}; {COOKIE_ATTRS}; Max-Age={SESSION_TTL}")

        if path == "/logout" and method == "POST":
            if player:
                db.execute("DELETE FROM sessions WHERE token=?", (token_id,))
            return redirect(send, "/login", f"{COOKIE_NAME}=; {COOKIE_ATTRS}; Max-Age=0")

        if not player:
            return redirect(send, "/login")

        if path == "/hall" and method == "GET":
            own = db.execute("SELECT uid FROM doors WHERE owner=?", (player,)).fetchone()
            if own is None:
                return response(send, "500 Internal Server Error", page("Ошибка", "<h1>Дверь не найдена</h1>", player))
            room_uids = dict(db.execute(
                "SELECT name, uid FROM doors WHERE owner IS NULL AND name != ?", (SPECIAL_DOOR,)
            ).fetchall())
            return response(send, "200 OK", corridor(player, own[0], room_uids))

        if path == "/mine" and method == "GET":
            own = db.execute("SELECT uid FROM doors WHERE owner=?", (player,)).fetchone()
            if own is None:
                return response(send, "404 Not Found")
            return redirect(send, door_url(own[0]))

        match = re.fullmatch(r"/door/([0-9a-f]{16})/?", path)
        if match and method == "GET":
            return visit_door(db, send, match[1], player)

        return response(
            send,
            "404 Not Found",
            page("Нет такой двери", '<section class="hall"><h1>Нет такой двери</h1><a href="/hall">В коридор</a></section>', player),
        )


class Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True


if __name__ == "__main__":
    initialize()
    with make_server(os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", 8080)), app, server_class=Server) as server:
        server.serve_forever()
