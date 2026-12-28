"""«Научход» — сервер: отдаёт HTML-страницы из папки public и работает с базой через /api/...

Запуск:  python app.py   →   http://127.0.0.1:5000
"""
import csv
import datetime as dt
import hmac
import io
import os
import re
import secrets
import sqlite3
import time
from urllib.parse import urlsplit
from functools import wraps

from flask import Flask, Response, g, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
APP_VERSION = "2026.10.22-research"


def load_env_file():
    """Читает настройки из файла .env рядом с app.py (строки вида КЛЮЧ=значение)."""
    path = os.path.join(BASE, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()
import notify  # noqa: E402  (после загрузки .env)


def load_secret_key():
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = os.path.join(BASE, ".secret_key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "nauchkhod.db"))

app = Flask(__name__, static_folder="public", static_url_path="")
app.config["SECRET_KEY"] = load_secret_key()
app.config["PERMANENT_SESSION_LIFETIME"] = dt.timedelta(days=14)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# ---------------------------------------------------------------- справочники
ROLES = {"school": "Школьник", "student": "Студент", "mentor": "Наставник", "partner": "Партнёр (организация)"}
FREE_ROLES = {"school", "student", "mentor"}          # бронируют по социальной квоте
DIRECTIONS = ["Программирование", "Схемотехника", "3D-моделирование", "Мат. моделирование", "Материаловедение"]
STAGES = ["Идея", "Исследование", "Прототип", "Испытания", "Внедрение"]
TIMES = ["10:00", "12:00", "14:00", "16:00", "18:00"]   # слоты по 2 часа
BOOKING_STATUSES = {"pending": "ждёт решения", "approved": "принята", "rejected": "отклонена", "revoked": "отозвана"}
ACTIVE = "('pending', 'approved')"
OUTCOMES = {"ok": "Всё хорошо", "late": "Опоздал(а)", "no_show": "Не пришёл(ла)", "damaged": "Повредил(а) оборудование"}   # такие заявки занимают слот
RESPONSE_KINDS = {"mentor": "Готов быть наставником", "resource": "Предлагаю ресурсы", "team": "Хочу в команду"}
CREDIT_GOAL = 20            # часов для портфолио
CODE_TTL = 10 * 60          # код действует 10 минут
RESEND_COOLDOWN = 60        # повторная отправка не чаще раза в минуту
MAX_ATTEMPTS = 5            # попыток ввода кода
MAX_EMAILS_PER_HOUR = 10    # писем на один адрес, общий лимит регистрации и восстановления
MONTHS = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------- база данных
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, args=(), one=False):
    rows = get_db().execute(sql, args).fetchall()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid


def migrate(db):
    """Обновляет базу, созданную старой версией сайта (без владельцев и статусов заявок)."""
    lab_cols = [r[1] for r in db.execute("PRAGMA table_info(labs)")]
    if lab_cols and "owner_id" not in lab_cols:
        db.execute("ALTER TABLE labs ADD COLUMN owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL")
    booking_cols = [r[1] for r in db.execute("PRAGMA table_info(bookings)")]
    if booking_cols and "status" not in booking_cols:
        db.executescript("""
            ALTER TABLE bookings RENAME TO bookings_old;
            CREATE TABLE bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lab_id INTEGER NOT NULL REFERENCES labs(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                day TEXT NOT NULL, time TEXT NOT NULL, purpose TEXT,
                price INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'revoked')),
                answer TEXT, decided_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')));
            INSERT INTO bookings(id, lab_id, user_id, day, time, purpose, price, status, created_at)
                SELECT id, lab_id, user_id, day, time, purpose, price, 'approved', created_at FROM bookings_old;
            DROP TABLE bookings_old;
            CREATE INDEX IF NOT EXISTS bookings_slot ON bookings(lab_id, day, time);
        """)


NEW_COLUMNS = {
    "users": [("birth_date", "TEXT"), ("city", "TEXT"), ("place", "TEXT"), ("grade", "TEXT"),
              ("interests", "TEXT"), ("telegram", "TEXT"), ("show_contacts", "INTEGER NOT NULL DEFAULT 0"),
              *[(field, "TEXT") for field in ("achievements", "organization", "github_url", "education",
                  "mentoring_experience", "address", "resources", "contact_person", "website_url")]],
    "verifications": [(field, "TEXT") for field in ("city", "address", "resources", "contact_person")],
    "labs": [("address", "TEXT")],
    "bookings": [("outcome", "TEXT CHECK (outcome IN ('ok', 'late', 'no_show', 'damaged'))"),
                 ("outcome_note", "TEXT"), ("outcome_at", "TEXT"),
                 ("project_id", "INTEGER REFERENCES projects(id) ON DELETE SET NULL")],
}


def add_missing_columns(db):
    """Добавляет новые столбцы в базу от прошлой версии сайта."""
    for table, columns in NEW_COLUMNS.items():
        existing = [r[1] for r in db.execute(f"PRAGMA table_info({table})")]
        for name, decl in columns:
            if name not in existing:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def init_db():
    db = get_db()
    migrate(db)
    with open(os.path.join(BASE, "schema.sql"), encoding="utf-8") as f:
        db.executescript(f.read())
    add_missing_columns(db)
    if os.environ.get("SEED_DEMO_DATA") == "1" and db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        seed_demo_data(db)
    db.commit()


def seed_demo_data(db):
    """Демонстрационные данные, чтобы сайт не был пустым при первом запуске."""
    labs = [
        ("Лаборатория электроники и схемотехники", "Кафедра радиоэлектроники", "Схемотехника", 900,
         "Монтаж и отладка электронных схем, работа с микроконтроллерами.",
         "Работать только в антистатическом браслете\nПаяльник держать на подставке и не оставлять включённым\nПеред подачей питания проверить схему с наставником",
         [("Осциллограф цифровой", "4 канала, 200 МГц"), ("Паяльная станция", "до 480 °C"),
          ("Лабораторный блок питания", "0–30 В, 5 А"), ("Генератор сигналов", "до 25 МГц")]),
        ("Центр аддитивных технологий", "Студенческое конструкторское бюро", "3D-моделирование", 1200,
         "3D-печать, сканирование и подготовка моделей.",
         "Не трогать сопло во время печати\nФотополимер — только в перчатках\nВентиляция включена всё время работы",
         [("3D-принтер FDM", "300×300×400 мм"), ("Фотополимерный принтер", "точность 0,05 мм"),
          ("3D-сканер", "точность 0,1 мм"), ("Рабочая станция CAD", "Компас-3D, Fusion 360")]),
        ("Вычислительный класс", "Кафедра прикладной математики", "Мат. моделирование", 600,
         "Расчёты, моделирование и обработка данных.",
         "Не устанавливать программы без администратора\nСохранять данные в личную папку",
         [("Рабочие места с GPU", "16 шт."), ("Пакеты моделирования", "MATLAB, Python, ANSYS"),
          ("Доступ к вычислительному кластеру", "по заявке")]),
        ("Лаборатория робототехники", "Центр коллективного пользования", "Программирование", 1000,
         "Программирование роботов и встраиваемых систем.",
         "Аккумуляторы заряжать только в огнеупорном пакете\nНе заходить в рабочую зону работающего манипулятора",
         [("Наборы микроконтроллеров", "Arduino, ESP32, STM32"), ("Роботизированные манипуляторы", "6 степеней свободы"),
          ("Полигон для мобильных роботов", "4×4 м")]),
        ("Лаборатория испытания материалов", "Кафедра материаловедения", "Материаловедение", 1500,
         "Механические испытания образцов и микроструктурный анализ.",
         "Работать только в защитных очках\nИспытания проводит сотрудник лаборатории\nВход только в закрытой обуви",
         [("Разрывная машина", "до 50 кН"), ("Металлографический микроскоп", "×50–×1000"), ("Твердомер", "по Роквеллу")]),
    ]
    for name, org, direction, price, desc, safety, equip in labs:
        cur = db.execute("INSERT INTO labs(name, org, direction, price, description, safety) VALUES (?,?,?,?,?,?)",
                         (name, org, direction, price, desc, safety))
        db.executemany("INSERT INTO equipment(lab_id, name, spec) VALUES (?,?,?)",
                       [(cur.lastrowid, n, s) for n, s in equip])

    demo_pw = generate_password_hash("demo1234")
    mentors = [
        ("Алина Соколова", "alina@demo.local", "Программирование", "Python, анализ данных, веб-сервисы", "Магистрант, 1 год"),
        ("Дмитрий Орлов", "dmitry@demo.local", "Схемотехника", "Микроконтроллеры, печатные платы, датчики", "Аспирант"),
        ("Мария Ким", "maria@demo.local", "3D-моделирование", "Компас-3D, Fusion 360, подготовка к печати", "Студентка 4 курса"),
        ("Павел Ермаков", "pavel@demo.local", "Мат. моделирование", "Численные методы, ANSYS, научные статьи", "Молодой учёный, к.т.н."),
        ("Егор Лебедев", "egor@demo.local", "Программирование", "C++, ROS, робототехника", "Магистрант, 2 год"),
        ("Ольга Назарова", "olga@demo.local", "Материаловедение", "Композиты, испытания, оформление результатов исследований", "Аспирантка"),
    ]
    mentor_ids = []
    for name, email, direction, topics, about in mentors:
        cur = db.execute("INSERT INTO users(name, email, password_hash, role, direction, topics, about) VALUES (?,?,?,?,?,?,?)",
                         (name, email, demo_pw, "mentor", direction, topics, about))
        mentor_ids.append(cur.lastrowid)

    def user(name, email, role):
        return db.execute("INSERT INTO users(name, email, password_hash, role) VALUES (?,?,?,?)",
                          (name, email, demo_pw, role)).lastrowid

    anya = user("Аня Смирнова", "anya@demo.local", "school")
    kirill = user("Кирилл Волков", "kirill@demo.local", "student")
    partner = user("ООО «Технопарк-Старт»", "partner@demo.local", "partner")
    lab_admin = user("Центр лабораторий (демо)", "labs@demo.local", "partner")
    db.execute("UPDATE labs SET owner_id = ?", (lab_admin,))
    db.execute("UPDATE users SET birth_date = ?, city = ?, place = ?, grade = ?, interests = ?, telegram = ? WHERE id = ?",
               ("2011-03-14", "Москва", "Школа № 1523", "9 класс", "Электроника, метеорология", "anya_meteo", anya))
    db.execute("UPDATE users SET birth_date = ?, city = ?, place = ?, grade = ?, interests = ?, show_contacts = 1 WHERE id = ?",
               ("2007-08-02", "Химки", "Технический вуз", "2 курс", "Беспилотники, компьютерное зрение", kirill))
    db.execute("UPDATE users SET city = 'Москва', place = 'Центр коллективного пользования', show_contacts = 1 WHERE id = ?", (lab_admin,))
    past = dt.date.today()
    for days_ago, lab_id, who, outcome, note in [
            (30, 2, kirill, "ok", None), (23, 4, kirill, "ok", None), (16, 2, kirill, "late", "Опоздал на 20 минут"),
            (9, 1, kirill, "damaged", "Сломал жало паяльника, заменили за счёт лаборатории"), (5, 4, kirill, "ok", None),
            (20, 1, anya, "ok", None), (12, 3, anya, "no_show", "Не пришла и не предупредила"), (6, 1, anya, "ok", None),
            (2, 2, anya, None, None)]:
        db.execute("""INSERT INTO bookings(lab_id, user_id, day, time, purpose, status, decided_at, outcome, outcome_note, outcome_at)
                      VALUES (?,?,?, '14:00', 'Работа над проектом', 'approved', datetime('now', 'localtime'), ?, ?,
                              CASE WHEN ? IS NULL THEN NULL ELSE datetime('now', 'localtime') END)""",
                   (lab_id, who, (past - dt.timedelta(days=days_ago)).isoformat(), outcome, note, outcome))

    projects = [
        (anya, "Метеостанция для школьного двора", "Измеряем температуру, влажность и качество воздуха, данные выводим на сайт школы.", 2, "паяльная станция, схемотехника, программирование ESP32"),
        (kirill, "Беспилотник для мониторинга полей", "Квадрокоптер с камерой для поиска участков с больными растениями. Нужна помощь с компьютерным зрением.", 1, "компьютерное зрение, 3D-печать рамы"),
        (kirill, "Протез кисти на 3D-принтере", "Недорогой механический протез для детей. Модель готова, нужно напечатать детали и проверить их прочность.", 3, "3D-печать, испытание материалов"),
        (anya, "Модель теплообмена в аккумуляторе", "Хотим рассчитать нагрев батареи электросамоката и предложить систему охлаждения.", 0, "мат. моделирование, ANSYS"),
    ]
    pids = [db.execute("INSERT INTO projects(user_id, title, description, stage, needs) VALUES (?,?,?,?,?)", p).lastrowid
            for p in projects]
    db.execute("INSERT INTO project_responses(project_id, user_id, kind, message) VALUES (?,?,?,?)",
               (pids[1], partner, "resource", "Можем бесплатно напечатать раму на нашем принтере."))

    req = db.execute("INSERT INTO mentor_requests(mentee_id, mentor_id, message, status) VALUES (?,?,?, 'ok')",
                     (anya, mentor_ids[1], "Здравствуйте! Делаю метеостанцию, нужна помощь со схемой.")).lastrowid
    db.executemany("INSERT INTO messages(request_id, sender_id, text) VALUES (?,?,?)", [
        (req, mentor_ids[1], "Привет! Пришли схему, посмотрю до встречи."),
        (req, anya, "Отправила. Можем встретиться в лаборатории в среду?"),
        (req, mentor_ids[1], "Да, давай в 16:00. Запишись на слот в лаборатории электроники."),
    ])
    today = dt.date.today()
    for weeks_ago, fmt, hours, status in [(5, "Очно", 2, "confirmed"), (4, "Онлайн", 1, "confirmed"),
                                          (3, "Онлайн", 1.5, "confirmed"), (2, "Очно", 3, "confirmed"), (1, "Очно", 2, "pending")]:
        db.execute("INSERT INTO credit_entries(mentor_id, mentee_id, day, format, hours, note, status) VALUES (?,?,?,?,?,?,?)",
                   (mentor_ids[1], anya, (today - dt.timedelta(weeks=weeks_ago)).isoformat(), fmt, hours, "Метеостанция", status))

    # несколько принятых заявок, чтобы календарь выглядел живым
    days = booking_days()
    for i, d in enumerate(days):
        for j, t in enumerate(TIMES):
            if (i + j) % 3 == 0:
                lab_id = (i + j) % 5 + 1
                db.execute("INSERT INTO bookings(lab_id, user_id, day, time, purpose, status, decided_at) "
                           "VALUES (?,?,?,?,?, 'approved', datetime('now', 'localtime'))",
                           (lab_id, kirill, d.isoformat(), t, "Работа над проектом"))
    # и две новые заявки, которые ждут решения организации
    db.execute("INSERT INTO bookings(lab_id, user_id, day, time, purpose) VALUES (1, ?, ?, '16:00', ?)",
               (anya, days[2].isoformat(), "Собрать схему метеостанции с наставником"))
    db.execute("INSERT INTO bookings(lab_id, user_id, day, time, purpose) VALUES (2, ?, ?, '12:00', ?)",
               (kirill, days[3].isoformat(), "Напечатать раму беспилотника"))


# ---------------------------------------------------------------- помощники
def parse_contact(raw):
    """Возвращает ('email', адрес) или ('phone', '+7XXXXXXXXXX') или (None, None)."""
    raw = (raw or "").strip()
    if "@" in raw:
        email = raw.lower()
        return ("email", email) if EMAIL_RE.match(email) and len(email) <= 254 else (None, None)
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] in "78":
        digits = "7" + digits[1:]
    elif len(digits) == 10 and digits[0] == "9":
        digits = "7" + digits
    else:
        return None, None
    return "phone", "+" + digits


def mask_contact(ctype, contact):
    if ctype == "email":
        name, domain = contact.split("@", 1)
        return name[:2] + "•" * max(1, len(name) - 2) + "@" + domain
    return f"+7 ••• •••-{contact[-4:-2]}-{contact[-2:]}"


def hash_code(code):
    return hmac.new(app.config["SECRET_KEY"].encode(), code.encode(), "sha256").hexdigest()


def password_problems(p1, p2):
    problems = []
    if len(p1) < 8:
        problems.append("не короче 8 символов")
    if not re.search(r"[A-Za-zА-Яа-яЁё]", p1):
        problems.append("хотя бы одна буква")
    if not re.search(r"\d", p1):
        problems.append("хотя бы одна цифра")
    if p1 != p2:
        problems.append("пароли должны совпадать")
    return problems


def booking_days(count=6):
    """Ближайшие дни для записи, начиная с завтра, без воскресений."""
    days, d = [], dt.date.today()
    while len(days) < count:
        d += dt.timedelta(days=1)
        if d.weekday() != 6:
            days.append(d)
    return days


def user_by_contact(ctype, contact):
    column = "email" if ctype == "email" else "phone"
    return query(f"SELECT * FROM users WHERE {column} = ?", (contact,), one=True)


def mentor_hours(mentor_id):
    row = query("SELECT COALESCE(SUM(hours), 0) AS h FROM credit_entries WHERE mentor_id = ? AND status = 'confirmed'",
                (mentor_id,), one=True)
    return row["h"]


# ---------------------------------------------------------------- API: общее
def ok(**data):
    return jsonify(ok=True, **data)


def err(message, code=400):
    return jsonify(ok=False, error=message), code


def body():
    return request.get_json(silent=True) or {}


PROFILE_FIELDS = ("about", "city", "place", "grade", "interests", "telegram", "organization", "achievements",
                  "github_url", "education", "mentoring_experience", "address", "resources", "contact_person", "website_url")


def clean_url(raw):
    value = str(raw or "").strip()
    if not value:
        return None
    if len(value) > 500 or any(c.isspace() for c in value):
        raise ValueError("Ссылка должна быть не длиннее 500 символов и без пробелов.")
    parts = urlsplit(value)
    if parts.scheme.lower() not in ("https", "http") or not parts.hostname or parts.username or parts.password:
        raise ValueError("Укажите полную ссылку, начинающуюся с https:// или http://.")
    return value


def research_profile(u):
    fields = ("id", "name", "role", "city", "place", "grade", "organization", "achievements", "github_url",
              "about", "direction", "topics", "education", "mentoring_experience")
    return {k: u[k] for k in fields} | {"role_name": ROLES[u["role"]]}


def lab_participants(lab_id):
    rows = query("""SELECT u.id, u.name, u.role, u.city, u.place, u.grade, u.organization,
                           u.achievements, u.github_url, COUNT(b.id) AS bookings_count,
                           MAX(CASE WHEN b.day <= :today THEN b.day END) AS last_visit,
                           MIN(CASE WHEN b.day >= :today THEN b.day END) AS next_visit
                    FROM bookings b JOIN users u ON u.id = b.user_id
                    WHERE b.lab_id = :lab AND b.status = 'approved'
                      AND (b.outcome IS NULL OR b.outcome != 'no_show')
                    GROUP BY u.id ORDER BY u.name""", {"lab": lab_id, "today": dt.date.today().isoformat()})
    result = []
    for row in rows:
        projects = query("SELECT id, title, stage FROM projects WHERE user_id = ? ORDER BY id DESC", (row["id"],))
        topics = query("""SELECT b.purpose, b.day, p.id AS project_id, p.title AS project_title
                          FROM bookings b LEFT JOIN projects p ON p.id = b.project_id
                          WHERE b.lab_id = ? AND b.user_id = ? AND b.status = 'approved'
                            AND (b.outcome IS NULL OR b.outcome != 'no_show')
                          ORDER BY b.day DESC, b.time DESC LIMIT 10""", (lab_id, row["id"]))
        result.append(dict(row) | {"role_name": ROLES[row["role"]], "projects": [dict(x) for x in projects],
                                   "topics": [dict(x) for x in topics]})
    return result


def age_from(birth_date):
    try:
        b = dt.date.fromisoformat(birth_date or "")
    except ValueError:
        return None
    t = dt.date.today()
    return t.year - b.year - ((t.month, t.day) < (b.month, b.day))


def public_user(u):
    """Все данные пользователя — только для него самого."""
    if u is None:
        return None
    keys = ("id", "name", "email", "phone", "role", "direction", "topics", "created_at", "birth_date", "show_contacts") + PROFILE_FIELDS
    return {k: u[k] for k in keys} | {"role_name": ROLES[u["role"]], "age": age_from(u["birth_date"])}


def visit_stats(user_id):
    """Статистика заявок пользователя в лаборатории и итогов его визитов."""
    stats = dict.fromkeys(["requests", "pending", "approved", "rejected", "revoked", "rated"] + list(OUTCOMES), 0)
    for r in query("SELECT status, outcome, COUNT(*) AS n FROM bookings WHERE user_id = ? GROUP BY status, outcome", (user_id,)):
        stats["requests"] += r["n"]
        stats[r["status"]] += r["n"]
        if r["outcome"]:
            stats[r["outcome"]] += r["n"]
            stats["rated"] += r["n"]
    # доля визитов без замечаний
    stats["clean_percent"] = round(100 * stats["ok"] / stats["rated"]) if stats["rated"] else None
    return stats


@app.before_request
def load_user_and_check_origin():
    g.user = None
    uid = session.get("uid")
    if uid:
        g.user = query("SELECT * FROM users WHERE id = ?", (uid,), one=True)
        if g.user is None:
            session.pop("uid", None)
    # Защита от подделки запросов с чужих сайтов: изменяющие запросы
    # принимаем только в формате JSON (браузер не отправит такой запрос с чужого сайта без разрешения).
    if request.method == "POST" and request.path.startswith("/api/") and not request.is_json:
        return err("Запрос должен быть в формате JSON.", 415)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return err("Войдите в аккаунт, чтобы продолжить.", 401)
        return view(*args, **kwargs)
    return wrapped


@app.errorhandler(404)
def not_found(_e):
    if request.path.startswith("/api/"):
        return err("Не найдено.", 404)
    return send_from_directory(app.static_folder, "404.html"), 404


@app.route("/")
def page_index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/me")
def api_me():
    pending = 0
    if g.user and g.user["role"] == "mentor":
        pending = query("SELECT COUNT(*) AS n FROM mentor_requests WHERE mentor_id = ? AND status = 'wait'",
                        (g.user["id"],), one=True)["n"]
    pending_bookings = 0
    if g.user and g.user["role"] == "partner":
        pending_bookings = query("SELECT COUNT(*) FROM bookings b JOIN labs l ON l.id = b.lab_id "
                                 "WHERE l.owner_id = ? AND b.status = 'pending'", (g.user["id"],), one=True)[0]
    return ok(user=public_user(g.user), pending_requests=pending, pending_bookings=pending_bookings,
              roles=ROLES, directions=DIRECTIONS, stages=STAGES, booking_statuses=BOOKING_STATUSES,
              outcomes=OUTCOMES)


# ================================================================ регистрация и вход
def current_verification():
    vid = session.get("verif_id")
    if not vid:
        return None
    # Старые подтверждения по SMS использовать нельзя; данные старых аккаунтов сохраняются.
    return query("SELECT * FROM verifications WHERE id = ? AND used = 0 AND contact_type = 'email'",
                 (vid,), one=True)


def reserve_email_send(contact):
    """Общий лимит на адрес: его не обойти новой сессией или повторной регистрацией."""
    db = get_db()
    now = int(time.time())
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("DELETE FROM email_deliveries WHERE sent_at < ?", (now - 86400,))
        last = db.execute("SELECT MAX(sent_at) FROM email_deliveries WHERE contact = ?", (contact,)).fetchone()[0]
        count = db.execute("SELECT COUNT(*) FROM email_deliveries WHERE contact = ? AND sent_at > ?",
                           (contact, now - 3600)).fetchone()[0]
        wait = (last + RESEND_COOLDOWN - now) if last is not None else 0
        if wait > 0:
            db.rollback()
            return f"Новый код можно запросить через {wait} с."
        if count >= MAX_EMAILS_PER_HOUR:
            db.rollback()
            return "Слишком много писем на этот адрес. Попробуйте через час."
        db.execute("INSERT INTO email_deliveries(contact, sent_at) VALUES (?, ?)", (contact, now))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return None


def send_code(verification_id, ctype, contact):
    """Отправляет код только письмом. Возвращает (сообщение_ошибки, HTTP-статус)."""
    if ctype != "email":
        return "Подтверждение доступно только по электронной почте.", 400
    if not notify.email_configured():
        return "Отправка писем пока не настроена. Обратитесь к администратору сайта.", 503
    error = reserve_email_send(contact)
    if error:
        return error, 429
    code = f"{secrets.randbelow(10 ** 6):06d}"
    now = int(time.time())
    execute("UPDATE verifications SET code_hash = ?, expires_at = ?, attempts = 0, last_sent_at = ?, verified = 0 WHERE id = ?",
            (hash_code(code), now + CODE_TTL, now, verification_id))
    v = query("SELECT purpose FROM verifications WHERE id = ?", (verification_id,), one=True)
    action = "восстановления пароля" if v["purpose"] == "reset" else "подтверждения регистрации"
    text = (f"Здравствуйте!\n\nВаш код для {action} на сайте «Научход»: {code}\n\n"
            "Код действует 10 минут. Никому его не сообщайте.\n"
            "Если вы не запрашивали код, просто проигнорируйте это письмо.")
    subject = "Восстановление пароля — Научход" if v["purpose"] == "reset" else "Подтверждение регистрации — Научход"
    try:
        if not notify.send("email", contact, text, subject=subject):
            raise RuntimeError("Письмо не было отправлено")
    except Exception as exc:
        # В журнал не попадают код, пароль SMTP или содержимое письма.
        app.logger.warning("Ошибка отправки кода по email (%s)", type(exc).__name__)
        execute("UPDATE verifications SET code_hash = '', expires_at = 0, verified = 0 WHERE id = ?",
                (verification_id,))
        return "Не удалось отправить письмо. Попробуйте позже или обратитесь к администратору.", 502
    return None, None


def start_verification(purpose, ctype, contact, name="", role="", org_data=None):
    if ctype != "email":
        return err("Введите email. Регистрация и восстановление по телефону недоступны.")
    org_data = org_data or {}
    vid = execute("""INSERT INTO verifications(purpose, contact, contact_type, name, role, city, address,
                     resources, contact_person, code_hash, expires_at, last_sent_at)
                     VALUES (?,?,?,?,?,?,?,?,?, '', 0, 0)""",
                  (purpose, contact, "email", name, role, org_data.get("city"), org_data.get("address"),
                   org_data.get("resources"), org_data.get("contact_person")))
    error, status = send_code(vid, "email", contact)
    if error:
        execute("UPDATE verifications SET used = 1 WHERE id = ?", (vid,))
        return err(error, status)
    session["verif_id"] = vid
    return ok(contact_type="email", cooldown=RESEND_COOLDOWN)


@app.post("/api/register")
def api_register():
    d = body()
    name = str(d.get("name", "")).strip()
    role = d.get("role", "")
    ctype, contact = parse_contact(str(d.get("contact", "")))
    if ctype != "email":
        return err("Введите email, например name@mail.ru. Регистрация по телефону недоступна.")
    if role not in ROLES:
        return err("Выберите, кто вы.")
    org_data = {}
    if role == "partner":
        org_data = {key: str(d.get(key, "")).strip()[:limit] or None for key, limit in
                    (("city", 80), ("address", 300), ("resources", 3000), ("contact_person", 100))}
        if len(name) < 2:
            return err("Укажите название лаборатории или организации.")
        if len(org_data["address"] or "") < 5:
            return err("Укажите адрес организации: город, улицу и дом.")
        if len(org_data["resources"] or "") < 5:
            return err("Расскажите, какое оборудование и ресурсы есть у организации.")
    elif not name:
        name = "Наставник" if role == "mentor" else "Участник"
    elif len(name) < 2:
        return err("Имя должно быть не короче двух символов. Его можно заполнить позже в профиле.")
    if not d.get("agree"):
        return err("Нужно согласие на обработку персональных данных.")
    if user_by_contact("email", contact):
        return err("Эта почта уже зарегистрирована. Войдите или восстановите пароль.", 409)
    return start_verification("register", "email", contact, name[:100], role, org_data)


@app.get("/api/verify")
def api_verify_status():
    v = current_verification()
    if not v:
        return err("Сессия подтверждения не найдена. Начните заново.", 404)
    return ok(contact=mask_contact("email", v["contact"]), contact_type="email",
              purpose=v["purpose"], verified=bool(v["verified"] and v["expires_at"] >= int(time.time())),
              cooldown=max(0, v["last_sent_at"] + RESEND_COOLDOWN - int(time.time())))


@app.post("/api/verify")
def api_verify():
    db = get_db()
    # Параллельные запросы не могут обойти лимит пяти попыток.
    db.execute("BEGIN IMMEDIATE")
    try:
        v = current_verification()
        if not v:
            return err("Сессия подтверждения не найдена. Начните заново.", 404)
        if v["expires_at"] < int(time.time()) or not v["code_hash"]:
            return err("Срок действия кода истёк. Запросите новый.")
        if v["verified"]:
            return ok()
        if v["attempts"] >= MAX_ATTEMPTS:
            return err("Слишком много неверных попыток. Запросите новый код.", 429)
        code = str(body().get("code", "")).strip()
        if not re.fullmatch(r"[0-9]{6}", code) or not hmac.compare_digest(hash_code(code), v["code_hash"]):
            db.execute("UPDATE verifications SET attempts = attempts + 1 WHERE id = ?", (v["id"],))
            db.commit()
            left = MAX_ATTEMPTS - v["attempts"] - 1
            return err(f"Неверный код. Осталось попыток: {left}." if left > 0
                       else "Неверный код. Попытки закончились, запросите новый.")
        db.execute("UPDATE verifications SET verified = 1 WHERE id = ?", (v["id"],))
        db.commit()
        return ok()
    finally:
        if db.in_transaction:
            db.rollback()


@app.post("/api/verify/resend")
def api_resend():
    v = current_verification()
    if not v or (v["verified"] and v["expires_at"] >= int(time.time())):
        return err("Сессия подтверждения не найдена. Начните заново.", 404)
    error, status = send_code(v["id"], "email", v["contact"])
    if error:
        return err(error, status)
    return ok(cooldown=RESEND_COOLDOWN)


@app.post("/api/set-password")
def api_set_password():
    v = current_verification()
    if not v or not v["verified"] or v["expires_at"] < int(time.time()):
        return err("Сначала подтвердите email действующим кодом.", 403)
    d = body()
    p1, p2 = str(d.get("password", "")), str(d.get("password2", ""))
    problems = password_problems(p1, p2)
    if problems:
        return err("Пароль не подходит: " + ", ".join(problems) + ".")
    pw_hash = generate_password_hash(p1)
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        # Повторно проверяем подтверждение под блокировкой, перед изменением аккаунта.
        v = current_verification()
        if not v or not v["verified"] or v["expires_at"] < int(time.time()):
            return err("Сначала подтвердите email действующим кодом.", 403)
        if v["purpose"] == "register":
            if user_by_contact("email", v["contact"]):
                return err("Эта почта уже зарегистрирована. Войдите.", 409)
            db.execute("""INSERT INTO users(name, email, password_hash, role, city, address, resources, contact_person)
                          VALUES (?,?,?,?,?,?,?,?)""",
                       (v["name"], v["contact"], pw_hash, v["role"], v["city"], v["address"],
                        v["resources"], v["contact_person"]))
        else:
            updated = db.execute("UPDATE users SET password_hash = ? WHERE email = ?", (pw_hash, v["contact"]))
            if updated.rowcount != 1:
                return err("Аккаунт с такой почтой не найден.", 404)
        db.execute("UPDATE verifications SET used = 1 WHERE contact = ? AND contact_type = 'email'",
                   (v["contact"],))
        db.commit()
    except sqlite3.IntegrityError:
        return err("Эта почта уже зарегистрирована. Войдите.", 409)
    finally:
        if db.in_transaction:
            db.rollback()
    session.pop("verif_id", None)
    return ok(contact=v["contact"], purpose=v["purpose"])


@app.post("/api/login")
def api_login():
    d = body()
    ctype, contact = parse_contact(str(d.get("contact", "")))
    user = user_by_contact(ctype, contact) if ctype else None
    if not user or not check_password_hash(user["password_hash"], str(d.get("password", ""))):
        time.sleep(0.5)  # замедляет подбор пароля
        return err("Неверная почта/телефон или пароль.", 401)
    session.clear()
    session["uid"] = user["id"]
    session.permanent = bool(d.get("remember"))
    return ok(user=public_user(user))


@app.post("/api/reset")
def api_reset():
    ctype, contact = parse_contact(str(body().get("contact", "")))
    if ctype != "email":
        return err("Введите email аккаунта. Восстановление по телефону недоступно.")
    if not user_by_contact("email", contact):
        return err("Аккаунт с таким контактом не найден.", 404)
    return start_verification("reset", "email", contact)


@app.post("/api/logout")
def api_logout():
    session.clear()
    return ok()


# ================================================================ главная
@app.get("/api/stats")
def api_stats():
    n = lambda sql: query(sql, one=True)[0]  # noqa: E731
    latest = query("SELECT p.id, p.title, p.description, p.stage, u.name AS author FROM projects p "
                   "JOIN users u ON u.id = p.user_id ORDER BY p.id DESC LIMIT 3")
    return ok(version=APP_VERSION, labs=n("SELECT COUNT(*) FROM labs"), equipment=n("SELECT COUNT(*) FROM equipment"),
              mentors=n("SELECT COUNT(*) FROM users WHERE role = 'mentor'"), projects=n("SELECT COUNT(*) FROM projects"),
              latest=[dict(r) for r in latest])


# ================================================================ LabSharing
@app.get("/api/labs")
def api_labs():
    direction = request.args.get("dir", "")
    text = request.args.get("q", "").strip().lower()
    days = [d.isoformat() for d in booking_days()]
    result = []
    for lab in query("SELECT * FROM labs ORDER BY id"):
        equipment = [dict(e) for e in query("SELECT name, spec FROM equipment WHERE lab_id = ?", (lab["id"],))]
        haystack = " ".join([lab["name"], lab["org"]] + [f"{e['name']} {e['spec']}" for e in equipment]).lower()
        if direction in DIRECTIONS and lab["direction"] != direction:
            continue
        if text and text not in haystack:
            continue
        busy = query(f"SELECT COUNT(DISTINCT day || time) FROM bookings WHERE lab_id = ? AND status IN {ACTIVE} "
                     f"AND day IN ({','.join('?' * len(days))})",
                     (lab["id"], *days), one=True)[0]
        result.append(dict(lab) | {"equipment": equipment, "free": len(days) * len(TIMES) - busy,
                                   "mine": bool(g.user and lab["owner_id"] == g.user["id"])})
    return ok(labs=result)


@app.get("/api/labs/<int:lab_id>")
def api_lab(lab_id):
    lab = query("SELECT * FROM labs WHERE id = ?", (lab_id,), one=True)
    if not lab:
        return err("Лаборатория не найдена.", 404)
    days = booking_days()
    rows = query(f"SELECT * FROM bookings WHERE lab_id = ? AND day >= ? AND status IN {ACTIVE}",
                 (lab_id, days[0].isoformat()))
    me = g.user["id"] if g.user else None
    booked = [{"day": b["day"], "time": b["time"], "mine": b["user_id"] == me,
               "status": b["status"] if b["user_id"] == me else None} for b in rows]
    price = 0 if (g.user is None or g.user["role"] in FREE_ROLES) else lab["price"] * 2
    owner = query("SELECT name FROM users WHERE id = ?", (lab["owner_id"],), one=True) if lab["owner_id"] else None
    return ok(lab=dict(lab) | {"safety": lab["safety"].split("\n"), "owner_name": owner["name"] if owner else None,
                               "is_owner": bool(me and lab["owner_id"] == me)},
              equipment=[dict(e) for e in query("SELECT name, spec FROM equipment WHERE lab_id = ?", (lab_id,))],
              days=[d.isoformat() for d in days], times=TIMES, booked=booked, price=price)


@app.post("/api/labs/<int:lab_id>/book")
@login_required
def api_book(lab_id):
    """Заявка на исследовательскую работу. Решение принимает владелец лаборатории."""
    lab = query("SELECT * FROM labs WHERE id = ?", (lab_id,), one=True)
    if not lab:
        return err("Лаборатория не найдена.", 404)
    if lab["owner_id"] == g.user["id"]:
        return err("Это ваша лаборатория: заявки на неё отправляют другие пользователи.")
    d = body()
    day, slot = d.get("day", ""), d.get("time", "")
    if day not in [x.isoformat() for x in booking_days()] or slot not in TIMES:
        return err("Такого слота нет в расписании.")
    if not d.get("safety"):
        return err("Подтвердите, что прочитали правила техники безопасности.")
    purpose = str(d.get("purpose", "")).strip()
    if len(purpose) < 10:
        return err("Опишите тему исследования и план работы в лаборатории: минимум 10 символов.")
    project_id = d.get("project_id") or None
    if project_id is not None:
        try:
            project_id = int(project_id)
        except (ValueError, TypeError):
            return err("Выберите свой исследовательский проект.")
        if not query("SELECT id FROM projects WHERE id = ? AND user_id = ?", (project_id, g.user["id"]), one=True):
            return err("Можно указать только свой проект.", 403)
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        if db.execute(f"SELECT id FROM bookings WHERE lab_id = ? AND day = ? AND time = ? AND status IN {ACTIVE}",
                      (lab_id, day, slot)).fetchone():
            return err("На это время уже есть заявка. Выберите другое время.", 409)
        price = 0 if g.user["role"] in FREE_ROLES else lab["price"] * 2
        cur = db.execute("INSERT INTO bookings(lab_id,user_id,day,time,purpose,price,project_id) VALUES (?,?,?,?,?,?,?)",
                         (lab_id, g.user["id"], day, slot, purpose[:1000], price, project_id))
        db.commit()
        return ok(id=cur.lastrowid, price=price)
    finally:
        if db.in_transaction:
            db.rollback()


@app.post("/api/bookings/<int:booking_id>/<action>")
@login_required
def api_decide_booking(booking_id, action):
    """Организация принимает, отклоняет или отзывает заявку на свою лабораторию."""
    b = query("SELECT b.* FROM bookings b JOIN labs l ON l.id = b.lab_id WHERE b.id = ? AND l.owner_id = ?",
              (booking_id, g.user["id"]), one=True)
    if not b:
        return err("Заявка не найдена или лаборатория принадлежит другой организации.", 404)
    if action == "outcome":
        return set_outcome(b)
    allowed = {"approve": ("pending",), "reject": ("pending",), "revoke": ("approved",)}
    if action not in allowed:
        return err("Неизвестное действие.", 404)
    if b["status"] not in allowed[action]:
        return err(f"Заявка уже {BOOKING_STATUSES[b['status']]}.", 409)
    new_status = {"approve": "approved", "reject": "rejected", "revoke": "revoked"}[action]
    execute("UPDATE bookings SET status = ?, answer = ?, decided_at = datetime('now', 'localtime') WHERE id = ?",
            (new_status, str(body().get("answer", "")).strip()[:300] or None, b["id"]))
    return ok(status=new_status)


def set_outcome(b):
    """Организация отмечает, как прошёл визит: всё хорошо, опоздал, не пришёл, повредил оборудование."""
    d = body()
    outcome = d.get("outcome", "")
    if b["status"] != "approved":
        return err("Итог можно отметить только у принятой заявки.", 409)
    if b["day"] > dt.date.today().isoformat():
        return err("Визит ещё не состоялся. Итог можно отметить в день визита или позже.", 409)
    if outcome not in OUTCOMES:
        return err("Выберите итог визита.")
    note = str(d.get("note", "")).strip()[:300] or None
    if outcome == "damaged" and not note:
        return err("Опишите, что случилось с оборудованием.")
    execute("UPDATE bookings SET outcome = ?, outcome_note = ?, outcome_at = datetime('now', 'localtime') WHERE id = ?",
            (outcome, note, b["id"]))
    return ok(outcome=outcome)


@app.get("/api/org")
@login_required
def api_org():
    """Кабинет организации: её лаборатории и заявки на них."""
    if g.user["role"] != "partner":
        return err("Раздел доступен только организациям.", 403)
    uid = g.user["id"]
    today = dt.date.today().isoformat()
    labs = query("""SELECT l.id, l.name, l.direction, l.price,
                    COUNT(b.id) AS requests,
                    SUM(b.status = 'pending') AS pending,
                    SUM(b.status = 'approved') AS approved,
                    SUM(b.status = 'rejected') AS rejected,
                    SUM(b.status = 'revoked') AS revoked,
                    SUM(b.status = 'approved' AND b.day >= :today) AS upcoming,
                    SUM(b.outcome = 'ok') AS ok, SUM(b.outcome = 'late') AS late,
                    SUM(b.outcome = 'no_show') AS no_show, SUM(b.outcome = 'damaged') AS damaged,
                    SUM(b.status = 'approved' AND b.day <= :today AND b.outcome IS NULL) AS unrated
                    FROM labs l LEFT JOIN bookings b ON b.lab_id = l.id
                    WHERE l.owner_id = :uid GROUP BY l.id ORDER BY l.id""", {"uid": uid, "today": today})
    labs = [{k: (v or 0) if k not in ("name", "direction") else v for k, v in dict(x).items()} for x in labs]
    totals = {k: sum(l[k] for l in labs) for k in
              ("requests", "pending", "approved", "rejected", "revoked", "upcoming", "ok", "late", "no_show", "damaged", "unrated")}
    bookings = query("""SELECT b.*, l.name AS lab, u.name AS user_name, u.role AS user_role,
                        COALESCE(u.email, u.phone) AS user_contact
                        FROM bookings b JOIN labs l ON l.id = b.lab_id JOIN users u ON u.id = b.user_id
                        WHERE l.owner_id = ?
                        ORDER BY CASE b.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, b.day, b.time""", (uid,))
    user_stats = {}
    result = []
    for b in bookings:
        if b["user_id"] not in user_stats:
            user_stats[b["user_id"]] = visit_stats(b["user_id"])
        result.append(dict(b) | {"user_role": ROLES[b["user_role"]], "user_stats": user_stats[b["user_id"]],
                                 "can_rate": b["status"] == "approved" and b["day"] <= today})
    for item in result:
        applicant = query("SELECT * FROM users WHERE id = ?", (item["user_id"],), one=True)
        item["applicant"] = research_profile(applicant)
        item["projects"] = [dict(x) for x in query("SELECT id,title,stage FROM projects WHERE user_id = ? ORDER BY id DESC", (item["user_id"],))]
        item["project"] = next((x for x in item["projects"] if x["id"] == item.get("project_id")), None)
    participants = [{"lab_id": lab["id"], "lab_name": lab["name"], "people": lab_participants(lab["id"])} for lab in labs]
    return ok(labs=labs, totals=totals, bookings=result, outcomes=OUTCOMES, participants=participants)


@app.get("/api/labs/<int:lab_id>/participants")
@login_required
def api_lab_participants(lab_id):
    lab = query("SELECT id,name FROM labs WHERE id = ? AND owner_id = ?", (lab_id, g.user["id"]), one=True)
    if not lab or g.user["role"] != "partner":
        return err("Список участников доступен только организации-владельцу.", 403)
    return ok(lab=dict(lab), participants=lab_participants(lab_id))


@app.post("/api/labs")
@login_required
def api_create_lab():
    """Организация добавляет новую лабораторию."""
    if g.user["role"] != "partner":
        return err("Добавлять лаборатории могут только организации.", 403)
    d = body()
    name = str(d.get("name", "")).strip()
    org = str(d.get("org", "")).strip() or g.user["name"]
    direction = d.get("direction", "")
    description = str(d.get("description", "")).strip()
    address = str(d.get("address", "")).strip() or g.user["address"] or ""
    if len(address) < 5:
        return err("Укажите адрес лаборатории.")
    safety = [line.strip(" -•\t") for line in str(d.get("safety", "")).splitlines() if line.strip(" -•\t")]
    try:
        price = int(str(d.get("price", "0")).replace(" ", ""))
    except ValueError:
        return err("Цена — целое число рублей за час.")
    equipment = []
    for line in str(d.get("equipment", "")).splitlines():
        line = line.strip(" -•\t")
        if not line:
            continue
        for sep in ("|", " — ", " - ", ":"):
            if sep in line:
                item, spec = line.split(sep, 1)
                break
        else:
            item, spec = line, ""
        equipment.append((item.strip()[:100], spec.strip()[:100]))
    if len(name) < 5:
        return err("Название лаборатории — минимум 5 символов.")
    if direction not in DIRECTIONS:
        return err("Выберите направление.")
    if not 0 <= price <= 100000:
        return err("Цена — от 0 до 100 000 ₽ за час.")
    if not equipment:
        return err("Добавьте хотя бы один прибор.")
    if not safety:
        return err("Добавьте хотя бы одно правило техники безопасности.")
    db = get_db()
    with db:
        cur = db.execute("INSERT INTO labs(owner_id,name,org,direction,price,description,safety,address) VALUES (?,?,?,?,?,?,?,?)",
                         (g.user["id"], name[:150], org[:150], direction, price, description[:1000], "\n".join(safety)[:2000], address[:300]))
        lab_id = cur.lastrowid
        db.executemany("INSERT INTO equipment(lab_id,name,spec) VALUES (?,?,?)", [(lab_id,n,sp) for n,sp in equipment])
    return ok(id=lab_id)


# ================================================================ SciMentoring
@app.get("/api/mentors")
def api_mentors():
    direction = request.args.get("dir", "")
    sql, args = "SELECT * FROM users WHERE role = 'mentor'", []
    if direction in DIRECTIONS:
        sql += " AND direction = ?"
        args.append(direction)
    result = []
    for m in query(sql + " ORDER BY name", args):
        status = None
        if g.user:
            r = query("SELECT id, status FROM mentor_requests WHERE mentee_id = ? AND mentor_id = ?",
                      (g.user["id"], m["id"]), one=True)
            status = dict(r) if r else None
        mentees = query("SELECT COUNT(*) FROM mentor_requests WHERE mentor_id = ? AND status = 'ok'", (m["id"],), one=True)[0]
        result.append({"id": m["id"], "name": m["name"], "direction": m["direction"], "topics": m["topics"],
                       "about": m["about"], "hours": mentor_hours(m["id"]), "mentees": mentees,
                       "request": status, "is_me": bool(g.user and g.user["id"] == m["id"])})
    return ok(mentors=result)


@app.post("/api/mentors/<int:mentor_id>/request")
@login_required
def api_request_mentor(mentor_id):
    mentor = query("SELECT * FROM users WHERE id = ? AND role = 'mentor'", (mentor_id,), one=True)
    if not mentor:
        return err("Наставник не найден.", 404)
    if mentor["id"] == g.user["id"]:
        return err("Нельзя отправить заявку самому себе.")
    message = str(body().get("message", "")).strip()[:500] or "Здравствуйте! Хочу работать с вами над проектом."
    try:
        execute("INSERT INTO mentor_requests(mentee_id, mentor_id, message) VALUES (?,?,?)", (g.user["id"], mentor_id, message))
    except sqlite3.IntegrityError:
        return err("Вы уже отправляли заявку этому наставнику.", 409)
    return ok()


@app.get("/api/chats")
@login_required
def api_chats():
    uid = g.user["id"]
    incoming = query("SELECT r.id, r.mentee_id, r.message, r.created_at, u.name AS mentee_name, u.role AS mentee_role "
                     "FROM mentor_requests r JOIN users u ON u.id = r.mentee_id "
                     "WHERE r.mentor_id = ? AND r.status = 'wait' ORDER BY r.id DESC", (uid,))
    outgoing = query("SELECT r.id, r.status, r.created_at, u.name AS mentor_name FROM mentor_requests r "
                     "JOIN users u ON u.id = r.mentor_id WHERE r.mentee_id = ? AND r.status != 'ok' ORDER BY r.id DESC", (uid,))
    chats = query("""
        SELECT r.id, CASE WHEN r.mentor_id = :uid THEN mt.name ELSE mr.name END AS other_name,
               CASE WHEN r.mentor_id = :uid THEN 'Подопечный' ELSE 'Наставник · ' || mr.direction END AS other_info,
               (SELECT text FROM messages WHERE request_id = r.id ORDER BY id DESC LIMIT 1) AS last_text,
               (SELECT created_at FROM messages WHERE request_id = r.id ORDER BY id DESC LIMIT 1) AS last_at
        FROM mentor_requests r JOIN users mr ON mr.id = r.mentor_id JOIN users mt ON mt.id = r.mentee_id
        WHERE r.status = 'ok' AND (r.mentor_id = :uid OR r.mentee_id = :uid)
        ORDER BY COALESCE(last_at, r.created_at) DESC""", {"uid": uid})
    return ok(incoming=[dict(r) | {"mentee_role": ROLES[r["mentee_role"]]} for r in incoming],
              outgoing=[dict(r) for r in outgoing], chats=[dict(r) for r in chats])


@app.post("/api/requests/<int:req_id>/<action>")
@login_required
def api_answer_request(req_id, action):
    r = query("SELECT * FROM mentor_requests WHERE id = ? AND mentor_id = ? AND status = 'wait'",
              (req_id, g.user["id"]), one=True)
    if not r or action not in ("accept", "decline"):
        return err("Заявка не найдена.", 404)
    if action == "accept":
        execute("UPDATE mentor_requests SET status = 'ok' WHERE id = ?", (r["id"],))
        execute("INSERT INTO messages(request_id, sender_id, text) VALUES (?,?,?)",
                (r["id"], g.user["id"], "Заявку принял(а). Расскажите подробнее о проекте и когда вам удобно встретиться."))
    else:
        execute("UPDATE mentor_requests SET status = 'declined' WHERE id = ?", (r["id"],))
    return ok(chat_id=r["id"])


def get_chat(req_id):
    r = query("""SELECT r.*, mr.name AS mentor_name, mt.name AS mentee_name, mr.direction FROM mentor_requests r
                 JOIN users mr ON mr.id = r.mentor_id JOIN users mt ON mt.id = r.mentee_id
                 WHERE r.id = ? AND r.status = 'ok'""", (req_id,), one=True)
    if not r or g.user["id"] not in (r["mentor_id"], r["mentee_id"]):
        return None
    return r


@app.get("/api/chats/<int:req_id>")
@login_required
def api_chat(req_id):
    r = get_chat(req_id)
    if not r:
        return err("Чат не найден.", 404)
    after = request.args.get("after", "0")
    messages = query("SELECT id, sender_id, text, created_at FROM messages WHERE request_id = ? AND id > ? ORDER BY id",
                     (r["id"], int(after) if after.isdigit() else 0))
    is_mentor = g.user["id"] == r["mentor_id"]
    return ok(chat={"id": r["id"], "mentor_name": r["mentor_name"], "mentee_name": r["mentee_name"],
                    "direction": r["direction"], "is_mentor": is_mentor, "me": g.user["id"],
                    "mentee_id": r["mentee_id"]},
              messages=[dict(m) for m in messages])


@app.post("/api/chats/<int:req_id>/messages")
@login_required
def api_send_message(req_id):
    r = get_chat(req_id)
    if not r:
        return err("Чат не найден.", 404)
    text = str(body().get("text", "")).strip()
    if not text:
        return err("Пустое сообщение.")
    mid = execute("INSERT INTO messages(request_id, sender_id, text) VALUES (?,?,?)", (r["id"], g.user["id"], text[:2000]))
    return ok(id=mid)


# ================================================================ ProjectHub
@app.get("/api/projects")
def api_projects():
    stage = request.args.get("stage", "")
    sql = ("SELECT p.*, u.name AS author, u.role AS author_role, "
           "(SELECT COUNT(*) FROM project_responses WHERE project_id = p.id) AS responses "
           "FROM projects p JOIN users u ON u.id = p.user_id")
    args = []
    if stage.isdigit() and int(stage) < len(STAGES):
        sql += " WHERE p.stage = ?"
        args.append(int(stage))
    return ok(projects=[dict(p) for p in query(sql + " ORDER BY p.id DESC", args)])


@app.post("/api/projects")
@login_required
def api_create_project():
    d = body()
    title = str(d.get("title", "")).strip()
    description = str(d.get("description", "")).strip()
    stage = str(d.get("stage", ""))
    if len(title) < 5:
        return err("Тема проекта — минимум 5 символов.")
    if len(description) < 20:
        return err("Опишите проект подробнее (минимум 20 символов).")
    if not stage.isdigit() or int(stage) >= len(STAGES):
        return err("Выберите стадию.")
    needs = ", ".join(s.strip() for s in str(d.get("needs", "")).split(",") if s.strip())
    pid = execute("INSERT INTO projects(user_id, title, description, stage, needs) VALUES (?,?,?,?,?)",
                  (g.user["id"], title[:150], description[:3000], int(stage), needs[:500]))
    return ok(id=pid)


@app.get("/api/projects/<int:project_id>")
def api_project(project_id):
    p = query("SELECT p.*, u.name AS author, u.role AS author_role FROM projects p JOIN users u ON u.id = p.user_id "
              "WHERE p.id = ?", (project_id,), one=True)
    if not p:
        return err("Проект не найден.", 404)
    responses = query("SELECT r.id, r.user_id, r.kind, r.message, r.created_at, u.name, u.role FROM project_responses r "
                      "JOIN users u ON u.id = r.user_id WHERE r.project_id = ? ORDER BY r.id DESC", (project_id,))
    return ok(project=dict(p) | {"author_role": ROLES[p["author_role"]], "mine": bool(g.user and g.user["id"] == p["user_id"])},
              responses=[dict(r) | {"role": ROLES[r["role"]], "kind_name": RESPONSE_KINDS[r["kind"]]} for r in responses],
              kinds=RESPONSE_KINDS)


@app.post("/api/projects/<int:project_id>/respond")
@login_required
def api_respond(project_id):
    p = query("SELECT * FROM projects WHERE id = ?", (project_id,), one=True)
    if not p:
        return err("Проект не найден.", 404)
    d = body()
    kind, message = d.get("kind", ""), str(d.get("message", "")).strip()
    if p["user_id"] == g.user["id"]:
        return err("Это ваш проект.")
    if kind not in RESPONSE_KINDS or len(message) < 5:
        return err("Выберите тип отклика и напишите сообщение автору (от 5 символов).")
    execute("INSERT INTO project_responses(project_id, user_id, kind, message) VALUES (?,?,?,?)",
            (project_id, g.user["id"], kind, message[:1000]))
    return ok()


@app.post("/api/projects/<int:project_id>/delete")
@login_required
def api_delete_project(project_id):
    p = query("SELECT * FROM projects WHERE id = ? AND user_id = ?", (project_id, g.user["id"]), one=True)
    if not p:
        return err("Проект не найден.", 404)
    execute("DELETE FROM projects WHERE id = ?", (p["id"],))
    return ok()


# ================================================================ Social Credit
@app.get("/api/credit")
@login_required
def api_credit():
    uid = g.user["id"]
    if g.user["role"] == "mentor":
        entries = query("SELECT c.*, u.name AS other FROM credit_entries c JOIN users u ON u.id = c.mentee_id "
                        "WHERE c.mentor_id = ? ORDER BY c.day DESC, c.id DESC", (uid,))
        mentees = query("SELECT u.id, u.name FROM mentor_requests r JOIN users u ON u.id = r.mentee_id "
                        "WHERE r.mentor_id = ? AND r.status = 'ok' ORDER BY u.name", (uid,))
    else:
        entries = query("SELECT c.*, u.name AS other FROM credit_entries c JOIN users u ON u.id = c.mentor_id "
                        "WHERE c.mentee_id = ? ORDER BY c.day DESC, c.id DESC", (uid,))
        mentees = []
    return ok(is_mentor=g.user["role"] == "mentor", entries=[dict(e) for e in entries],
              mentees=[dict(m) for m in mentees], total=mentor_hours(uid), goal=CREDIT_GOAL,
              today=dt.date.today().isoformat())


@app.post("/api/credit")
@login_required
def api_add_credit():
    if g.user["role"] != "mentor":
        return err("Записывать занятия могут только наставники.", 403)
    d = body()
    link = query("SELECT * FROM mentor_requests WHERE mentor_id = ? AND mentee_id = ? AND status = 'ok'",
                 (g.user["id"], d.get("mentee_id")), one=True)
    try:
        hours = float(str(d.get("hours", "0")).replace(",", "."))
        day = dt.date.fromisoformat(str(d.get("day", "")))
    except ValueError:
        return err("Проверьте дату и количество часов.")
    fmt = d.get("format", "")
    if not link:
        return err("Выберите подопечного.")
    if day > dt.date.today():
        return err("Дата занятия не может быть в будущем.")
    if not (0 < hours <= 8):
        return err("Часы — от 0,5 до 8.")
    if fmt not in ("Очно", "Онлайн"):
        return err("Выберите формат.")
    execute("INSERT INTO credit_entries(mentor_id, mentee_id, day, format, hours, note) VALUES (?,?,?,?,?,?)",
            (g.user["id"], link["mentee_id"], day.isoformat(), fmt, hours, str(d.get("note", "")).strip()[:200]))
    return ok()


@app.post("/api/credit/<int:entry_id>/<action>")
@login_required
def api_answer_credit(entry_id, action):
    e = query("SELECT * FROM credit_entries WHERE id = ? AND mentee_id = ? AND status = 'pending'",
              (entry_id, g.user["id"]), one=True)
    if not e or action not in ("confirm", "reject"):
        return err("Запись не найдена.", 404)
    execute("UPDATE credit_entries SET status = ? WHERE id = ?", ("confirmed" if action == "confirm" else "rejected", e["id"]))
    return ok()


@app.get("/api/credit/export.csv")
@login_required
def api_credit_export():
    if g.user["role"] != "mentor":
        return err("Выписка доступна только наставникам.", 403)
    rows = query("SELECT c.*, u.name AS mentee FROM credit_entries c JOIN users u ON u.id = c.mentee_id "
                 "WHERE c.mentor_id = ? AND c.status = 'confirmed' ORDER BY c.day", (g.user["id"],))
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Выписка о волонтёрской деятельности (наставничество)"])
    w.writerow(["Наставник", g.user["name"]])
    w.writerow(["Всего подтверждённых часов", fmt_hours(sum(r["hours"] for r in rows))])
    w.writerow([])
    w.writerow(["Дата", "Подопечный", "Формат", "Часы", "Комментарий"])
    for r in rows:
        w.writerow([r["day"], r["mentee"], r["format"], fmt_hours(r["hours"]), r["note"] or ""])
    return Response("﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=nauchkhod_hours.csv"})


def fmt_hours(value):
    value = float(value or 0)
    return (f"{value:.1f}".rstrip("0").rstrip(".")).replace(".", ",")


# ================================================================ личный кабинет
@app.get("/api/profile")
@login_required
def api_profile():
    uid = g.user["id"]
    bookings = query("SELECT b.*, l.name AS lab FROM bookings b JOIN labs l ON l.id = b.lab_id "
                     "WHERE b.user_id = ? AND b.day >= date('now', 'localtime', '-14 days') "
                     "ORDER BY b.day DESC, b.time DESC", (uid,))
    projects = query("SELECT p.*, (SELECT COUNT(*) FROM project_responses WHERE project_id = p.id) AS responses "
                     "FROM projects p WHERE p.user_id = ? ORDER BY p.id DESC", (uid,))
    return ok(user=public_user(g.user), bookings=[dict(b) for b in bookings], projects=[dict(p) for p in projects],
              stats=visit_stats(uid), outcomes=OUTCOMES)


@app.post("/api/profile")
@login_required
def api_save_profile():
    d = body()
    name = str(d.get("name", "")).strip()
    if len(name) < 2:
        return err("Укажите имя или название организации: минимум два символа.")
    birth = str(d.get("birth_date", g.user["birth_date"] or "")).strip() or None
    if birth:
        age = age_from(birth)
        if age is None or not 7 <= age <= 100:
            return err("Проверьте дату рождения: возраст должен быть от 7 до 100 лет.")
    telegram = str(d.get("telegram", g.user["telegram"] or "")).strip().lstrip("@") or None
    if telegram and not re.fullmatch(r"[A-Za-z0-9_]{5,32}", telegram):
        return err("Ник в Telegram: от 5 до 32 латинских букв, цифр или знаков подчёркивания.")
    try:
        github = clean_url(d.get("github_url", g.user["github_url"]))
        website = clean_url(d.get("website_url", g.user["website_url"]))
    except ValueError as exc:
        return err(str(exc))
    limits = {"about": 2000, "city": 80, "place": 150, "grade": 40, "interests": 500,
              "organization": 200, "achievements": 5000, "education": 2000, "mentoring_experience": 3000,
              "address": 300, "resources": 3000, "contact_person": 100, "topics": 1500}
    values = {key: str(d.get(key, g.user[key] or "")).strip()[:limit] or None for key, limit in limits.items()}
    direction = d.get("direction", g.user["direction"])
    values.update(name=name[:100], birth_date=birth, telegram=telegram, github_url=github, website_url=website,
                  direction=direction if direction in DIRECTIONS else None,
                  show_contacts=1 if d.get("show_contacts", g.user["show_contacts"]) else 0)
    execute("UPDATE users SET " + ", ".join(key + " = ?" for key in values) + " WHERE id = ?",
            (*values.values(), g.user["id"]))
    return ok()


@app.get("/api/users/<int:user_id>")
def api_user(user_id):
    """Публичный профиль: только то, что человек сам заполнил."""
    u = query("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    if not u:
        return err("Пользователь не найден.", 404)
    is_me = bool(g.user and g.user["id"] == u["id"])
    data = {k: u[k] for k in ("id", "name", "role", "direction", "topics", "created_at") + PROFILE_FIELDS}
    data |= {"role_name": ROLES[u["role"]], "age": age_from(u["birth_date"]), "is_me": is_me}
    if u["show_contacts"] or is_me:
        data |= {"email": u["email"], "phone": u["phone"]}
    projects = query("SELECT id, title, stage FROM projects WHERE user_id = ? ORDER BY id DESC", (user_id,))
    visits = query("""SELECT b.day, b.outcome, l.name AS lab FROM bookings b JOIN labs l ON l.id = b.lab_id
                      WHERE b.user_id = ? AND b.outcome IS NOT NULL ORDER BY b.day DESC LIMIT 10""", (user_id,))
    extra = {}
    if u["role"] == "mentor":
        extra["mentor"] = {"hours": mentor_hours(user_id), "mentees": query(
            "SELECT COUNT(*) FROM mentor_requests WHERE mentor_id = ? AND status = 'ok'", (user_id,), one=True)[0]}
    if u["role"] == "partner":
        extra["labs"] = [dict(x) for x in query("SELECT id, name, direction FROM labs WHERE owner_id = ? ORDER BY id", (user_id,))]
    return ok(user=data, stats=visit_stats(user_id), visits=[dict(v) for v in visits],
              projects=[dict(p) for p in projects], outcomes=OUTCOMES, **extra)


with app.app_context():
    init_db()

if __name__ == "__main__":
    print("\n  Научход запущен: откройте в браузере http://127.0.0.1:5000\n")
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
