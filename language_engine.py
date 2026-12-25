
import argparse
import re
import random
import sqlite3

from pathlib import Path
from collections import defaultdict, Counter


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = BASE_DIR / "data" / "memory.db"

# Размер цепочки слов, используемой для предсказания продолжения.
NGRAM_SIZE = 3

# Минимальное количество совпадений с контекстом.
MIN_CONTEXT_MATCHES = 1

# Максимальное количество предложений для обучения.
MAX_SENTENCES = 50000

# Максимальная длина создаваемого ответа.
MAX_WORDS = 24

# Минимальная длина ответа.
MIN_WORDS = 4

STOP_WORDS = {
    "а", "без", "бы", "был", "была", "были", "было",
    "быть", "в", "во", "вот", "все", "всё", "вы",
    "где", "да", "даже", "для", "до", "его", "ее",
    "её", "если", "есть", "же", "за", "здесь", "и",
    "из", "или", "им", "их", "к", "как", "когда",
    "кто", "ли", "либо", "мне", "мы", "на", "над",
    "надо", "наш", "не", "него", "нее", "неё", "нет",
    "ни", "них", "но", "ну", "о", "об", "он", "она",
    "они", "оно", "от", "по", "под", "при", "про",
    "раз", "с", "сам", "свое", "своё", "свою", "себе",
    "себя", "так", "также", "там", "те", "тем", "то",
    "того", "тоже", "той", "только", "том", "ты", "у",
    "уже", "хотя", "чего", "чем", "что", "чтобы",
    "эта", "эти", "это", "я"
}

WORD_RE = re.compile(r"[а-яёa-z0-9]+|[.!?…,:;]", re.IGNORECASE)


def tokenize(text):
    """Разбивает текст на слова и знаки препинания."""

    if not text:
        return []

    return WORD_RE.findall(text.lower())


def split_sentences(text):
    """Разделяет сообщение на отдельные предложения."""

    if not text:
        return []

    parts = re.split(r"(?<=[.!?…])\s+", text.strip())

    return [
        part.strip()
        for part in parts
        if len(tokenize(part)) >= MIN_WORDS
    ]


def useful_words(text):
    """Извлекает значимые слова для определения темы."""

    return {
        word
        for word in tokenize(text)
        if word not in STOP_WORDS
        and word not in {".", "!", "?", "…", ",", ":", ";"}
        and len(word) >= 3
    }


def open_database(db_path):
    """
    Открывает SQLite исключительно для чтения.
    Изменения базы через это соединение невозможны.
    """

    path = Path(db_path).resolve()

    if not path.is_file():
        raise FileNotFoundError(
            f"База данных не найдена: {path}"
        )

    connection = sqlite3.connect(
        f"{path.as_uri()}?mode=ro",
        uri=True,
        timeout=15
    )

    connection.execute("PRAGMA query_only = ON")

    return connection


def load_messages(connection, chat_id):
    """
    Загружает сообщения из двух существующих таблиц.
    Ничего не записывает в базу.
    """

    messages = {}

    tables = {
        row[0]
        for row in connection.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
        """).fetchall()
    }

    if "chat_memories" in tables:
        rows = connection.execute("""
            SELECT id, text
            FROM chat_memories
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (chat_id, MAX_SENTENCES)).fetchall()

        for message_id, text in rows:
            if text:
                messages[("old", message_id)] = text

    if "intelligence_messages" in tables:
        rows = connection.execute("""
            SELECT message_id, text
            FROM intelligence_messages
            WHERE chat_id = ?
            ORDER BY created_at DESC
            LIMIT ?
        """, (chat_id, MAX_SENTENCES)).fetchall()

        for message_id, text in rows:
            if text:
                messages[("new", message_id)] = text

    return list(messages.values())


class LanguageEngine:
    """
    Статистический языковой движок.

    Обучается на сообщениях чата и пытается строить
    новые последовательности слов на основе контекста.
    """

    def __init__(self, messages):
        self.messages = messages

        self.transitions = defaultdict(Counter)
        self.starts = []
        self.sentences = []

        self._train()

    def _train(self):
        for message in self.messages:
            for sentence in split_sentences(message):
                tokens = tokenize(sentence)

                words = [
                    token for token in tokens
                    if token not in {
                        ".", "!", "?", "…", ",", ":", ";"
                    }
                ]

                if len(words) < MIN_WORDS:
                    continue

                self.sentences.append({
                    "text": sentence,
                    "words": words,
                    "useful": useful_words(sentence)
                })

                if len(words) >= NGRAM_SIZE:
                    self.starts.append(words[:NGRAM_SIZE])

                for index in range(len(words) - NGRAM_SIZE):
                    key = tuple(
                        words[index:index + NGRAM_SIZE]
                    )

                    next_word = words[index + NGRAM_SIZE]

                    self.transitions[key][next_word] += 1

    def _context_score(self, sentence, context_words):
        sentence_words = sentence["useful"]

        if not context_words:
            return 0

        overlap = sentence_words.intersection(context_words)

        if not overlap:
            return 0

        return len(overlap) / max(
            1,
            len(context_words)
        )

    def _select_start(self, context_words):
        candidates = []

        for start in self.starts:
            start_words = set(start)

            overlap = len(
                start_words.intersection(context_words)
            )

            if overlap:
                candidates.append((
                    overlap,
                    start
                ))

        if not candidates:
            return None

        best_score = max(
            item[0] for item in candidates
        )

        best = [
            item[1]
            for item in candidates
            if item[0] == best_score
        ]

        return list(random.choice(best))

    def _generate_chain(self, start):
        words = list(start)

        for _ in range(MAX_WORDS - len(words)):
            key = tuple(words[-NGRAM_SIZE:])

            options = self.transitions.get(key)

            if not options:
                break

            candidates = list(options.items())

            # Частые продолжения получают больший шанс,
            # но редкие варианты тоже могут появляться.
            next_word = random.choices(
                [item[0] for item in candidates],
                weights=[
                    item[1] ** 0.7
                    for item in candidates
                ],
                k=1
            )[0]

            if next_word in words[-4:]:
                # Не допускаем бесконечного повторения
                # одного и того же короткого фрагмента.
                alternatives = [
                    item for item in candidates
                    if item[0] not in words[-4:]
                ]

                if not alternatives:
                    break

                next_word = random.choice(
                    alternatives
                )[0]

            words.append(next_word)

            if len(words) >= MIN_WORDS:
                if random.random() < 0.12:
                    break

        if len(words) < MIN_WORDS:
            return None

        return words

    def _format(self, words):
        text = " ".join(words).strip()

        if not text:
            return ""

        text = text[0].upper() + text[1:]

        if text[-1] not in ".!?":
            text += "."

        return text

    def _score_candidate(self, text, context_words):
        words = tokenize(text)

        content = {
            word for word in words
            if word not in STOP_WORDS
            and word not in {".", "!", "?", "…", ",", ":", ";"}
        }

        if len(words) < MIN_WORDS:
            return -100

        if len(content) < 2:
            return -100

        if len(set(words)) < len(words) * 0.45:
            return -100

        overlap = len(content.intersection(context_words))

        if context_words and overlap < MIN_CONTEXT_MATCHES:
            return -100

        score = overlap * 3

        # Предпочитаем предложения умеренной длины.
        if 6 <= len(words) <= 18:
            score += 2

        # Штраф за чрезмерное количество повторов.
        score -= (len(words) - len(set(words))) * 2

        return score

    def generate(self, context, attempts=40):
        """
        Создаёт несколько вариантов и выбирает лучший.

        Возвращает None, если подходящий вариант
        не удалось получить.
        """

        context_words = useful_words(context)

        if not context_words:
            return None

        candidates = []

        for _ in range(attempts):
            start = self._select_start(context_words)

            if not start:
                break

            generated = self._generate_chain(start)

            if not generated:
                continue

            text = self._format(generated)

            score = self._score_candidate(
                text,
                context_words
            )

            if score < 0:
                continue

            # Не выдаём целиком уже существующее предложение.
            normalized = text.casefold().strip()

            if any(
                item["text"].casefold().strip() == normalized
                for item in self.sentences
            ):
                continue

            candidates.append((score, text))

        if not candidates:
            return None

        candidates.sort(
            key=lambda item: item[0],
            reverse=True
        )

        best_score = candidates[0][0]

        best_candidates = [
            text
            for score, text in candidates
            if score >= best_score - 1
        ]

        return random.choice(best_candidates)


def generate_reply(context, chat_id, db_path=DEFAULT_DB):
    """
    Основная функция для будущего подключения к боту.

    context — несколько последних сообщений.
    chat_id — ID группового чата.
    """

    if isinstance(context, (list, tuple)):
        context = "\n".join(
            str(item)
            for item in context
            if item
        )

    if not context:
        return None

    connection = open_database(db_path)

    try:
        messages = load_messages(
            connection,
            chat_id
        )
    finally:
        connection.close()

    if not messages:
        return None

    engine = LanguageEngine(messages)

    return engine.generate(context)


def main():
    parser = argparse.ArgumentParser(
        description="Тест языкового движка Пиздюка"
    )

    parser.add_argument(
        "--chat-id",
        type=int,
        required=True
    )

    parser.add_argument(
        "--db",
        default=str(DEFAULT_DB)
    )

    parser.add_argument(
        "--context",
        required=True
    )

    args = parser.parse_args()

    print("Загружаю сообщения...")

    connection = open_database(args.db)

    try:
        messages = load_messages(
            connection,
            args.chat_id
        )
    finally:
        connection.close()

    print(f"Загружено сообщений: {len(messages)}")

    engine = LanguageEngine(messages)

    print(
        f"Изучено предложений: {len(engine.sentences)}"
    )

    print("\nКонтекст:")
    print(args.context)

    print("\nГенерация вариантов:")

    for number in range(1, 6):
        result = engine.generate(args.context)

        print(
            f"{number}. {result or 'Подходящий ответ не найден'}"
        )


if __name__ == "__main__":
    main()
