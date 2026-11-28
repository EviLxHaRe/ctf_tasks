import base64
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
from urllib.parse import parse_qs, urlsplit
from wsgiref.simple_server import WSGIServer, make_server

ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("DATA_DIR", ROOT / "data")) / "doors.sqlite3"
CHARACTER_NOTES = {"door": os.environ.get("FLAG") or os.environ.get("IMAGE_FLAG", "CTF{the_door_knows_its_name}")}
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
PUBLIC_ORIGIN = os.environ.get("PUBLIC_ORIGIN", "http://doors.localhost:8080").rstrip("/")
SITE = urlsplit(PUBLIC_ORIGIN)
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
if (SITE.scheme not in ("https", "http") or not SITE.hostname or SITE.username is not None
        or SITE.password is not None or SITE.path or SITE.query or SITE.fragment
        or "." not in SITE.hostname or not all(LABEL.fullmatch(part) for part in SITE.hostname.split("."))
        or SITE.hostname.rsplit(".", 1)[1].isdigit()):
    raise ValueError("PUBLIC_ORIGIN должен содержать адрес базового домена, например http://doors.localhost:8080")
BASE = SITE.hostname
ROOM_PORT = f":{SITE.port}" if SITE.port else ""
COOKIE_ATTRS = f"Domain={BASE}; Path=/; HttpOnly; SameSite=Lax" + ("; Secure" if SITE.scheme == "https" else "")
NOTE_LIMIT = 1000
WEEK = 7 * 24 * 3600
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
    with closing(sqlite3.connect(DATABASE)) as db:
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS players (
                name TEXT PRIMARY KEY COLLATE NOCASE, salt BLOB NOT NULL, digest BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS private_notes (
                owner TEXT PRIMARY KEY COLLATE NOCASE REFERENCES players(name) ON DELETE CASCADE,
                body TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY, name TEXT NOT NULL REFERENCES players(name), expires INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS game_passes (
                token TEXT PRIMARY KEY REFERENCES sessions(token) ON DELETE CASCADE
            );
        """)


def art(material, *, lazy=False):
    plate = '<span class="plate" lang="en">DOOR</span>' if material == "gold" else ""
    loading = ' loading="lazy"' if lazy else ""
    return (f'<span class="door-art"><img src="/static/doors/{material}.webp" alt=""'
            f' width="384" height="512"{loading}>{plate}</span>')


def page(title, content, player=None):
    nav = (f'<div class="account"><span>{escape(player)}</span><form action="/logout" method="post">'
           '<button class="link">Выйти</button></form></div>') if player else '<span class="edition">WEB / CTF</span>'
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)} · DOOR</title>
      <link rel="stylesheet" href="/static/doors.css"></head><body>
      <header><a class="brand" href="{PUBLIC_ORIGIN}/" aria-label="DOOR, на главную"><i aria-hidden="true"></i>DOOR</a>{nav}</header>
      <main>{content}</main></body></html>"""


def reception(login=False, error="", name="", note=""):
    action = "login" if login else "register"
    title = "С возвращением" if login else "Создайте дверь"
    submit = "Войти в коридор" if login else "Создать дверь"
    aside = ("Впервые здесь?", "/register", "Создать дверь") if login else ("Уже есть дверь?", "/login", "Войти")
    hint = "" if login else '<small id="rules">2–32 символа. Латиница, цифры и дефис внутри имени.</small>'
    note_field = "" if login else f"""<label for="note">Личная заметка <span>необязательно</span></label>
      <textarea name="note" id="note" maxlength="{NOTE_LIMIT}" rows="3" aria-describedby="note-help">{escape(note)}</textarea>
      <small id="note-help">Видна только вам в вашей комнате. До {NOTE_LIMIT} символов.</small>"""
    described = "" if login else 'aria-describedby="rules"'
    error = f'<p class="error" role="alert">{escape(error)}</p>' if error else ""
    return page(title, f"""<section class="reception">
      <div class="exhibit vestibule">{art("velvet")}</div>
      <div class="desk"><h1>{title}</h1>
      <p class="intro">{"Введите имя и пароль своей двери." if login else "Дайте своей двери имя, чтобы войти в общий коридор."}</p>
      <form method="post" action="/{action}" class="fields">
      <label for="name">Имя двери</label><input id="name" name="name" required maxlength="32" autocomplete="username"
      value="{escape(name, quote=True)}" {described}>{hint}
      <label for="password">Пароль</label><input id="password" name="password" type="password"
      required maxlength="128" {"minlength=8" if not login else ""} autocomplete="{'current-password' if login else 'new-password'}">
      {'' if login else '<small>От 8 символов.</small>'}{note_field}{error}<button class="primary">{submit}</button></form>
      <p class="switch">{aside[0]} <a href="{aside[1]}">{aside[2]}</a></p></div></section>""")


def room_label(name):
    # Preserve links for pre-existing nicknames that cannot be a plain DNS label.
    name = name.lower()
    if LABEL.fullmatch(name) and not name.startswith("x--"):
        return name
    encoded = base64.b32encode(name.encode()).decode().rstrip("=").lower()
    return "x--" + encoded


def room_url(name):
    return f"{SITE.scheme}://{room_label(name)}.{BASE}{ROOM_PORT}/"


def corridor(player, opened):
    cards = [f'<a class="card personal" href="{room_url(player)}">' + art("plank")
             + '<span class="caption">Моя дверь</span></a>']
    for nick, (material, _) in ROOMS.items():
        if player.lower() == nick:
            continue
        cards.append(f'<a class="card" href="{room_url(nick)}" aria-label="Подойти к двери {nick}">'
                     + art(material, lazy=True) + f'<span class="caption">{nick}</span></a>')
    feature = f'<a class="special-link" href="{room_url("door")}">Вернуться в DOOR</a>' if opened else ""
    return page("Коридор", f"""<section class="hall"><div class="hall-stage">
      <div class="hall-copy"><h1>Коридор</h1><blockquote class="clue">«{CLUE}»</blockquote>{feature}</div>
      <div class="hall-art" role="img" aria-label="В глубине коридора стоит золотая дверь с табличкой DOOR">
        <picture><source media="(max-width: 700px)" srcset="/static/doors/gold.webp">
        <img src="/static/doors/golden-hall.webp" alt="" fetchpriority="high"></picture>
        <span class="plate" aria-hidden="true">DOOR</span>
      </div></div>
      <h2 class="row-heading">Двери коридора</h2><div class="gallery">{''.join(cards)}</div></section>""", player)


def landing(player, title, content, material="plank"):
    special = material == "gold"
    return page(title, f"""<section class="reception"><div class="exhibit {'beacon' if special else 'vestibule'}">
      {art(material)}</div>
      <div class="desk"><a class="back" href="{PUBLIC_ORIGIN}/hall">В коридор</a>
      <h1 class="nameplate">{escape(title)}</h1>{content}</div></section>""", player)


def visit_room(db, send, label, player, token_id):
    if not player:
        return redirect(send, PUBLIC_ORIGIN + "/login")
    if label == "door":
        # This pass only unlocks fictional game content in the current session.
        db.execute("INSERT OR IGNORE INTO game_passes VALUES (?)", (token_id,))
        content = ('<p class="intro">Коридор признал в вас дверь. Теперь вам открыты другие комнаты.</p>'
                   + f'<code class="flag">{escape(CHARACTER_NOTES["door"])}</code>')
        return response(send, "200 OK", landing(player, "DOOR", content, "gold"))
    if label == room_label(player):
        row = db.execute("SELECT body FROM private_notes WHERE owner=?", (player,)).fetchone()
        content = '<p class="intro">Это ваша комната.</p>'
        if row:
            content += (f'<section class="paper"><h2>Личная заметка</h2>'
                        f'<p>{escape(row[0])}</p></section>')
        return response(send, "200 OK", landing(player, player, content))
    material, room_text = ROOMS.get(label, ("plank", ""))
    if not db.execute("SELECT 1 FROM game_passes WHERE token=?", (token_id,)).fetchone():
        content = '<p class="intro">Только истинная дверь имеет доступ.</p>'
        return response(send, "403 Forbidden", landing(player, "Заперто", content, material))
    if label in ROOMS:
        return response(send, "200 OK", landing(player, label, f'<p class="intro">{escape(room_text)}</p>', material))
    # Registered doors have a public game interior, independent of the owner's account data.
    nick = label
    if label.startswith("x--"):
        encoded = label[3:].upper()
        try:
            nick = base64.b32decode(encoded + "=" * (-len(encoded) % 8)).decode("ascii")
        except ValueError:
            nick = ""
    if NAME.fullmatch(nick) and room_label(nick) == label:
        if db.execute("SELECT 1 FROM players WHERE name=?", (nick,)).fetchone():
            return response(send, "200 OK", landing(player, nick, '<p class="intro">В комнате висит именная табличка.</p>'))
    return response(send, "404 Not Found", landing(player, "Нет такой двери", ""))


def response(send, status, body=b"", headers=(), mime="text/html; charset=utf-8"):
    if isinstance(body, str):
        body = body.encode()
    send(status, [("Content-Type", mime), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                  ("X-Content-Type-Options", "nosniff"), ("Content-Security-Policy",
                   "default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"),
                  *headers])
    return [body]


def redirect(send, path, cookie=None):
    headers = [("Location", path)]
    if cookie:
        headers.append(("Set-Cookie", cookie))
    return response(send, "303 See Other", headers=headers)


def read_form(env):
    length = int(env.get("CONTENT_LENGTH") or "0")
    if not 0 <= length <= 16384 or env.get("CONTENT_TYPE", "").split(";")[0] != "application/x-www-form-urlencoded":
        raise ValueError
    pairs = parse_qs(env["wsgi.input"].read(length).decode(), max_num_fields=8)
    return {key: values[0] for key, values in pairs.items()}


def app(env, send):
    path, method = env["PATH_INFO"], env["REQUEST_METHOD"]
    host = env.get("HTTP_HOST", "").lower()
    match = re.fullmatch(r"([a-z0-9.-]+)(?::[0-9]{1,5})?", host)
    if not match:
        return response(send, "400 Bad Request")
    hostname = match[1]
    if hostname in ("localhost", "127.0.0.1") and BASE.endswith(".localhost") and method == "GET":
        return redirect(send, PUBLIC_ORIGIN + "/")
    label = hostname.removesuffix("." + BASE) if hostname.endswith("." + BASE) else None
    if hostname != BASE and (not label or not LABEL.fullmatch(label)):
        return response(send, "404 Not Found")
    if method not in ("GET", "POST"):
        return response(send, "405 Method Not Allowed", headers=[("Allow", "GET, POST")])
    if path in ASSETS and method == "GET":
        file, mime = ASSETS[path]
        return response(send, "200 OK", file.read_bytes(), mime=mime)
    fields = {}
    if method == "POST":
        origin = env.get("HTTP_ORIGIN")
        if origin and urlsplit(origin).netloc != env.get("HTTP_HOST"):
            return response(send, "403 Forbidden")
        try:
            fields = read_form(env)
        except ValueError:
            return response(send, "400 Bad Request")
    cookies = SimpleCookie()
    try:
        cookies.load(env.get("HTTP_COOKIE", ""))
    except CookieError:
        pass
    token = cookies["door_session"].value if "door_session" in cookies else ""
    token_id = hashlib.sha256(token.encode()).hexdigest()
    with closing(sqlite3.connect(DATABASE, timeout=10)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        row = db.execute("SELECT name FROM sessions WHERE token=? AND expires>?", (token_id, time.time())).fetchone()
        player = row[0] if row else None
        if label and path == "/" and method == "GET":
            return visit_room(db, send, label, player, token_id)
        if label and path != "/logout":
            if method == "GET" and path in ("/hall", "/register", "/login"):
                return redirect(send, PUBLIC_ORIGIN + path)
            return response(send, "404 Not Found")
        if path == "/" and method == "GET":
            return redirect(send, "/hall" if player else "/register")
        if path in ("/register", "/login"):
            login = path == "/login"
            if player:
                return redirect(send, "/hall")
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
                saved = db.execute("SELECT name,salt,digest FROM players WHERE name=?", (name,)).fetchone()
                salt = saved[1] if saved else bytes(16)
            else:
                if (not LABEL.fullmatch(name.lower()) or name.lower().startswith("x--")
                        or name.lower() in ROOMS):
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
                    if name.casefold() in CHARACTER_NOTES:
                        return response(send, "409 Conflict", reception(False, "Это имя двери занято.", name, note))
                    db.execute("INSERT INTO players VALUES (?,?,?)", (name, salt, digest))
                except sqlite3.IntegrityError:
                    return response(send, "409 Conflict", reception(False, "Это имя двери занято.", name, note))
                if note.strip():
                    db.execute("INSERT INTO private_notes (owner,body) VALUES (?,?)", (name, note))
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
            db.execute("INSERT INTO sessions VALUES (?,?,?)",
                       (hashlib.sha256(token.encode()).hexdigest(), name, int(time.time()) + WEEK))
            return redirect(send, "/hall", f"door_session={token}; {COOKIE_ATTRS}; Max-Age={WEEK}")
        if path == "/logout" and method == "POST":
            db.execute("DELETE FROM sessions WHERE token=?", (token_id,))
            return redirect(send, PUBLIC_ORIGIN + "/login", f"door_session=; {COOKIE_ATTRS}; Max-Age=0")
        if path == "/mine" and method == "GET":
            if not player:
                return redirect(send, "/login")
            return redirect(send, room_url(player))
        if path == "/hall" and method == "GET":
            if not player:
                return redirect(send, "/login")
            opened = db.execute("SELECT 1 FROM game_passes WHERE token=?", (token_id,)).fetchone()
            return response(send, "200 OK", corridor(player, bool(opened)))
        return response(send, "404 Not Found", page("Нет такой двери", '<section class="hall"><h1>Нет такой двери</h1><a href="/">Ко входу</a></section>', player))


class Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True


if __name__ == "__main__":
    initialize()
    with make_server(os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", 8080)), app, server_class=Server) as server:
        server.serve_forever()
