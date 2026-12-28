-- Схема базы данных «Научход» (SQLite)

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT UNIQUE,
    phone         TEXT UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('school', 'student', 'mentor', 'partner')),
    direction     TEXT,               -- направление (для наставников)
    topics        TEXT,               -- чем может помочь (для наставников)
    about         TEXT,
    -- профиль: всё по желанию
    birth_date    TEXT,               -- YYYY-MM-DD, по ней считается возраст
    city          TEXT,
    place         TEXT,               -- школа, вуз или организация
    grade         TEXT,               -- класс или курс
    interests     TEXT,
    telegram      TEXT,
    achievements TEXT,              -- достижения в исследованиях и проектах, по одному на строку
    organization TEXT,              -- исследовательская организация, кружок или команда
    github_url TEXT,
    education TEXT,                 -- образование наставника
    mentoring_experience TEXT,
    address TEXT,                   -- адрес организации
    resources TEXT,                 -- оборудование и ресурсы организации
    contact_person TEXT,
    website_url TEXT,
    show_contacts INTEGER NOT NULL DEFAULT 0,  -- показывать почту/телефон другим
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (email IS NOT NULL OR phone IS NOT NULL)
);

-- Коды подтверждения для регистрации и восстановления пароля
CREATE TABLE IF NOT EXISTS verifications (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    purpose      TEXT NOT NULL CHECK (purpose IN ('register', 'reset')),
    contact      TEXT NOT NULL,       -- email; старые телефонные записи сохраняются для совместимости
    contact_type TEXT NOT NULL CHECK (contact_type IN ('email', 'phone')),
    name         TEXT,
    role         TEXT,
    city         TEXT,
    address      TEXT,
    resources    TEXT,
    contact_person TEXT,
    code_hash    TEXT NOT NULL,       -- храним не сам код, а его хеш
    expires_at   INTEGER NOT NULL,    -- unix-время
    attempts     INTEGER NOT NULL DEFAULT 0,
    last_sent_at INTEGER NOT NULL,
    verified     INTEGER NOT NULL DEFAULT 0,
    used         INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS labs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- организация-владелец
    name        TEXT NOT NULL,
    org         TEXT NOT NULL,
    direction   TEXT NOT NULL,
    price       INTEGER NOT NULL,     -- ₽ за час для организаций
    description TEXT,
    address     TEXT,
    safety      TEXT NOT NULL         -- правила ТБ, по одному на строку
);

CREATE TABLE IF NOT EXISTS equipment (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    lab_id INTEGER NOT NULL REFERENCES labs(id) ON DELETE CASCADE,
    name   TEXT NOT NULL,
    spec   TEXT
);

-- Заявки на время в лаборатории. Пользователь отправляет заявку,
-- организация-владелец принимает, отклоняет или отзывает её.
CREATE TABLE IF NOT EXISTS bookings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lab_id      INTEGER NOT NULL REFERENCES labs(id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day         TEXT NOT NULL,         -- YYYY-MM-DD
    time        TEXT NOT NULL,         -- HH:MM, слот 2 часа
    purpose     TEXT,               -- тема исследования и план работы
    project_id  INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    price       INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'approved', 'rejected', 'revoked')),
    answer      TEXT,                  -- комментарий организации
    decided_at  TEXT,
    -- итог визита, его отмечает организация после принятой заявки
    outcome      TEXT CHECK (outcome IN ('ok', 'late', 'no_show', 'damaged')),
    outcome_note TEXT,
    outcome_at   TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS bookings_slot ON bookings(lab_id, day, time);

CREATE TABLE IF NOT EXISTS mentor_requests (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    mentee_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mentor_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message    TEXT,
    status     TEXT NOT NULL DEFAULT 'wait' CHECK (status IN ('wait', 'ok', 'declined')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (mentee_id, mentor_id)
);

CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER NOT NULL REFERENCES mentor_requests(id) ON DELETE CASCADE,
    sender_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    text       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    description TEXT NOT NULL,
    stage       INTEGER NOT NULL DEFAULT 0,  -- индекс в STAGES
    needs       TEXT,                        -- через запятую
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS project_responses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL CHECK (kind IN ('mentor', 'resource', 'team')),
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Social Credit: часы наставничества
CREATE TABLE IF NOT EXISTS credit_entries (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    mentor_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mentee_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day        TEXT NOT NULL,
    format     TEXT NOT NULL CHECK (format IN ('Очно', 'Онлайн')),
    hours      REAL NOT NULL CHECK (hours > 0 AND hours <= 8),
    note       TEXT,
    status     TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'rejected')),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- Попытки отправки писем: общий лимит на email между сессиями и сценариями.
-- Старые записи автоматически удаляются через сутки. Кодов и паролей здесь нет.
CREATE TABLE IF NOT EXISTS email_deliveries (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    contact TEXT NOT NULL,
    sent_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS email_deliveries_contact_time ON email_deliveries(contact, sent_at);
