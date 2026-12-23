"""Библиотека программ и личный дневник спортсмена."""
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Program:
    title: str
    focus: str
    minutes: int
    description: str
    blocks: tuple[tuple[str, str], ...]


PROGRAMS = {
    "full-body": Program("Всё тело", "Функциональный тренинг", 25,
        "Короткое занятие с собственным весом для знакомства с базовыми движениями.",
        (("Разминка · 5 мин", "Ходьба на месте и плавные движения плечами."),
         ("Основная часть · 15 мин", "Приседания до стула, отжимания от стены и ягодичный мост в комфортном темпе."),
         ("Завершение · 5 мин", "Спокойная ходьба и восстановление дыхания."))),
    "mobility": Program("Мягкая мобильность", "Подвижность", 15,
        "Спокойная практика для плеч, грудного отдела и тазобедренных суставов.",
        (("Начало · 3 мин", "Плавные круги плечами и лёгкие шаги на месте."),
         ("Основная часть · 9 мин", "Мягкие повороты корпуса и движения тазом в комфортной амплитуде."),
         ("Завершение · 3 мин", "Спокойное дыхание и расслабление плеч."))),
    "walking": Program("Ходьба в темпе", "Выносливость", 30,
        "Прогулка с изменением темпа по ровному маршруту.",
        (("Начало · 5 мин", "Пройдите первый отрезок в привычном темпе."),
         ("Основная часть · 20 мин", "Чередуйте чуть более быструю и спокойную ходьбу."),
         ("Завершение · 5 мин", "Постепенно вернитесь к спокойному темпу."))),
}


def today():
    return datetime.now(ZoneInfo("Europe/Moscow")).date()


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS training_log (
        id INTEGER PRIMARY KEY,
        account_id INTEGER NOT NULL REFERENCES accounts(id),
        day TEXT NOT NULL,
        title TEXT NOT NULL,
        minutes INTEGER NOT NULL CHECK (minutes BETWEEN 1 AND 600),
        note TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS training_log_account ON training_log (account_id, day DESC, id DESC)")


def entries(db, account_id):
    return db.execute("""SELECT day, title, minutes, note FROM training_log
        WHERE account_id=? ORDER BY day DESC, id DESC""", (account_id,)).fetchall()


def add_entry(db, account_id, day, title, minutes, note):
    db.execute("INSERT INTO training_log (account_id,day,title,minutes,note) VALUES (?,?,?,?,?)",
               (account_id, day.isoformat(), title, minutes, note))
