import hashlib
import os
import random
import sqlite3
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


DB_DEFAULT = os.path.join("data", "memory.db")
IMAGE_DIR = Path("data") / "chat_images"
OUTPUT_DIR = Path("data") / "demotivators"

DEFAULT_CHANCE = 1


def init_demotivator_database(db_name=DB_DEFAULT):
    """Добавляет новые таблицы, не затрагивая старую память."""
    Path(db_name).parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(db_name) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS demotivator_settings (
                chat_id INTEGER PRIMARY KEY,
                chance INTEGER NOT NULL DEFAULT 1
                CHECK (chance >= 0 AND chance <= 100)
            )
        """)

        con.execute("""
            CREATE TABLE IF NOT EXISTS chat_images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                file_unique_id TEXT NOT NULL,
                file_id TEXT NOT NULL,
                local_path TEXT NOT NULL,
                added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(chat_id, file_unique_id)
            )
        """)


def get_demotivator_chance(chat_id, db_name=DB_DEFAULT):
    with sqlite3.connect(db_name) as con:
        row = con.execute(
            "SELECT chance FROM demotivator_settings WHERE chat_id = ?",
            (chat_id,)
        ).fetchone()

    return row[0] if row else DEFAULT_CHANCE


def set_demotivator_chance(chat_id, percent, db_name=DB_DEFAULT):
    percent = int(percent)

    if not 0 <= percent <= 100:
        raise ValueError("Процент должен быть от 0 до 100")

    with sqlite3.connect(db_name) as con:
        con.execute("""
            INSERT INTO demotivator_settings (chat_id, chance)
            VALUES (?, ?)
            ON CONFLICT(chat_id)
            DO UPDATE SET chance = excluded.chance
        """, (chat_id, percent))


async def archive_photo(message, bot, db_name=DB_DEFAULT):
    """Сохраняет фотографию в отдельную папку конкретного чата."""
    if not message.photo:
        return False

    photo = message.photo[-1]
    chat_id = message.chat.id

    chat_dir = IMAGE_DIR / str(chat_id)
    chat_dir.mkdir(parents=True, exist_ok=True)

    digest = hashlib.sha256(
        photo.file_unique_id.encode("utf-8")
    ).hexdigest()

    destination = chat_dir / f"{digest}.jpg"

    with sqlite3.connect(db_name) as con:
        exists = con.execute(
            """
            SELECT 1 FROM chat_images
            WHERE chat_id = ? AND file_unique_id = ?
            """,
            (chat_id, photo.file_unique_id)
        ).fetchone()

    if exists and destination.exists():
        return False

    file_info = await bot.get_file(photo.file_id)

    await bot.download_file(
        file_info.file_path,
        destination=destination
    )

    with sqlite3.connect(db_name) as con:
        con.execute("""
            INSERT OR IGNORE INTO chat_images
                (chat_id, file_unique_id, file_id, local_path)
            VALUES (?, ?, ?, ?)
        """, (
            chat_id,
            photo.file_unique_id,
            photo.file_id,
            str(destination)
        ))

    return True


def load_font(size, bold=False):
    if bold:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ]

    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)

    return ImageFont.load_default()


def wrap_text(draw, text, font, max_width):
    words = str(text).split()

    if not words:
        return [""]

    lines = []
    current = words[0]

    for word in words[1:]:
        candidate = current + " " + word

        if draw.textbbox((0, 0), candidate, font=font)[2] <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word

    lines.append(current)
    return lines


def create_demotivator(chat_id, db_name=DB_DEFAULT):
    """
    Выбирает фотографию и две разные фразы
    исключительно из памяти текущего чата.
    """

    with sqlite3.connect(db_name) as con:
        memories = [
            row[0]
            for row in con.execute("""
                SELECT text
                FROM chat_memories
                WHERE chat_id = ?
                  AND length(text) >= 8
                  AND instr(trim(text), ' ') > 0
            """, (chat_id,)).fetchall()
        ]

        photos = [
            row[0]
            for row in con.execute("""
                SELECT local_path
                FROM chat_images
                WHERE chat_id = ?
            """, (chat_id,)).fetchall()
        ]

    photos = [
        path for path in photos
        if path and os.path.isfile(path)
    ]

    memories = list(dict.fromkeys(memories))

    if not photos:
        return None, "в архиве этого чата пока нет фотографий"

    if len(memories) < 2:
        return None, "нужно хотя бы две разные фразы в памяти этого чата"

    photo_path = random.choice(photos)
    title, subtitle = random.sample(memories, 2)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    width = 1200
    side = 75
    top = 65
    image_gap = 35
    text_gap = 25
    bottom = 65

    max_text_width = width - 2 * side

    with Image.open(photo_path) as source:
        source = source.convert("RGB")

        available_width = width - 2 * side

        proportional_height = round(
            source.height * available_width / source.width
        )

        resized = source.resize(
            (available_width, proportional_height),
            Image.Resampling.LANCZOS
        )

        # Вертикальное сжатие на 12%, без обрезки.
        compressed_height = max(
            1,
            round(proportional_height * 0.88)
        )

        photo = resized.resize(
            (available_width, compressed_height),
            Image.Resampling.LANCZOS
        )

    title_font = load_font(48, bold=True)
    subtitle_font = load_font(30)

    scratch = Image.new("RGB", (width, 100), "black")
    scratch_draw = ImageDraw.Draw(scratch)

    title_lines = wrap_text(
        scratch_draw, title, title_font, max_text_width
    )

    subtitle_lines = wrap_text(
        scratch_draw, subtitle, subtitle_font, max_text_width
    )

    def line_height(font, spacing):
        bounds = scratch_draw.textbbox(
            (0, 0), "Аgj", font=font
        )
        return bounds[3] - bounds[1] + spacing

    title_line_height = line_height(title_font, 9)
    subtitle_line_height = line_height(subtitle_font, 7)

    title_height = len(title_lines) * title_line_height
    subtitle_height = len(subtitle_lines) * subtitle_line_height

    canvas_height = (
        top
        + compressed_height
        + image_gap
        + title_height
        + text_gap
        + subtitle_height
        + bottom
    )

    canvas = Image.new(
        "RGB",
        (width, canvas_height),
        "black"
    )

    canvas.paste(photo, (side, top))

    draw = ImageDraw.Draw(canvas)

    y = top + compressed_height + image_gap

    for line in title_lines:
        draw.text(
            (side, y),
            line,
            font=title_font,
            fill="white"
        )
        y += title_line_height

    y += text_gap

    for line in subtitle_lines:
        draw.text(
            (side, y),
            line,
            font=subtitle_font,
            fill="white"
        )
        y += subtitle_line_height

    output_path = OUTPUT_DIR / (
        f"demotivator_{chat_id}_{os.getpid()}_"
        f"{random.randrange(10**9)}.jpg"
    )

    canvas.save(output_path, "JPEG", quality=92)

    return str(output_path), None
