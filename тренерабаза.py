"""Демонстрационные профили тренеров и их оформление в каталоге."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    slug: str
    name: str
    focus: str
    bio: str
    rating: str
    rate: int

    @property
    def email(self):
        return f"{self.slug}@coaches.aspart.invalid"


PROFILES = (
    Profile("anna", "Анна Морозова", "Функциональный тренинг",
            "Помогает развивать силу, выносливость и координацию. Составляет круговые тренировки с упражнениями на всё тело и подбирает нагрузку под уровень спортсмена.", "4.9", 1500),
    Profile("maxim", "Максим Волков", "Силовые тренировки",
            "Учит технике приседаний, тяг и жимов. Помогает освоить свободные веса и постепенно увеличивать нагрузку по индивидуальной программе.", "4.8", 1800),
    Profile("elena", "Елена Соколова", "Пилатес",
            "Ведёт пилатес на коврике с акцентом на дыхание, устойчивость корпуса и точность движений. Подходит тем, кто хочет начать с умеренной нагрузки.", "4.7", 1400),
    Profile("artem", "Артём Кузнецов", "Бег и выносливость",
            "Работает над техникой бега и темпом. Подбирает интервальные и спокойные тренировки для тех, кто готовится к первым 5 или 10 километрам.", "4.8", 1300),
    Profile("daria", "Дарья Лебедева", "Йога и мобильность",
            "Ведёт мягкие занятия йогой и упражнения на подвижность. Помогает освоить базовые позы, развить баланс и улучшить контроль движений.", "4.9", 1600),
)
BY_SLUG = {profile.slug: profile for profile in PROFILES}
BY_EMAIL = {profile.email: profile for profile in PROFILES}
DEFAULT_RATE = 1500


def rate_for(email):
    profile = BY_EMAIL.get(email)
    return profile.rate if profile else DEFAULT_RATE


def rubles(amount):
    return f"{amount:,}".replace(",", " ") + " ₽"


def initialize(db):
    db.executemany(
        """INSERT INTO accounts (name, email, role, salt, password_hash)
           VALUES (?, ?, 'coach', randomblob(16), randomblob(32)) ON CONFLICT(email) DO NOTHING""",
        [(profile.name, profile.email) for profile in PROFILES],
    )
