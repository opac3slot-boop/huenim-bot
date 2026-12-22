import asyncio
import os
import random
import re
import sqlite3

from datetime import datetime, timedelta, timezone

from aiogram import Bot, Dispatcher
from aiogram.types import Message, FSInputFile

from demotivator import (
    init_demotivator_database,
    archive_photo,
    get_demotivator_chance,
    set_demotivator_chance,
    create_demotivator,
    get_photo_archive_stats,
    register_demotivator_message,
    discard_pending_demotivator,
    delete_demotivator_source,
)


# =========================
# НАСТРОЙКИ
# =========================

HUENIM_CHANCE = 0.25
MEMORY_CHANCE = 0.07

CATCHPHRASE_CHANCE = 0.02
GESTURE_CHANCE = 0.02

DB_NAME = os.path.join("data", "memory.db")
DDM_CHAT_ID = -1003946713217
MAX_MEMORY_LENGTH = 300

# Московское время: UTC+3
MOSCOW_TIME = timezone(timedelta(hours=3))


# =========================
# ХУЕНИМЫ
# =========================

SPECIAL_WORDS = {
    "пылесос": "хуесос",
    "крокодил": "хуедил",
    "самокат": "хуекат",
    "бутерброд": "хуерброд",
    "бегемот": "хуемот",
    "мандарин": "хуерин",
    "паровоз": "хуевоз",
}

VOWELS = "аеёиоуыэюя"

VOWEL_MAP = {
    "а": "я",
    "о": "ё",
    "у": "ю",
    "ы": "и",
    "э": "е",
}


def make_huenim(word: str) -> str:
    original = word
    lower_word = word.lower()

    if lower_word in SPECIAL_WORDS:
        result = SPECIAL_WORDS[lower_word]
    else:
        first_vowel_idx = -1

        for i, char in enumerate(lower_word):
            if char in VOWELS:
                first_vowel_idx = i
                break

        if first_vowel_idx == -1:
            result = "ху" + lower_word
        else:
            first_vowel = lower_word[first_vowel_idx]
            mapped_vowel = VOWEL_MAP.get(first_vowel, first_vowel)

            result = (
                "ху"
                + mapped_vowel
                + lower_word[first_vowel_idx + 1:]
            )

    if original.isupper() and len(original) > 1:
        return result.upper()

    if original[0].isupper():
        return result.capitalize()

    return result


# =========================
# МУЖСКИЕ ОСКОРБЛЕНИЯ
# =========================

MALE_INSULTS = [
    r"хуесос(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"хуеплет(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"хуеглот(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"хуил(?:а|ы|е|у|ой|ами|ах)?",
    r"пиздобол(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"мудак(?:а|у|ом|е|и|ов|ам|ами|ах)?",
    r"мудил(?:а|ы|е|у|ой|ами|ах)?",
    r"мудозвон(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"еблан(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"ебанат(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"ебанут(?:ый|ого|ому|ым|ом|ые|ых|ыми)",
    r"ебнут(?:ый|ого|ому|ым|ом|ые|ых|ыми)",
    r"долбоеб(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"уебок(?:а|у|ом|е|и|ов|ам|ами|ах)?",
    r"урод(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"уебище(?:м|а|й|и)?",
    r"ублюдок(?:а|у|ом|е|и|ов|ам|ами|ах)?",
    r"упиздок(?:а|у|ом|е|и|ов|ам|ами|ах)?",
    r"гандон(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"гондон(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"говноед(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"говнюк(?:а|у|ом|е|и|ов|ам|ами|ах)?",
    r"глуп(?:ый|ого|ому|ым|ом|ые|ых|ыми)",
    r"идиот(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"дурак(?:а|у|ом|е|и|ов|ам|ами|ах)?",
    r"дебил(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"дибил(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"ебач(?:а|у|ем|е|и|ей|ам|ами|ах)?",
    r"кретин(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"кончен(?:ный|ый|ного|ого|ному|ому|ным|ым|ном|ом|ные|ых|ыми)",
    r"придурок(?:а|у|ом|е|и|ов|ам|ами|ах)?",
    r"болван(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"туп(?:ой|ого|ому|ым|ом|ые|ых|ыми)",
    r"недоумок(?:а|у|ом|е|и|ов|ам|ами|ах)?",
    r"бестолоч(?:ь|и|ью|ей|ам|ами|ах)",
    r"бездар(?:ь|я|ю|ем|и|ей|ям|ями|ях)",
    r"мерзав(?:ец|ца|цу|цем|цы|цев|цам|цами|цах)",
    r"подлец(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"негодяй(?:я|ю|ем|и|ев|ям|ями|ях)?",
    r"подонок(?:а|у|ом|е|и|ов|ам|ами|ах)?",
    r"олух(?:а|у|ом|е|и|ов|ам|ами|ах)?",
    r"балбес(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
    r"раздолбай(?:я|ю|ем|и|ев|ям|ями|ях)?",
    r"оболтус(?:а|у|ом|е|ы|ов|ам|ами|ах)?",
]


# =========================
# ЖЕНСКИЕ ОСКОРБЛЕНИЯ
# =========================

FEMALE_INSULTS = [
    r"сучк(?:а|и|е|у|ой|ам|ами|ах)",
    r"твар(?:ь|и|ью|ей|ям|ями|ях)",
    r"ебанашк(?:а|и|е|у|ой|ам|ами|ах)",
    r"ебанут(?:ая|ой|ую|ые|ых|ыми)",
    r"ебнут(?:ая|ой|ую|ые|ых|ыми)",
    r"ебланк(?:а|и|е|у|ой|ам|ами|ах)",
    r"долбоебк(?:а|и|е|у|ой|ам|ами|ах)",
    r"ебачих(?:а|и|е|у|ой|ам|ами|ах)",
    r"кончен(?:ная|ая|ной|ой|ную|ую|ные|ых|ыми)",
    r"мраз(?:ь|и|ью|ей|ям|ями|ях)",
    r"паскуд(?:а|ы|е|у|ой|ам|ами|ах)",
    r"стерв(?:а|ы|е|у|ой|ам|ами|ах)",
    r"дур(?:а|ы|е|у|ой|ам|ами|ах)",
    r"идиотк(?:а|и|е|у|ой|ам|ами|ах)",
    r"дебилк(?:а|и|е|у|ой|ам|ами|ах)",
    r"дибилк(?:а|и|е|у|ой|ам|ами|ах)",
    r"туп(?:ая|ой|ую|ые|ых|ыми)",
    r"негодяйк(?:а|и|е|у|ой|ам|ами|ах)",
    r"овц(?:а|ы|е|у|ой|ам|ами|ах)",
    r"коз(?:а|ы|е|у|ой|ам|ами|ах)",
]


def compile_insults(patterns):
    return [
        re.compile(
            r"(?<!\w)(?:" + pattern + r")(?!\w)",
            re.IGNORECASE
        )
        for pattern in patterns
    ]


MALE_PATTERNS = compile_insults(MALE_INSULTS)
FEMALE_PATTERNS = compile_insults(FEMALE_INSULTS)


def normalized_text(text: str) -> str:
    return text.lower().replace("ё", "е")


def get_all_insults(text: str):
    text = normalized_text(text)
    found = set()

    for pattern in MALE_PATTERNS + FEMALE_PATTERNS:
        for match in pattern.finditer(text):
            found.add((match.start(), match.end()))

    return sorted(found)


def find_insult(text):
    text = normalized_text(text)
    matches = []

    for pattern in MALE_PATTERNS:
        match = pattern.search(text)

        if match:
            matches.append((match.start(), "папаша твой"))

    for pattern in FEMALE_PATTERNS:
        match = pattern.search(text)

        if match:
            matches.append((match.start(), "мамка твоя"))

    if not matches:
        return None

    matches.sort(key=lambda item: item[0])

    return matches[0][1]


# =========================
# БАЗА ДАННЫХ
# =========================

def init_database():
    os.makedirs(os.path.dirname(DB_NAME), exist_ok=True)

    with sqlite3.connect(DB_NAME) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL UNIQUE
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS daily_insults (
                day TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                first_name TEXT,
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (day, user_id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS chat_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                UNIQUE (chat_id, text)
            )
        """)

        connection.execute(
            """
            INSERT OR IGNORE INTO chat_memories (chat_id, text)
            SELECT ?, text FROM memories
            """,
            (DDM_CHAT_ID,)
        )

        connection.execute("""
            CREATE TABLE IF NOT EXISTS bot_mutes (
                chat_id INTEGER PRIMARY KEY,
                muted_until REAL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS huenim_settings (
                chat_id INTEGER PRIMARY KEY,
                chance INTEGER NOT NULL CHECK (chance >= 0 AND chance <= 100)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS memory_messages (
                chat_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                PRIMARY KEY (chat_id, message_id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS arrow_games (
                chat_id INTEGER PRIMARY KEY,
                initiator_id INTEGER NOT NULL,
                prompt_message_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                confirm_message_id INTEGER
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS arrow_members (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                first_name TEXT,
                team INTEGER NOT NULL CHECK (team IN (1, 2)),
                PRIMARY KEY (chat_id, user_id)
            )
        """)


# =========================
# ПАМЯТЬ БОТА
# =========================

def remember_exact_text(text, chat_id):
    if not text:
        return

    with sqlite3.connect(DB_NAME) as connection:
        connection.execute(
            "INSERT OR IGNORE INTO chat_memories (chat_id, text) VALUES (?, ?)",
            (chat_id, text)
        )


def remember_text(text, chat_id):
    if not text or len(text) > MAX_MEMORY_LENGTH:
        return

    with sqlite3.connect(DB_NAME) as connection:
        connection.execute(
            "INSERT OR IGNORE INTO chat_memories (chat_id, text) VALUES (?, ?)",
            (chat_id, text)
        )

        words = re.findall(
            r"[А-Яа-яЁёA-Za-z0-9]+(?:[-'][А-Яа-яЁёA-Za-z0-9]+)*",
            text
        )

        for word in words:
            if len(word) >= 2:
                connection.execute(
                    "INSERT OR IGNORE INTO chat_memories (chat_id, text) VALUES (?, ?)",
                    (chat_id, word)
                )


def get_random_memory(chat_id):
    with sqlite3.connect(DB_NAME) as connection:
        result = connection.execute(
            "SELECT text FROM chat_memories WHERE chat_id = ? ORDER BY RANDOM() LIMIT 1",
            (chat_id,)
        ).fetchone()

    return result[0] if result else None


def get_chat_memory_count(chat_id):
    with sqlite3.connect(DB_NAME) as connection:
        result = connection.execute(
            "SELECT COUNT(*) FROM chat_memories WHERE chat_id = ?",
            (chat_id,)
        ).fetchone()

    return result[0]


def forget_memory(text, chat_id):
    if not text:
        return False

    with sqlite3.connect(DB_NAME) as connection:
        cursor = connection.execute(
            "DELETE FROM chat_memories WHERE chat_id = ? AND text = ?",
            (chat_id, text)
        )
        return cursor.rowcount > 0


def remember_memory_message(chat_id, message_id, text):
    with sqlite3.connect(DB_NAME) as connection:
        connection.execute(
            "INSERT OR REPLACE INTO memory_messages (chat_id, message_id, text) VALUES (?, ?, ?)",
            (chat_id, message_id, text)
        )


def get_memory_message(chat_id, message_id):
    with sqlite3.connect(DB_NAME) as connection:
        row = connection.execute(
            "SELECT text FROM memory_messages WHERE chat_id = ? AND message_id = ?",
            (chat_id, message_id)
        ).fetchone()
    return row[0] if row else None


def delete_memory_message(chat_id, message_id):
    with sqlite3.connect(DB_NAME) as connection:
        connection.execute(
            "DELETE FROM memory_messages WHERE chat_id = ? AND message_id = ?",
            (chat_id, message_id)
        )


def get_huenim_chance(chat_id):
    with sqlite3.connect(DB_NAME) as connection:
        row = connection.execute(
            "SELECT chance FROM huenim_settings WHERE chat_id = ?",
            (chat_id,)
        ).fetchone()
    return (row[0] / 100) if row else HUENIM_CHANCE


def set_huenim_chance(chat_id, percent):
    with sqlite3.connect(DB_NAME) as connection:
        connection.execute(
            """
            INSERT INTO huenim_settings (chat_id, chance) VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET chance = excluded.chance
            """,
            (chat_id, percent)
        )


# =========================
# СТАТИСТИКА ОСКОРБЛЕНИЙ
# =========================

def get_today():
    return datetime.now(MOSCOW_TIME).date().isoformat()


def count_user_insults(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return

    if not message.from_user or message.from_user.is_bot:
        return

    text = message.text or message.caption or ""

    if not text:
        return

    insults = get_all_insults(text)
    amount = len(insults)

    if amount == 0:
        return

    user = message.from_user
    today = get_today()

    with sqlite3.connect(DB_NAME) as connection:
        connection.execute("""
            INSERT INTO daily_insults (
                day, user_id, username, first_name, count
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(day, user_id)
            DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                count = daily_insults.count + excluded.count
        """, (
            today,
            user.id,
            user.username,
            user.first_name,
            amount
        ))


def make_user_mention(user_id, username, first_name):
    if username:
        return f"@{username}"

    return first_name or "пользователь"


def insult_word_form(count):
    if 11 <= count % 100 <= 14:
        return "оскорблений"

    last_digit = count % 10

    if last_digit == 1:
        return "оскорбление"

    if 2 <= last_digit <= 4:
        return "оскорбления"

    return "оскорблений"


def get_daily_leader():
    today = get_today()

    with sqlite3.connect(DB_NAME) as connection:
        rows = connection.execute("""
            SELECT user_id, username, first_name, count
            FROM daily_insults
            WHERE day = ?
            ORDER BY count DESC
        """, (today,)).fetchall()

    if not rows:
        return None

    highest_count = rows[0][3]

    leaders = [
        row for row in rows
        if row[3] == highest_count
    ]

    return random.choice(leaders)


def get_ranking(today_only=False):
    with sqlite3.connect(DB_NAME) as connection:
        if today_only:
            rows = connection.execute("""
                SELECT
                    user_id,
                    MAX(username),
                    MAX(first_name),
                    SUM(count)
                FROM daily_insults
                WHERE day = ?
                GROUP BY user_id
                ORDER BY SUM(count) DESC, user_id
            """, (get_today(),)).fetchall()
        else:
            rows = connection.execute("""
                SELECT
                    user_id,
                    MAX(username),
                    MAX(first_name),
                    SUM(count)
                FROM daily_insults
                GROUP BY user_id
                ORDER BY SUM(count) DESC, user_id
            """).fetchall()

    return rows


def format_ranking(rows, title):
    if not rows:
        if title == "рейтинг забияк дня":
            return "сегодня никто не распизделся"
        return "пока никто не распизделся"

    lines = [title, ""]

    previous_count = None
    current_rank = 0

    for index, row in enumerate(rows, start=1):
        user_id, username, first_name, count = row

        if count != previous_count:
            current_rank = index
            previous_count = count

        mention = make_user_mention(
            user_id,
            username,
            first_name
        )

        word_form = insult_word_form(count)

        lines.append(
            f"{current_rank}. {mention} — "
            f"{count} {word_form}"
        )

    return "\n".join(lines)


# =========================
# МУТ
# =========================

def set_mute(chat_id, duration_seconds=None):
    muted_until = None

    if duration_seconds is not None:
        muted_until = (
            datetime.now(timezone.utc).timestamp()
            + duration_seconds
        )

    with sqlite3.connect(DB_NAME) as connection:
        connection.execute("""
            INSERT INTO bot_mutes (chat_id, muted_until)
            VALUES (?, ?)
            ON CONFLICT(chat_id)
            DO UPDATE SET muted_until = excluded.muted_until
        """, (chat_id, muted_until))


def remove_mute(chat_id):
    with sqlite3.connect(DB_NAME) as connection:
        connection.execute(
            "DELETE FROM bot_mutes WHERE chat_id = ?",
            (chat_id,)
        )


def is_muted(chat_id):
    with sqlite3.connect(DB_NAME) as connection:
        row = connection.execute("""
            SELECT muted_until
            FROM bot_mutes
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()

        if row is None:
            return False

        muted_until = row[0]

        if muted_until is None:
            return True

        now = datetime.now(timezone.utc).timestamp()

        if now < muted_until:
            return True

        connection.execute(
            "DELETE FROM bot_mutes WHERE chat_id = ?",
            (chat_id,)
        )

        return False


# =========================
# КОМАНДЫ
# =========================

PIIZDYUK_PATTERN = re.compile(
    r"(?<!\w)п(?:и|е)здюк(?!\w)",
    re.IGNORECASE
)

ADVICE_PATTERN = re.compile(
    r"(?<!\w)п(?:и|е)здюк\s+(?:дай\s+совет|че\s+делать)(?!\w)",
    re.IGNORECASE
)

DAILY_LEADER_PATTERN = re.compile(
    r"(?<!\w)п(?:и|е)здюк\s+кто\s+распизделся(?!\w)",
    re.IGNORECASE
)

RANKING_DAY_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+рейтинг\s+забияк\s+дня\s*[.!?]*\s*$",
    re.IGNORECASE
)

RANKING_ALL_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+рейтинг\s+забияк\s*[.!?]*\s*$",
    re.IGNORECASE
)

SAY_PATTERN = re.compile(
    r"(?<!\w)п(?:и|е)здюк\s+скажи(?:\s+|$)(.*)",
    re.IGNORECASE | re.DOTALL
)

SHCHELBAN_PATTERN = re.compile(
    r"(?<!\w)щелбан(?!\w)",
    re.IGNORECASE
)

MUTE_COMMAND_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+помолчи"
    r"(?:\s+(\d+)\s*"
    r"(секунд(?:у|ы|а)?|сек|с|"
    r"минут(?:у|ы|а)?|мин|"
    r"час(?:а|ов)?|ч|"
    r"день|дня|дней|д|"
    r"недел(?:ю|и|я|ь)|нед))?"
    r"\s*[.!?]*\s*$",
    re.IGNORECASE
)

UNMUTE_COMMAND_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+вернись\s*[.!?]*\s*$",
    re.IGNORECASE
)

HUENIM_CHANCE_COMMAND_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+хуеним(?:\s+([+-]?\d+))?\s*[.!?]*\s*$",
    re.IGNORECASE
)

FORGET_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+забудь\s*[.!?]*\s*$",
    re.IGNORECASE
)

REMEMBER_REPLY_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+запомни\s*[.!?]*\s*$",
    re.IGNORECASE
)

RECALL_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+вспомни\s*[.!?]*\s*$",
    re.IGNORECASE
)

FIGHT_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+драка\s*[.!?]*\s*$",
    re.IGNORECASE
)

ARROW_START_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+стрелка\s*[.!?]*\s*$",
    re.IGNORECASE
)

ARROW_FINISH_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+закончить\s+набор\s*[.!?]*\s*$",
    re.IGNORECASE
)

# Команды демотиватора:
# пиздюк демотиватор
# пиздюк демотиватор шанс
# пиздюк демотиватор 5
# пиздюк демотиватор 0

DEMOTIVATOR_COMMAND_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+демотиватор"
    r"(?:\s+([+-]?\d+|шанс))?"
    r"\s*[.!?]*\s*$",
    re.IGNORECASE
)

# Команда проверки архива фотографий:
# пиздюк архив фото

PHOTO_ARCHIVE_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+архив\s+фото\s*[.!?]*\s*$",
    re.IGNORECASE
)

# Удаление исходного фото демотиватора:
# пиздюк удали фото
# Команда должна быть отправлена ответом на демотиватор бота.

DELETE_PHOTO_PATTERN = re.compile(
    r"^\s*п(?:и|е)здюк\s+удали\s+фото\s*[.!?]*\s*$",
    re.IGNORECASE
)


def parse_mute_duration(amount, unit):
    amount = int(amount)
    unit = unit.lower()

    if amount <= 0:
        return None

    if unit.startswith(("сек", "с")):
        multiplier = 1
    elif unit.startswith(("мин", "м")):
        multiplier = 60
    elif unit.startswith(("час", "ч")):
        multiplier = 60 * 60
    elif unit.startswith(("д",)):
        multiplier = 24 * 60 * 60
    elif unit.startswith(("нед",)):
        multiplier = 7 * 24 * 60 * 60
    else:
        return None

    return amount * multiplier


# =========================
# СЛУЧАЙНЫЕ ОТВЕТЫ
# =========================

PIIZDYUK_RESPONSES = [
    "чего",
    "а?",
    "че",
    "че надо",
    "кто звал",
    "че звали",
    "ты мне?",
    "че опять",
    "чуть что сразу пиздюк",
    "я занят",
    "сам пиздюк",
    "да иду я",
    "да иду блять",
    "да тут я",
    "я тут",
    "ну?",
]

ADVICE_RESPONSES = [
    "обоссы",
    "въеби",
    "дай по ебалу",
    "съебись",
    "забей хуй",
    "шли нахуй",
    "иди поспи",
    "дай пизды",
    "не еби мозги",
    "хз",
    "не позорься",
    "поплачь",
    "отпизди",
    "нахуй оно тебе надо",
    "да забей",
]

SHCHELBAN_RESPONSES = [
    "ай блять",
    "да за что",
    "че за хуйня",
    "щас получишь",
    "руки не распускай",
    "я это запомнил",
    "ало нахуй",
]

CATCHPHRASES = [
    "ДИНАСТИЯЯЯЯЯЯЯ",
    "сиксевен",
    "СИКСЕВЕН",
    "я тебя могну",
]

GESTURES = [
    "пиздюк обнял",
    "пиздюк отвесил щелбан",
]


# =========================
# ЩЕЛБАН: ПОИСК ПОЛУЧАТЕЛЯ
# =========================

def get_mentioned_username(text):
    match = re.search(
        r"(?<!\w)@([A-Za-z0-9_]{5,32})",
        text
    )

    if match:
        return match.group(1)

    return None


def get_reply_target(message: Message):
    replied = message.reply_to_message

    if not replied or not replied.from_user:
        return None

    return replied.from_user


# =========================
# СТРЕЛКА
# =========================

def get_arrow_game(chat_id):
    with sqlite3.connect(DB_NAME) as connection:
        row = connection.execute(
            "SELECT initiator_id, prompt_message_id, status, confirm_message_id FROM arrow_games WHERE chat_id = ?",
            (chat_id,)
        ).fetchone()
    return row


def start_arrow_game(chat_id, initiator_id, prompt_message_id):
    with sqlite3.connect(DB_NAME) as connection:
        connection.execute("DELETE FROM arrow_members WHERE chat_id = ?", (chat_id,))
        connection.execute(
            """INSERT OR REPLACE INTO arrow_games
               (chat_id, initiator_id, prompt_message_id, status, confirm_message_id)
               VALUES (?, ?, ?, 'registering', NULL)""",
            (chat_id, initiator_id, prompt_message_id)
        )


def add_arrow_member(chat_id, user, team):
    with sqlite3.connect(DB_NAME) as connection:
        connection.execute(
            """INSERT INTO arrow_members (chat_id, user_id, username, first_name, team)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(chat_id, user_id) DO UPDATE SET
               username = excluded.username, first_name = excluded.first_name, team = excluded.team""",
            (chat_id, user.id, user.username, user.first_name, team)
        )


def get_arrow_teams(chat_id):
    with sqlite3.connect(DB_NAME) as connection:
        rows = connection.execute(
            "SELECT user_id, username, first_name, team FROM arrow_members WHERE chat_id = ? ORDER BY team, first_name",
            (chat_id,)
        ).fetchall()
    return ([r for r in rows if r[3] == 1], [r for r in rows if r[3] == 2])


def set_arrow_confirmation(chat_id, message_id):
    with sqlite3.connect(DB_NAME) as connection:
        connection.execute(
            "UPDATE arrow_games SET status = 'confirming', confirm_message_id = ? WHERE chat_id = ?",
            (message_id, chat_id)
        )


def finish_arrow_game(chat_id):
    with sqlite3.connect(DB_NAME) as connection:
        connection.execute("DELETE FROM arrow_members WHERE chat_id = ?", (chat_id,))
        connection.execute("DELETE FROM arrow_games WHERE chat_id = ?", (chat_id,))


def format_arrow_team(team):
    return ", ".join(
        make_user_mention(user_id, username, first_name)
        for user_id, username, first_name, _ in team
    ) or "никого"


# =========================
# ДЕМОТИВАТОРЫ
# =========================

async def send_demotivator(message: Message, automatic=False):
    """
    Создаёт и отправляет демотиватор.
    После успешной отправки связывает сообщение Telegram
    с исходной фотографией в архиве.

    При автоматическом запуске отсутствие фото или памяти
    не сопровождается сообщением об ошибке.
    """

    path = None

    try:
        path, error = create_demotivator(
            message.chat.id,
            DB_NAME
        )

        if error or not path:
            if not automatic:
                await message.reply(
                    f"не получилось сделать демотиватор: {error or 'неизвестная ошибка'}"
                )
            return

        photo = FSInputFile(path)

        # Сохраняем именно отправленное сообщение бота.
        sent = await message.answer_photo(photo)

        # Привязываем его к исходной фотографии.
        registered = register_demotivator_message(
            message.chat.id,
            sent.message_id,
            path,
            DB_NAME
        )

        if not registered:
            print(
                f"Не удалось сохранить связь демотиватора "
                f"с исходным фото: чат {message.chat.id}, "
                f"сообщение {sent.message_id}"
            )

    except Exception as error:
        print(
            f"Ошибка создания демотиватора в чате "
            f"{message.chat.id}: {error}"
        )

        if not automatic:
            await message.reply(
                "не получилось создать демотиватор. "
                "Подробности ошибки записаны в журнал бота."
            )

    finally:
        # Если отправка не удалась или связь не была создана,
        # удаляем только временную запись для этого файла.
        if path:
            try:
                discard_pending_demotivator(path, DB_NAME)
            except Exception as error:
                print(
                    f"Ошибка очистки временной связи демотиватора: {error}"
                )

            if os.path.isfile(path):
                try:
                    os.remove(path)
                except OSError:
                    pass


# =========================
# ЗАПУСК БОТА
# =========================

async def main():
    token = os.getenv("BOT_TOKEN")

    if not token:
        raise RuntimeError("BOT_TOKEN не задан")

    init_database()

    # Создаём дополнительные таблицы демотиваторов.
    # Существующие таблицы и записи не удаляются.
    init_demotivator_database(DB_NAME)

    bot = Bot(token=token)
    dp = Dispatcher()

    bot_user = await bot.get_me()
    bot_user_id = bot_user.id

    @dp.message()
    async def handle_message(message: Message):
        if not message.from_user:
            return

        if message.from_user.is_bot:
            return

        # =====================================
        # АРХИВ ФОТОГРАФИЙ
        # Сохраняем до остальных обработчиков,
        # чтобы ранние return не мешали архивированию.
        # =====================================

        if message.photo:
            try:
                await archive_photo(message, bot, DB_NAME)
            except Exception as error:
                print(
                    f"Ошибка сохранения фотографии "
                    f"в чате {message.chat.id}: {error}"
                )

        original_text = (
            message.text or message.caption or ""
        ).strip()

        # =====================================
        # УДАЛЕНИЕ ИСХОДНОГО ФОТО ДЕМОТИВАТОРА
        # Команда отправляется ответом на демотиватор.
        # =====================================

        if DELETE_PHOTO_PATTERN.fullmatch(original_text):
            replied = message.reply_to_message

            if (
                not replied
                or not replied.from_user
                or replied.from_user.id != bot_user_id
                or not replied.photo
            ):
                await message.reply(
                    "ответь командой на демотиватор, который отправил я. "
                    "Исходное фото можно удалить только таким способом."
                )
                return

            result = delete_demotivator_source(
                message.chat.id,
                replied.message_id,
                DB_NAME
            )

            if result == "deleted":
                await message.reply(
                    "исходное фото удалено из архива. "
                    "Сам демотиватор остался в чате."
                )

            elif result == "not_found":
                await message.reply(
                    "не нашёл связь с исходным фото. "
                    "Возможно, этот демотиватор был создан до обновления. "
                    "Ничего не удалил."
                )

            elif result == "missing_file":
                await message.reply(
                    "файл исходного фото уже отсутствует в архиве. "
                    "Запись в базе не удалял."
                )

            elif result == "unsafe_path":
                await message.reply(
                    "не удалось безопасно определить расположение фото. "
                    "Ничего не удалил."
                )

            elif result == "shared_path":
                await message.reply(
                    "этот файл используется другой записью архива. "
                    "Чтобы не затронуть другие данные, ничего не удалил."
                )

            else:
                await message.reply(
                    "не получилось безопасно удалить исходное фото. "
                    "Ничего больше не изменял."
                )

            return

        # =====================================
        # АВТОМАТИЧЕСКИЙ ДЕМОТИВАТОР
        # Вероятность отдельно для каждого чата.
        # По умолчанию — 1%.
        # =====================================

        if message.chat.type in ("group", "supergroup"):
            is_demotivator_command = bool(
                DEMOTIVATOR_COMMAND_PATTERN.fullmatch(original_text)
            )

            is_delete_photo_command = bool(
                DELETE_PHOTO_PATTERN.fullmatch(original_text)
            )

            if (
                not is_demotivator_command
                and not is_delete_photo_command
                and not is_muted(message.chat.id)
                and random.random() < (
                    get_demotivator_chance(message.chat.id) / 100
                )
            ):
                await send_demotivator(message, automatic=True)

        # =====================================
        # ВРЕМЕННАЯ ДИАГНОСТИКА ПАМЯТИ
        # =====================================

        if re.fullmatch(
            r"п(?:и|е)здюк проверка памяти[.!?]*",
            original_text,
            re.IGNORECASE
        ):
            memory_count = get_chat_memory_count(message.chat.id)
            await message.reply(
                f"ID этого чата: {message.chat.id}\n"
                f"Воспоминаний в этом чате: {memory_count}"
            )
            return

        # =====================================
        # КОМАНДЫ ПАМЯТИ И НАСТРОЕК
        # =====================================

        huenim_match = HUENIM_CHANCE_COMMAND_PATTERN.fullmatch(original_text)

        if huenim_match:
            value = huenim_match.group(1)

            if value is None:
                percent = round(
                    get_huenim_chance(message.chat.id) * 100
                )
                await message.reply(
                    f"сейчас вероятность хуенимов — {percent}%"
                )
            else:
                percent = int(value)

                if not 0 <= percent <= 100:
                    await message.reply(
                        "процент должен быть от 0 до 100"
                    )
                else:
                    set_huenim_chance(message.chat.id, percent)
                    await message.reply(
                        f"вероятность хуенимов теперь {percent}%"
                    )

            return

        # =====================================
        # ПРОВЕРКА АРХИВА ФОТОГРАФИЙ
        # =====================================

        if PHOTO_ARCHIVE_PATTERN.fullmatch(original_text):
            try:
                total, found, missing = get_photo_archive_stats(
                    message.chat.id,
                    DB_NAME
                )

                if missing == 0:
                    status = "Архив в порядке."
                else:
                    status = "ВНИМАНИЕ: часть архива отсутствует!"

                await message.reply(
                    "АРХИВ ФОТОГРАФИЙ\n\n"
                    f"Всего записей в базе: {total}\n"
                    f"Файлов на диске: {found}\n"
                    f"Отсутствуют файлы: {missing}\n\n"
                    f"{status}"
                )

            except Exception as error:
                print(
                    f"Ошибка проверки архива фотографий "
                    f"в чате {message.chat.id}: {error}"
                )

                await message.reply(
                    "не получилось проверить архив фотографий. "
                    "Подробности ошибки записаны в журнале бота."
                )

            return

        # =====================================
        # КОМАНДЫ ДЕМОТИВАТОРА
        # =====================================

        demotivator_match = DEMOTIVATOR_COMMAND_PATTERN.fullmatch(
            original_text
        )

        if demotivator_match:
            value = demotivator_match.group(1)

            if value is None:
                # Ручное создание демотиватора.
                await send_demotivator(message, automatic=False)
                return

            if value.lower() == "шанс":
                percent = get_demotivator_chance(message.chat.id)

                await message.reply(
                    f"сейчас вероятность демотиватора — {percent}%"
                )
                return

            percent = int(value)

            if not 0 <= percent <= 100:
                await message.reply(
                    "процент должен быть от 0 до 100"
                )
                return

            set_demotivator_chance(
                message.chat.id,
                percent,
                DB_NAME
            )

            if percent == 0:
                await message.reply(
                    "автоматические демотиваторы отключены"
                )
            else:
                await message.reply(
                    f"вероятность демотиватора теперь {percent}%"
                )

            return

        # =====================================
        # ЗАБЫТЬ ВОСПОМИНАНИЕ
        # =====================================

        if FORGET_PATTERN.fullmatch(original_text):
            replied = message.reply_to_message

            if (
                not replied
                or not replied.from_user
                or replied.from_user.id != bot_user_id
            ):
                return

            remembered_text = get_memory_message(
                message.chat.id,
                replied.message_id
            )

            if remembered_text is None:
                return

            if forget_memory(remembered_text, message.chat.id):
                await message.reply("ладно, забыл")
            else:
                await message.reply("я такого не помню")

            delete_memory_message(
                message.chat.id,
                replied.message_id
            )
            return

        # =====================================
        # ЗАПОМНИТЬ СООБЩЕНИЕ
        # =====================================

        if REMEMBER_REPLY_PATTERN.fullmatch(original_text):
            replied = message.reply_to_message

            if (
                not replied
                or not replied.from_user
                or replied.from_user.is_bot
            ):
                await message.reply(
                    "ответь на сообщение участника, которое нужно запомнить"
                )
                return

            remembered_text = (
                replied.text or replied.caption or ""
            ).strip()

            if not remembered_text:
                await message.reply(
                    "в этом сообщении нет текста"
                )
                return

            remember_exact_text(
                remembered_text,
                message.chat.id
            )

            await message.reply("запомнил")
            return

        # =====================================
        # ВСПОМНИТЬ
        # =====================================

        if RECALL_PATTERN.fullmatch(original_text):
            memory = get_random_memory(message.chat.id)

            if memory:
                sent = await message.answer(memory)

                remember_memory_message(
                    message.chat.id,
                    sent.message_id,
                    memory
                )
            else:
                await message.reply(
                    "пока нечего вспоминать"
                )

            return

        # =====================================
        # 1. СЧЁТ ОСКОРБЛЕНИЙ
        # Работает даже во время мута.
        # =====================================

        count_user_insults(message)

        # =====================================
        # ДРАКА
        # =====================================

        if FIGHT_PATTERN.fullmatch(original_text):
            target = get_reply_target(message)

            if target is None:
                return

            if target.id == bot_user_id:
                opponent = "пиздюк"
            else:
                opponent = make_user_mention(
                    target.id,
                    target.username,
                    target.first_name
                )

            challenger = make_user_mention(
                message.from_user.id,
                message.from_user.username,
                message.from_user.first_name
            )

            winner = random.choice([
                "challenger",
                "opponent"
            ])

            if winner == "challenger":
                result = challenger
            else:
                result = opponent

            await message.reply(
                f"ДРАКА! {challenger} против {opponent}.\n"
                f"ПОБЕДИТЕЛЬ — {result}!"
            )
            return

        # =====================================
        # СТРЕЛКА: НАЧАЛО И РЕГИСТРАЦИЯ
        # =====================================

        if ARROW_START_PATTERN.fullmatch(original_text):
            if message.chat.type not in ("group", "supergroup"):
                await message.reply(
                    "стрелки устраиваем только в группе"
                )
                return

            existing_game = get_arrow_game(message.chat.id)

            if existing_game:
                await message.reply(
                    "стрелка уже собирается"
                )
                return

            sent = await message.reply(
                "СТРЕЛКА\n\n"
                "чтобы вступить, отправьте цифру 1 или 2 ответом на это сообщение.\n\n"
                "1 — первая команда.\n\n"
                "2 — вторая команда."
            )

            start_arrow_game(
                message.chat.id,
                message.from_user.id,
                sent.message_id
            )
            return

        game = get_arrow_game(message.chat.id)

        if game:
            (
                initiator_id,
                prompt_message_id,
                status,
                confirm_message_id
            ) = game

            if status == "registering":
                if (
                    message.reply_to_message
                    and message.reply_to_message.from_user
                    and message.reply_to_message.from_user.id == bot_user_id
                    and message.reply_to_message.message_id == prompt_message_id
                    and original_text in ("1", "2")
                ):
                    team = int(original_text)

                    add_arrow_member(
                        message.chat.id,
                        message.from_user,
                        team
                    )

                    await message.reply(
                        f"ты в команде {team}"
                    )
                    return

                if ARROW_FINISH_PATTERN.fullmatch(original_text):
                    if message.from_user.id != initiator_id:
                        return

                    team1, team2 = get_arrow_teams(
                        message.chat.id
                    )

                    if len(team1) < 2 or len(team2) < 2:
                        await message.reply(
                            "в каждой команде должно быть хотя бы два человека"
                        )
                        return

                    summary = (
                        f"команда 1: {format_arrow_team(team1)}\n\n"
                        f"команда 2: {format_arrow_team(team2)}\n\n"
                        "начинаем?"
                    )

                    sent = await message.reply(summary)

                    set_arrow_confirmation(
                        message.chat.id,
                        sent.message_id
                    )
                    return

            elif status == "confirming":
                if (
                    message.from_user.id == initiator_id
                    and message.reply_to_message
                    and message.reply_to_message.from_user
                    and message.reply_to_message.from_user.id == bot_user_id
                    and message.reply_to_message.message_id == confirm_message_id
                ):
                    answer = original_text.casefold().strip(
                        " .!?\t\n"
                    )

                    if answer in ("да", "д", "yes", "y"):
                        team1, team2 = get_arrow_teams(
                            message.chat.id
                        )

                        winning_team = random.choice([1, 2])

                        await message.reply(
                            f"ПОБЕДИЛА КОМАНДА {winning_team}!\n\n"
                            f"команда {3 - winning_team}, отсосите."
                        )

                        finish_arrow_game(message.chat.id)

                    elif answer in ("нет", "н", "no", "n"):
                        await message.reply(
                            "стрелка отменяется"
                        )

                        finish_arrow_game(message.chat.id)

                    return

        # =====================================
        # 2. КОМАНДА «ПОМОЛЧИ»
        # =====================================

        if message.chat.type in ("group", "supergroup"):
            mute_match = MUTE_COMMAND_PATTERN.fullmatch(
                original_text
            )

            if mute_match:
                amount, unit = mute_match.groups()

                if amount is None:
                    await message.reply("молчу")
                    set_mute(message.chat.id)
                else:
                    duration = parse_mute_duration(
                        amount,
                        unit
                    )

                    if duration is None:
                        await message.reply(
                            "не понял время мута"
                        )
                        return

                    await message.reply("молчу")
                    set_mute(
                        message.chat.id,
                        duration
                    )

                return

        # =====================================
        # 3. КОМАНДА «ВЕРНИСЬ»
        # Работает даже во время мута.
        # =====================================

        if message.chat.type in ("group", "supergroup"):
            if UNMUTE_COMMAND_PATTERN.fullmatch(original_text):
                await message.reply("я вернулся")
                remove_mute(message.chat.id)
                return

        # =====================================
        # 4. РЕЙТИНГ ЗА ДЕНЬ
        # =====================================

        if RANKING_DAY_PATTERN.fullmatch(original_text):
            rows = get_ranking(today_only=True)

            await message.reply(
                format_ranking(
                    rows,
                    "рейтинг забияк дня"
                )
            )
            return

        # =====================================
        # 5. РЕЙТИНГ ЗА ВСЁ ВРЕМЯ
        # =====================================

        if RANKING_ALL_PATTERN.fullmatch(original_text):
            rows = get_ranking(today_only=False)

            await message.reply(
                format_ranking(
                    rows,
                    "рейтинг забияк за всё время"
                )
            )
            return

        # =====================================
        # 6. «КТО РАСПИЗДЕЛСЯ»
        # =====================================

        if DAILY_LEADER_PATTERN.search(original_text):
            leader = get_daily_leader()

            if leader is None:
                await message.reply(
                    "сегодня никто не распизделся"
                )
                return

            user_id, username, first_name, count = leader

            mention = make_user_mention(
                user_id,
                username,
                first_name
            )

            word_form = insult_word_form(count)

            await message.reply(
                f"сегодня {mention} дохуя пиздит "
                f"({count} {word_form})"
            )
            return

        # =====================================
        # 7. ЕСЛИ БОТ В МУТЕ — БОЛЬШЕ НЕ РЕАГИРУЕТ
        # =====================================

        if message.chat.type in ("group", "supergroup"):
            if is_muted(message.chat.id):
                return

        # =====================================
        # 8. «ПИЗДЮК СКАЖИ ...»
        # =====================================

        say_match = SAY_PATTERN.search(original_text)

        if say_match:
            phrase = say_match.group(1).strip()

            if phrase:
                remember_exact_text(
                    phrase,
                    message.chat.id
                )

                await message.reply(phrase)

            return

        # =====================================
        # 9. «ПИЗДЮК ДАЙ СОВЕТ» / «ЧЕ ДЕЛАТЬ»
        # =====================================

        if ADVICE_PATTERN.search(original_text):
            await message.reply(
                random.choice(ADVICE_RESPONSES)
            )
            return

        # =====================================
        # 10. ЩЕЛБАН
        # =====================================

        if SHCHELBAN_PATTERN.search(original_text):
            target = get_reply_target(message)

            if target and target.id == bot_user_id:
                await message.reply(
                    random.choice(SHCHELBAN_RESPONSES)
                )
                return

            if target:
                mention = make_user_mention(
                    target.id,
                    target.username,
                    target.first_name
                )

                await message.answer(
                    f"пиздюк отвесил щелбан {mention}"
                )
                return

            username = get_mentioned_username(
                original_text
            )

            if username:
                await message.answer(
                    f"пиздюк отвесил щелбан @{username}"
                )

            return

        # =====================================
        # 11. ОБЫЧНЫЙ ТРИГГЕР «ПИЗДЮК» / «ПЕЗДЮК»
        # =====================================

        if PIIZDYUK_PATTERN.search(original_text):
            remember_text(
                original_text,
                message.chat.id
            )

            await message.reply(
                random.choice(PIIZDYUK_RESPONSES)
            )
            return

        # =====================================
        # 12. ОСТАЛЬНЫЕ ОСКОРБЛЕНИЯ
        # =====================================

        insult_response = find_insult(original_text)

        if insult_response:
            remember_text(
                original_text,
                message.chat.id
            )

            await message.reply(insult_response)
            return

        # =====================================
        # 13. СЛУЧАЙНЫЕ СОБЫТИЯ В ГРУППЕ
        # =====================================

        if message.chat.type in ("group", "supergroup"):

            if random.random() < CATCHPHRASE_CHANCE:
                await message.answer(
                    random.choice(CATCHPHRASES)
                )
                return

            if random.random() < GESTURE_CHANCE:
                gesture = random.choice(GESTURES)

                await message.reply(
                    f"<b>{gesture}</b>",
                    parse_mode="HTML"
                )
                return

        # =====================================
        # 14. ПАМЯТЬ — ОБЫЧНЫМ СООБЩЕНИЕМ
        # =====================================

        if original_text:
            memory = get_random_memory(
                message.chat.id
            )

            remember_text(
                original_text,
                message.chat.id
            )

            if memory and random.random() < MEMORY_CHANCE:
                sent = await message.answer(memory)

                remember_memory_message(
                    message.chat.id,
                    sent.message_id,
                    memory
                )
                return

        # =====================================
        # 15. ХУЕНИМЫ — ОТВЕТОМ
        # =====================================

        if not original_text:
            return

        clean_text = re.sub(
            r"^[^\wА-Яа-яЁё]+|[^\wА-Яа-яЁё]+$",
            "",
            original_text
        )

        if not re.fullmatch(
            r"[А-Яа-яЁё]+(-[А-Яа-яЁё]+)*",
            clean_text
        ):
            return

        if len(clean_text) < 4:
            return

        if random.random() >= get_huenim_chance(
            message.chat.id
        ):
            return

        response = make_huenim(clean_text)

        if response.lower() != clean_text.lower():
            await message.reply(response)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
