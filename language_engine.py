
import re
import random
import sqlite3

from pathlib import Path
from collections import defaultdict, Counter


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = BASE_DIR / "data" / "memory.db"

NGRAM_SIZE = 3
MAX_WORDS = 22
MIN_WORDS = 4
MAX_MESSAGES = 50000
ATTEMPTS = 100

STOP_WORDS = {
    "а", "без", "бы", "был", "была", "были", "было",
    "быть", "в", "во", "вот", "вы", "где", "да",
    "даже", "для", "до", "его", "ее", "её", "если",
    "есть", "же", "за", "и", "из", "или", "им", "их",
    "к", "как", "когда", "кто", "ли", "мне", "мы",
    "на", "над", "надо", "наш", "не", "него", "нее",
    "неё", "нет", "ни", "них", "но", "ну", "о", "об",
    "он", "она", "они", "оно", "от", "по", "под",
    "при", "про", "с", "сам", "себе", "себя", "так",
    "также", "там", "то", "того", "тоже", "только",
    "ты", "у", "уже", "хотя", "чего", "чем", "что",
    "чтобы", "эта", "эти", "это", "я"
}

WORD_RE = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)


def tokenize(text):
    return WORD_RE.findall((text or "").lower())


def get_keywords(text):
    return {
        word for word in tokenize(text)
        if len(word) >= 3 and word not in STOP_WORDS
    }


def split_sentences(text):
    parts = re.split(r"(?<=[.!?…])\s+", (text or "").strip())

    return [
        part.strip()
        for part in parts
        if len(tokenize(part)) >= MIN_WORDS
    ]


def open_database(db_path=DEFAULT_DB):
    path = Path(db_path).resolve()

    if not path.is_file():
        raise FileNotFoundError("Файл базы данных не найден")

    connection = sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )

    connection.execute("PRAGMA query_only = ON")

    return connection


def load_messages(connection, chat_id):
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }

    messages = {}

    if "chat_memories" in tables:
        rows = connection.execute("""
            SELECT id, text
            FROM chat_memories
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (chat_id, MAX_MESSAGES)).fetchall()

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
        """, (chat_id, MAX_MESSAGES)).fetchall()

        for message_id, text in rows:
            if text:
                messages[("new", message_id)] = text

    return list(messages.values())


class LanguageEngine:

    def __init__(self, messages):
        self.transitions = defaultdict(Counter)
        self.sentences = []
        self.starts = []

        self.train(messages)

    def train(self, messages):
        for message in messages:
            for sentence in split_sentences(message):
                words = tokenize(sentence)

                if len(words) < MIN_WORDS:
                    continue

                self.sentences.append({
                    "text": sentence,
                    "words": words,
                    "keywords": get_keywords(sentence)
                })

                # Запоминаем все возможные начала цепочек,
                # а не только первые слова предложения.
                for i in range(len(words) - NGRAM_SIZE):
                    chain = tuple(words[i:i + NGRAM_SIZE])
                    next_word = words[i + NGRAM_SIZE]

                    self.transitions[chain][next_word] += 1

                    if i == 0:
                        self.starts.append(chain)

    def choose_start(self, context_keywords):
        candidates = []

        for chain in self.transitions:
            overlap = len(
                set(chain).intersection(context_keywords)
            )

            if overlap:
                candidates.append((overlap, chain))

        if not candidates:
            return None

        best_score = max(score for score, _ in candidates)

        best = [
            chain for score, chain in candidates
            if score == best_score
        ]

        return list(random.choice(best))

    def generate_chain(self, start):
        words = list(start)

        for _ in range(MAX_WORDS - len(words)):
            key = tuple(words[-NGRAM_SIZE:])
            options = self.transitions.get(key)

            if not options:
                break

            candidates = [
                (word, count)
                for word, count in options.items()
                if word not in words[-4:]
            ]

            if not candidates:
                break

            next_word = random.choices(
                [word for word, _ in candidates],
                weights=[count ** 0.7 for _, count in candidates],
                k=1
            )[0]

            words.append(next_word)

            if len(words) >= 7 and random.random() < 0.12:
                break

        return words

    def score(self, words, context_keywords):
        if len(words) < MIN_WORDS:
            return -1

        unique_ratio = len(set(words)) / len(words)

        if unique_ratio < 0.65:
            return -1

        keywords = {
            word for word in words
            if word not in STOP_WORDS and len(word) >= 3
        }

        if len(keywords) < 2:
            return -1

        overlap = len(keywords.intersection(context_keywords))

        if overlap == 0:
            return -1

        score = overlap * 4

        if 6 <= len(words) <= 16:
            score += 2

        score += unique_ratio

        return score

    def format_text(self, words):
        text = " ".join(words)

        if not text:
            return None

        text = text[0].upper() + text[1:]

        if text[-1] not in ".!?":
            text += "."

        return text

    def generate(self, context):
        context_keywords = get_keywords(context)

        if not context_keywords:
            return None

        candidates = []

        for _ in range(ATTEMPTS):
            start = self.choose_start(context_keywords)

            if not start:
                break

            words = self.generate_chain(start)

            score = self.score(words, context_keywords)

            if score < 0:
                continue

            text = self.format_text(words)

            if not text:
                continue

            normalized = text.lower().strip()

            # Не выдаём целиком уже существующие предложения.
            if any(
                item["text"].lower().strip() == normalized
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

        best = [
            text for score, text in candidates
            if score >= best_score - 1
        ]

        return random.choice(best)


def generate_reply(context, chat_id, db_path=DEFAULT_DB):
    if isinstance(context, (list, tuple)):
        context = "\n".join(str(item) for item in context if item)

    if not context:
        return None

    connection = open_database(db_path)

    try:
        messages = load_messages(connection, chat_id)
    finally:
        connection.close()

    if not messages:
        return None

    engine = LanguageEngine(messages)

    return engine.generate(context)
