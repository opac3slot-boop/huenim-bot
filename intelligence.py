
import re
import sqlite3
import random

from pathlib import Path
from itertools import combinations
from datetime import datetime, timezone


BASE_DIR = Path(__file__).resolve().parent
DB_DEFAULT = BASE_DIR / "data" / "memory.db"

DEFAULT_BATCH_SIZE = 100
MAX_MESSAGE_LENGTH = 1000
MAX_ASSOCIATION_WORDS = 30

STOP_WORDS = {
    "а", "без", "более", "бы", "был", "была", "были", "было",
    "быть", "в", "вам", "вас", "весь", "во", "вот", "все",
    "всего", "всей", "всем", "всех", "вы", "где", "да", "даже",
    "для", "до", "его", "ее", "если", "есть", "ещё", "же",
    "за", "здесь", "и", "из", "или", "им", "их", "к", "как",
    "ко", "когда", "кто", "ли", "либо", "мне", "мог", "может",
    "мы", "на", "над", "надо", "наш", "не", "него", "нее",
    "нет", "ни", "них", "но", "ну", "о", "об", "один",
    "она", "они", "оно", "он", "от", "по", "под", "при",
    "про", "раз", "с", "сам", "свое", "свою", "себе",
    "себя", "так", "также", "там", "те", "тем", "то",
    "того", "тоже", "той", "только", "том", "ты", "у",
    "уже", "хотя", "чего", "чем", "что", "чтобы", "эта",
    "эти", "это", "я"
}


# =====================================================
# ПОДКЛЮЧЕНИЕ К БАЗЕ
# =====================================================

def _connect(db_name=DB_DEFAULT):
    db_path = Path(db_name)

    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    if not db_path.is_file():
        raise FileNotFoundError(
            f"База данных не найдена: {db_path}"
        )

    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def _now():
    return datetime.now(timezone.utc).isoformat()


def _ensure_source_table(conn):
    rows = conn.execute(
        "PRAGMA table_info(chat_memories)"
    ).fetchall()

    columns = {row[1] for row in rows}

    if not {"id", "chat_id", "text"}.issubset(columns):
        raise RuntimeError(
            "Таблица chat_memories отсутствует "
            "или имеет неожиданную структуру."
        )


# =====================================================
# СОЗДАНИЕ ТАБЛИЦ ИНТЕЛЛЕКТА
# =====================================================

def init_intelligence_database(db_name=DB_DEFAULT):
    conn = _connect(db_name)

    try:
        _ensure_source_table(conn)

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS intelligence_progress (
                chat_id INTEGER PRIMARY KEY,
                last_memory_id INTEGER NOT NULL DEFAULT 0,
                processed_count INTEGER NOT NULL DEFAULT 0,
                is_complete INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT,
                max_memory_id INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS intelligence_words (
                chat_id INTEGER NOT NULL,
                word TEXT NOT NULL,
                frequency INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (chat_id, word)
            );

            CREATE TABLE IF NOT EXISTS intelligence_phrases (
                chat_id INTEGER NOT NULL,
                phrase TEXT NOT NULL,
                frequency INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (chat_id, phrase)
            );

            CREATE TABLE IF NOT EXISTS intelligence_associations (
                chat_id INTEGER NOT NULL,
                word_a TEXT NOT NULL,
                word_b TEXT NOT NULL,
                frequency INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (chat_id, word_a, word_b)
            );

            CREATE TABLE IF NOT EXISTS intelligence_settings (
                chat_id INTEGER PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 0,
                activity INTEGER NOT NULL DEFAULT 10
            );

            CREATE TABLE IF NOT EXISTS intelligence_messages (
                chat_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                first_name TEXT,
                reply_to_message_id INTEGER,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (chat_id, message_id)
            );

            CREATE TABLE IF NOT EXISTS intelligence_generation (
                chat_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS
                idx_intelligence_words_frequency
            ON intelligence_words(chat_id, frequency);

            CREATE INDEX IF NOT EXISTS
                idx_intelligence_phrases_frequency
            ON intelligence_phrases(chat_id, frequency);

            CREATE INDEX IF NOT EXISTS
                idx_intelligence_associations_frequency
            ON intelligence_associations(chat_id, frequency);

            CREATE INDEX IF NOT EXISTS
                idx_intelligence_messages_time
            ON intelligence_messages(chat_id, created_at);
        """)

        # Совместимость с таблицей, созданной предыдущей версией.
        columns = {
            row[1]
            for row in conn.execute(
                "PRAGMA table_info(intelligence_progress)"
            ).fetchall()
        }

        if "max_memory_id" not in columns:
            conn.execute("""
                ALTER TABLE intelligence_progress
                ADD COLUMN max_memory_id INTEGER NOT NULL DEFAULT 0
            """)

        conn.commit()

    finally:
        conn.close()


# =====================================================
# ОБРАБОТКА ТЕКСТА
# =====================================================

def _extract_words(text):
    if not text:
        return []

    return re.findall(
        r"[а-яёa-z]{2,}",
        text.lower()
    )


def _learn_text(conn, chat_id, text):
    words = _extract_words(text)

    if len(words) < 2:
        return

    useful_words = [
        word for word in words
        if word not in STOP_WORDS
    ]

    for word in useful_words:
        conn.execute("""
            INSERT INTO intelligence_words
                (chat_id, word, frequency)
            VALUES (?, ?, 1)
            ON CONFLICT(chat_id, word)
            DO UPDATE SET frequency = frequency + 1
        """, (chat_id, word))

    for size in (2, 3):
        for index in range(len(words) - size + 1):
            phrase_words = words[index:index + size]

            useful_count = sum(
                word not in STOP_WORDS
                for word in phrase_words
            )

            if useful_count < 2:
                continue

            phrase = " ".join(phrase_words)

            conn.execute("""
                INSERT INTO intelligence_phrases
                    (chat_id, phrase, frequency)
                VALUES (?, ?, 1)
                ON CONFLICT(chat_id, phrase)
                DO UPDATE SET frequency = frequency + 1
            """, (chat_id, phrase))

    unique_words = sorted(set(useful_words))[
        :MAX_ASSOCIATION_WORDS
    ]

    for word_a, word_b in combinations(unique_words, 2):
        conn.execute("""
            INSERT INTO intelligence_associations
                (chat_id, word_a, word_b, frequency)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(chat_id, word_a, word_b)
            DO UPDATE SET frequency = frequency + 1
        """, (chat_id, word_a, word_b))


# =====================================================
# ИСТОРИЧЕСКОЕ ОБУЧЕНИЕ
# =====================================================

def start_historical_training(chat_id, db_name=DB_DEFAULT):
    init_intelligence_database(db_name)

    conn = _connect(db_name)

    try:
        max_id = conn.execute("""
            SELECT COALESCE(MAX(id), 0)
            FROM chat_memories
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()[0]

        conn.execute("""
            INSERT OR IGNORE INTO intelligence_progress
                (chat_id, last_memory_id, processed_count,
                 is_complete, updated_at, max_memory_id)
            VALUES (?, 0, 0, 0, ?, ?)
        """, (chat_id, _now(), max_id))

        # Если запись была создана старой версией модуля,
        # устанавливаем границу исторической выборки.
        conn.execute("""
            UPDATE intelligence_progress
            SET max_memory_id = ?
            WHERE chat_id = ?
              AND max_memory_id = 0
              AND last_memory_id = 0
              AND processed_count = 0
              AND is_complete = 0
        """, (max_id, chat_id))

        conn.commit()

    finally:
        conn.close()

    return get_training_status(chat_id, db_name)


def process_training_batch(
    chat_id,
    db_name=DB_DEFAULT,
    batch_size=DEFAULT_BATCH_SIZE
):
    if batch_size < 1:
        raise ValueError(
            "Размер порции должен быть больше нуля."
        )

    init_intelligence_database(db_name)
    conn = _connect(db_name)

    try:
        progress = conn.execute("""
            SELECT last_memory_id, is_complete, max_memory_id
            FROM intelligence_progress
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()

        if progress is None:
            conn.close()
            start_historical_training(chat_id, db_name)
            return process_training_batch(
                chat_id, db_name, batch_size
            )

        last_id, complete, max_id = progress

        if complete:
            return get_training_status(chat_id, db_name)

        rows = conn.execute("""
            SELECT id, text
            FROM chat_memories
            WHERE chat_id = ?
              AND id > ?
              AND id <= ?
            ORDER BY id
            LIMIT ?
        """, (
            chat_id,
            last_id,
            max_id,
            batch_size
        )).fetchall()

        if not rows:
            conn.execute("""
                UPDATE intelligence_progress
                SET is_complete = 1,
                    updated_at = ?
                WHERE chat_id = ?
            """, (_now(), chat_id))

            conn.commit()

        else:
            for memory_id, text in rows:
                _learn_text(conn, chat_id, text)

            conn.execute("""
                UPDATE intelligence_progress
                SET last_memory_id = ?,
                    processed_count = processed_count + ?,
                    is_complete = ?,
                    updated_at = ?
                WHERE chat_id = ?
            """, (
                rows[-1][0],
                len(rows),
                int(len(rows) < batch_size),
                _now(),
                chat_id
            ))

            conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return get_training_status(chat_id, db_name)


def get_training_status(chat_id, db_name=DB_DEFAULT):
    conn = _connect(db_name)

    try:
        progress = conn.execute("""
            SELECT last_memory_id, processed_count,
                   is_complete, updated_at, max_memory_id
            FROM intelligence_progress
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()

        if progress is None:
            return {
                "started": False,
                "processed": 0,
                "complete": False,
                "last_memory_id": 0,
                "max_memory_id": 0,
                "updated_at": None,
                "words": 0,
                "phrases": 0,
                "associations": 0
            }

        last_id, processed, complete, updated_at, max_id = progress

        words = conn.execute("""
            SELECT COUNT(*) FROM intelligence_words
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()[0]

        phrases = conn.execute("""
            SELECT COUNT(*) FROM intelligence_phrases
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()[0]

        associations = conn.execute("""
            SELECT COUNT(*) FROM intelligence_associations
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()[0]

        return {
            "started": True,
            "processed": processed,
            "complete": bool(complete),
            "last_memory_id": last_id,
            "max_memory_id": max_id,
            "updated_at": updated_at,
            "words": words,
            "phrases": phrases,
            "associations": associations
        }

    finally:
        conn.close()


def get_chats_for_training(db_name=DB_DEFAULT):
    init_intelligence_database(db_name)
    conn = _connect(db_name)

    try:
        chats = conn.execute("""
            SELECT DISTINCT chat_id
            FROM chat_memories
            ORDER BY chat_id
        """).fetchall()

        return [row[0] for row in chats]

    finally:
        conn.close()


# =====================================================
# ОБУЧЕНИЕ НА НОВЫХ СООБЩЕНИЯХ
# =====================================================

def learn_new_message(
    chat_id,
    message_id,
    user_id,
    text,
    username=None,
    first_name=None,
    reply_to_message_id=None,
    db_name=DB_DEFAULT
):
    """
    Запоминает новое сообщение независимо от того,
    включено ли использование интеллекта.
    """

    if not text:
        return False

    text = text.strip()[:MAX_MESSAGE_LENGTH]

    if not text:
        return False

    init_intelligence_database(db_name)
    conn = _connect(db_name)

    try:
        cursor = conn.execute("""
            INSERT OR IGNORE INTO intelligence_messages (
                chat_id, message_id, user_id,
                username, first_name,
                reply_to_message_id, text, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            chat_id,
            message_id,
            user_id,
            username,
            first_name,
            reply_to_message_id,
            text,
            _now()
        ))

        if cursor.rowcount == 0:
            return False

        _learn_text(conn, chat_id, text)
        conn.commit()
        return True

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# =====================================================
# НАСТРОЙКИ ИНТЕЛЛЕКТА
# =====================================================

def get_intelligence_settings(chat_id, db_name=DB_DEFAULT):
    init_intelligence_database(db_name)
    conn = _connect(db_name)

    try:
        row = conn.execute("""
            SELECT enabled, activity
            FROM intelligence_settings
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()

        if row is None:
            return {
                "enabled": False,
                "activity": 10
            }

        return {
            "enabled": bool(row[0]),
            "activity": row[1]
        }

    finally:
        conn.close()


def set_intelligence_enabled(
    chat_id,
    enabled,
    db_name=DB_DEFAULT
):
    init_intelligence_database(db_name)
    conn = _connect(db_name)

    try:
        conn.execute("""
            INSERT INTO intelligence_settings
                (chat_id, enabled, activity)
            VALUES (?, ?, 10)
            ON CONFLICT(chat_id)
            DO UPDATE SET enabled = excluded.enabled
        """, (chat_id, int(bool(enabled))))

        conn.commit()

    finally:
        conn.close()


def set_intelligence_activity(
    chat_id,
    percent,
    db_name=DB_DEFAULT
):
    if not 0 <= percent <= 100:
        raise ValueError(
            "Активность должна быть от 0 до 100."
        )

    init_intelligence_database(db_name)
    conn = _connect(db_name)

    try:
        conn.execute("""
            INSERT INTO intelligence_settings
                (chat_id, enabled, activity)
            VALUES (?, 0, ?)
            ON CONFLICT(chat_id)
            DO UPDATE SET activity = excluded.activity
        """, (chat_id, percent))

        conn.commit()

    finally:
        conn.close()


def is_intelligence_enabled(chat_id, db_name=DB_DEFAULT):
    return get_intelligence_settings(
        chat_id, db_name
    )["enabled"]


def should_start_conversation(
    chat_id,
    db_name=DB_DEFAULT
):
    """
    Проверяет вероятность самостоятельного вступления.
    Прямые ответы должны проверяться отдельно.
    """

    settings = get_intelligence_settings(
        chat_id, db_name
    )

    if not settings["enabled"]:
        return False

    activity = settings["activity"]

    if activity <= 0:
        return False

    return random.randint(1, 100) <= activity


# =====================================================
# ПОИСК ПОДХОДЯЩИХ ФРАЗ
# =====================================================

def find_relevant_phrases(
    chat_id,
    text,
    limit=5,
    db_name=DB_DEFAULT
):
    """
    Ищет фразы из накопленной памяти,
    связанные со словами текущего сообщения.

    Это поиск по ассоциациям, а не полноценное
    понимание смысла текста.
    """

    query_words = {
        word for word in _extract_words(text)
        if word not in STOP_WORDS
    }

    if not query_words:
        return []

    conn = _connect(db_name)

    try:
        rows = conn.execute("""
            SELECT phrase, frequency
            FROM intelligence_phrases
            WHERE chat_id = ?
            ORDER BY frequency DESC
            LIMIT 500
        """, (chat_id,)).fetchall()

        scored = []

        for phrase, frequency in rows:
            phrase_words = set(_extract_words(phrase))
            overlap = query_words.intersection(phrase_words)

            if not overlap:
                continue

            score = len(overlap) * 2 + min(frequency, 10) * 0.1

            scored.append((
                score,
                frequency,
                phrase
            ))

        scored.sort(
            key=lambda item: (item[0], item[1]),
            reverse=True
        )

        return [
            item[2]
            for item in scored[:limit]
        ]

    finally:
        conn.close()


# =====================================================
# ИСТОРИЯ ГЕНЕРАЦИИ И ЗАЩИТА ОТ ПОВТОРОВ
# =====================================================

def was_recently_generated(
    chat_id,
    text,
    minutes=60,
    db_name=DB_DEFAULT
):
    conn = _connect(db_name)

    try:
        row = conn.execute("""
            SELECT 1
            FROM intelligence_generation
            WHERE chat_id = ?
              AND text = ?
              AND created_at >= ?
            LIMIT 1
        """, (
            chat_id,
            text,
            datetime.fromtimestamp(
                datetime.now(timezone.utc).timestamp()
                - minutes * 60,
                timezone.utc
            ).isoformat()
        )).fetchone()

        return row is not None

    finally:
        conn.close()


def record_generation(
    chat_id,
    text,
    db_name=DB_DEFAULT
):
    if not text:
        return

    conn = _connect(db_name)

    try:
        conn.execute("""
            INSERT INTO intelligence_generation
                (chat_id, text, created_at)
            VALUES (?, ?, ?)
        """, (chat_id, text, _now()))

        # Оставляем только последние 200 записей на чат.
        conn.execute("""
            DELETE FROM intelligence_generation
            WHERE rowid IN (
                SELECT rowid
                FROM intelligence_generation
                WHERE chat_id = ?
                ORDER BY created_at DESC
                LIMIT -1 OFFSET 200
            )
        """, (chat_id,))

        conn.commit()

    finally:
        conn.close()
