#!/usr/bin/env python3
"""Обновление существующей установки /srv/nauchkhod. Запускается через update-server.sh."""
import json
import os
from pathlib import Path
import pwd
import shutil
import sqlite3
import subprocess
import tempfile
import time
from urllib.request import ProxyHandler, build_opener

VERSION = "2026.10.22-research"
PROTECTED = {".env", ".secret_key", ".venv", ".gunicorn", "__pycache__", "uploads"}


def protected(path):
    return any(part in PROTECTED for part in path.parts) or path.name.endswith(
        (".db", ".db-wal", ".db-shm", ".sqlite", ".sqlite3", ".pyc"))


def source_files(source):
    result = []
    for path in source.rglob("*"):
        rel = path.relative_to(source)
        if path.is_symlink():
            raise RuntimeError("В архиве не должно быть символических ссылок.")
        if path.is_file() and not protected(rel):
            result.append(rel)
    return sorted(result)


def database_path(target):
    settings = {}
    env = target / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                settings[key.strip()] = value.strip().strip('"').strip("'")
    raw = settings.get("DB_PATH") or str(target / "nauchkhod.db")
    path = Path(raw)
    if not path.is_absolute():
        path = target / path
    return path.resolve()


def snapshot(target, backup):
    # Сервис остановлен: можно получить согласованную копию кода и базы.
    def ignore(directory, names):
        return [name for name in names if protected((Path(directory) / name).relative_to(target))]
    shutil.copytree(target, backup / "code", ignore=ignore)
    for name in (".env", ".secret_key"):
        path = target / name
        if path.exists():
            shutil.copy2(path, backup / name)
    db = database_path(target)
    if db.exists():
        with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as src:
            with sqlite3.connect(backup / "database.sqlite") as dst:
                src.backup(dst)
    (backup / "database-path.txt").write_text(str(db) + "\n", encoding="utf-8")


def copy_release(source, target, files, uid, gid):
    for rel in files:
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / rel, dest)
        os.chown(dest, uid, gid)
        parent = dest.parent
        while parent != target:
            os.chown(parent, uid, gid)
            parent = parent.parent


def wait_for_site():
    opener = build_opener(ProxyHandler({}))
    for _ in range(25):
        try:
            with opener.open("http://127.0.0.1:8000/api/stats", timeout=2) as response:
                data = json.load(response)
                if data.get("ok") and data.get("version") == VERSION:
                    return True
        except Exception:
            pass
        time.sleep(1)
    return False


def deploy(source, target, backup_root, run=subprocess.run, health=wait_for_site, owner=None):
    source, target = source.resolve(), target.resolve()
    if source == target or target in source.parents or source in target.parents:
        raise RuntimeError("Распакуйте новый архив отдельно от рабочей папки /srv/nauchkhod.")
    for required in ("app.py", "schema.sql", "notify.py", "public"):
        if not (source / required).exists() or not (target / required).exists():
            raise RuntimeError("Не найдены файлы проекта. Сначала проверьте путь /srv/nauchkhod.")
    interpreter = target / ".venv/bin/python"
    if not interpreter.exists():
        raise RuntimeError("Не найдено существующее виртуальное окружение /srv/nauchkhod/.venv.")
    files = source_files(source)
    for rel in files:
        if rel.suffix == ".py":
            compile((source / rel).read_text(encoding="utf-8"), str(rel), "exec")
    run([str(interpreter), "-c", "import flask, werkzeug"], check=True)
    if owner is None:
        account = pwd.getpwnam("nauchkhod")
        owner = (account.pw_uid, account.pw_gid)
    backup_root.mkdir(parents=True, exist_ok=True)
    os.chmod(backup_root, 0o700)
    backup = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=backup_root))
    copied = False
    have_snapshot = False
    run(["systemctl", "stop", "nauchkhod"], check=True)
    try:
        snapshot(target, backup)
        have_snapshot = True
        copied = True
        copy_release(source, target, files, *owner)
        run(["systemctl", "start", "nauchkhod"], check=True)
        if not health():
            raise RuntimeError("Новая версия не прошла проверку запуска.")
    except BaseException:
        # Откат кода. База не откатывается: миграции только добавляют поля,
        # поэтому уже существующие или вновь записанные данные не теряются.
        if copied and have_snapshot:
            run(["systemctl", "stop", "nauchkhod"], check=False)
            old_files = set(source_files(backup / "code"))
            for rel in files:
                if rel not in old_files:
                    (target / rel).unlink(missing_ok=True)
            copy_release(backup / "code", target, sorted(old_files), *owner)
        run(["systemctl", "start", "nauchkhod"], check=False)
        print("Обновление прервано. Папка резервной копии:", backup)
        raise
    print("Обновление выполнено. Версия:", VERSION)
    print("База данных, .env, почтовый пароль и .secret_key сохранены.")
    print("Резервная копия:", backup)
    print("Откройте https://j.amelkin.su и обновите страницу через Ctrl+F5.")
    return backup


def main():
    if os.geteuid() != 0:
        raise SystemExit("Запустите этот скрипт под root.")
    os.umask(0o077)
    try:
        deploy(Path(__file__).resolve().parent, Path("/srv/nauchkhod"), Path("/var/backups/nauchkhod"))
    except Exception as exc:
        raise SystemExit("Ошибка обновления: " + str(exc))


if __name__ == "__main__":
    main()
