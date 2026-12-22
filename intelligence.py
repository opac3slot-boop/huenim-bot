
import os
import re
import sqlite3
from pathlib import Path
from itertools import combinations
from datetime import datetime, timezone


BASE_DIR = Path(__file__).resolve().parent
DB_DEFAULT = BASE_DIR / "data" / "memory.db"

# За один запуск анализируем не больше 100 записей.
DEFAULT_BATCH_SIZE = 100

# Служебные слова не учитываем при подсчёте слов и связей.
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


def _connect(db_name=DB_DEFAULT):
    """
    Подключается только к уже существующей базе.
    Если файл базы не найден, новый пустой файл не создаётся.
    """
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


def _ensure_source_table(conn):
    """
    Проверяет структуру старой таблицы.
    Ничего в ней не создаёт и не изменяет.
    """
    rows = conn.execute(
        "PRAGMA table_info(chat_memories)"
    ).fetchall()

    columns = {row[1] for row in rows}

    required = {"id", "chat_id", "text"}

    if not required.issubset(columns):
        raise RuntimeError(
            "Таблица chat_memories отсутствует "
            "или имеет неожиданную структуру."
        )


def init_intelligence_database(db_name=DB_DEFAULT):
    """
    Создаёт только новые таблицы интеллекта.
    Старые таблицы и записи не изменяются.
    """
    conn = _connect(db_name)

    try:
        _ensure_source_table(conn)

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS intelligence_progress (
                chat_id INTEGER PRIMARY KEY,
                last_memory_id INTEGER NOT NULL DEFAULT 0,
                processed_count INTEGER NOT NULL DEFAULT 0,
                is_complete INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT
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

            CREATE INDEX IF NOT EXISTS
                idx_intelligence_words_frequency
            ON intelligence_words(chat_id, frequency);

            CREATE INDEX IF NOT EXISTS
                idx_intelligence_phrases_frequency
            ON intelligence_phrases(chat_id, frequency);

            CREATE INDEX IF NOT EXISTS
                idx_intelligence_associations_frequency
            ON intelligence_associations(chat_id, frequency);
        """)

        conn.commit()

    finally:
        conn.close()


def _extract_words(text):
    """
    Извлекает русские и английские слова.
    Приводит их к нижнему регистру.
    """
    if not text:
        return []

    words = re.findall(
        r"[а-яёa-z]{2,}",
        text.lower()
    )

    return words


def _learn_text(conn, chat_id, text):
    """
    Извлекает слова, устойчивые сочетания
    и связи между словами из одного сообщения.
    """
    words = _extract_words(text)

    # В старой памяти отдельные слова могли
    # сохраняться как самостоятельные записи.
    # Не учитываем такие записи, чтобы не завышать частоты.
    if len(words) < 2:
        return

    useful_words = [
        word for word in words
        if word not in STOP_WORDS
    ]

    # Считаем частоту слов.
    for word in useful_words:
        conn.execute("""
            INSERT INTO intelligence_words
                (chat_id, word, frequency)
            VALUES (?, ?, 1)
            ON CONFLICT(chat_id, word)
            DO UPDATE SET frequency = frequency + 1
        """, (chat_id, word))

    # Собираем соседние сочетания из двух и трёх слов.
    # Сочетания с одними служебными словами пропускаем.
    for size in (2, 3):
        for index in range(len(words) - size + 1):
            phrase_words = words[index:index + size]

            useful_count = sum(
                1 for word in phrase_words
                if word not in STOP_WORDS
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

    # Связи считаем между уникальными значимыми словами
    # внутри одного сообщения.
    unique_words = sorted(set(useful_words))[:30]

    for word_a, word_b in combinations(unique_words, 2):
        conn.execute("""
            INSERT INTO intelligence_associations
                (chat_id, word_a, word_b, frequency)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(chat_id, word_a, word_b)
            DO UPDATE SET frequency = frequency + 1
        """, (chat_id, word_a, word_b))


def start_historical_training(chat_id, db_name=DB_DEFAULT):
    """
    Подготавливает обучение на старой памяти.
    Уже накопленный прогресс не сбрасывает.
    """
    init_intelligence_database(db_name)

    conn = _connect(db_name)

    try:
        conn.execute("""
            INSERT OR IGNORE INTO intelligence_progress
                (chat_id, last_memory_id, processed_count,
                 is_complete, updated_at)
            VALUES (?, 0, 0, 0, ?)
        """, (
            chat_id,
            datetime.now(timezone.utc).isoformat()
        ))

        conn.commit()

    finally:
        conn.close()

    return get_training_status(chat_id, db_name)


def process_training_batch(
    chat_id,
    db_name=DB_DEFAULT,
    batch_size=DEFAULT_BATCH_SIZE
):
    """
    Обрабатывает одну порцию старой памяти.
    Повторно обработанные записи не учитываются.
    """
    if batch_size < 1:
        raise ValueError("Размер порции должен быть больше нуля.")

    init_intelligence_database(db_name)

    conn = _connect(db_name)

    try:
        progress = conn.execute("""
            SELECT last_memory_id, is_complete
            FROM intelligence_progress
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()

        if progress is None:
            conn.execute("""
                INSERT INTO intelligence_progress
                    (chat_id, last_memory_id, processed_count,
                     is_complete, updated_at)
                VALUES (?, 0, 0, 0, ?)
            """, (
                chat_id,
                datetime.now(timezone.utc).isoformat()
            ))
            last_id = 0
        else:
            last_id, is_complete = progress

            if is_complete:
                return get_training_status(
                    chat_id, db_name
                )

        rows = conn.execute("""
            SELECT id, text
            FROM chat_memories
            WHERE chat_id = ?
              AND id > ?
            ORDER BY id
            LIMIT ?
        """, (
            chat_id,
            last_id,
            batch_size
        )).fetchall()

        if not rows:
            conn.execute("""
                UPDATE intelligence_progress
                SET is_complete = 1,
                    updated_at = ?
                WHERE chat_id = ?
            """, (
                datetime.now(timezone.utc).isoformat(),
                chat_id
            ))

            conn.commit()

            return get_training_status(
                chat_id, db_name
            )

        for memory_id, text in rows:
            _learn_text(conn, chat_id, text)

        new_last_id = rows[-1][0]

        # Если получено меньше записей, чем размер порции,
        # значит на данный момент старая память закончилась.
        is_complete = int(len(rows) < batch_size)

        conn.execute("""
            UPDATE intelligence_progress
            SET last_memory_id = ?,
                processed_count = processed_count + ?,
                is_complete = ?,
                updated_at = ?
            WHERE chat_id = ?
        """, (
            new_last_id,
            len(rows),
            is_complete,
            datetime.now(timezone.utc).isoformat(),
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
    """
    Возвращает состояние исторического обучения
    и количество собранных данных.
    """
    conn = _connect(db_name)

    try:
        progress = conn.execute("""
            SELECT last_memory_id, processed_count,
                   is_complete, updated_at
            FROM intelligence_progress
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()

        if progress is None:
            return {
                "started": False,
                "processed": 0,
                "complete": False,
                "last_memory_id": 0,
                "updated_at": None,
                "words": 0,
                "phrases": 0,
                "associations": 0
            }

        last_id, processed, complete, updated_at = progress

        words = conn.execute("""
            SELECT COUNT(*)
            FROM intelligence_words
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()[0]

        phrases = conn.execute("""
            SELECT COUNT(*)
            FROM intelligence_phrases
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()[0]

        associations = conn.execute("""
            SELECT COUNT(*)
            FROM intelligence_associations
            WHERE chat_id = ?
        """, (chat_id,)).fetchone()[0]

        return {
            "started": True,
            "processed": processed,
            "complete": bool(complete),
            "last_memory_id": last_id,
            "updated_at": updated_at,
            "words": words,
            "phrases": phrases,
            "associations": associations
        }

    finally:
        conn.close()
