import hashlib
import os
import random
import sqlite3
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


DB_DEFAULT = os.path.join("data", "memory.db")
IMAGE_DIR = Path("data") / "chat_images"
OUTPUT_DIR = Path("data") / "demotivators"

DEFAULT_CHANCE = 1


# =========================
# БАЗА ДАННЫХ
# =========================

def init_demotivator_database(db_name=DB_DEFAULT):
    """Добавляет таблицы демотиватора, не затрагивая старую память."""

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
            """
            SELECT chance
            FROM demotivator_settings
            WHERE chat_id = ?
            """,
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


# =========================
# АРХИВ ФОТОГРАФИЙ
# =========================

async def archive_photo(message, bot, db_name=DB_DEFAULT):
    """Сохраняет фотографию отдельно для каждого чата."""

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
            SELECT 1
            FROM chat_images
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


# =========================
# ШРИФТЫ
# =========================

def load_font(size, bold=False):
    """
    Загружает шрифт с поддержкой кириллицы.
    Не использует крошечный стандартный шрифт Pillow.
    """

    if bold:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
            "/usr/local/share/fonts/DejaVuSans-Bold.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
            "/usr/local/share/fonts/DejaVuSans.ttf",
        ]

    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue

    raise RuntimeError(
        "Не найден шрифт с поддержкой кириллицы. "
        "На сервере нужен DejaVu Sans, Noto Sans или Liberation Sans."
    )


# =========================
# РАБОТА С ТЕКСТОМ
# =========================

def wrap_text(draw, text, font, max_width):
    """Переносит текст по словам, а слишком длинные слова — по буквам."""

    words = str(text).split()

    if not words:
        return [""]

    lines = []
    current = ""

    for word in words:

        candidate = word if not current else current + " " + word

        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
            continue

        if current:
            lines.append(current)
            current = ""

        # Если одно слово шире всей строки,
        # разбиваем его на части.
        if draw.textlength(word, font=font) > max_width:
            part = ""

            for char in word:
                candidate_part = part + char

                if (
                    part
                    and draw.textlength(
                        candidate_part,
                        font=font
                    ) > max_width
                ):
                    lines.append(part)
                    part = char
                else:
                    part = candidate_part

            current = part
        else:
            current = word

    if current:
        lines.append(current)

    return lines


def prepare_text(draw, text, base_size, min_size, bold, max_width, max_lines):
    """Подбирает размер шрифта и переносы для текста."""

    for size in range(base_size, min_size - 1, -2):
        font = load_font(size, bold=bold)

        lines = wrap_text(
            draw,
            text,
            font,
            max_width
        )

        if len(lines) <= max_lines:
            return font, lines

    font = load_font(min_size, bold=bold)

    return font, wrap_text(
        draw,
        text,
        font,
        max_width
    )


def draw_centered_lines(
    draw,
    lines,
    font,
    y,
    canvas_width,
    fill="white",
    spacing=12
):
    """Рисует каждую строку отдельно и строго по центру."""

    for line in lines:
        bounds = draw.textbbox(
            (0, 0),
            line,
            font=font
        )

        text_width = bounds[2] - bounds[0]
        text_height = bounds[3] - bounds[1]

        x = (canvas_width - text_width) / 2 - bounds[0]
        text_y = y - bounds[1]

        draw.text(
            (x, text_y),
            line,
            font=font,
            fill=fill
        )

        y += text_height + spacing

    return y


# =========================
# СОЗДАНИЕ ДЕМОТИВАТОРА
# =========================

def create_demotivator(chat_id, db_name=DB_DEFAULT):
    """
    Берёт фотографию и две разные фразы
    исключительно из памяти конкретного чата.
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

    # Убираем повторяющиеся фразы.
    memories = list(dict.fromkeys(
        text.strip()
        for text in memories
        if text and text.strip()
    ))

    # Оставляем только существующие фотографии.
    photos = [
        path
        for path in photos
        if path and os.path.isfile(path)
    ]

    if not photos:
        return None, "в архиве этого чата пока нет фотографий"

    if len(memories) < 2:
        return None, "нужно хотя бы две разные фразы в памяти этого чата"

    photo_path = random.choice(photos)
    title, subtitle = random.sample(memories, 2)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # =========================
    # РАЗМЕРЫ МАКЕТА
    # =========================

    width = 1200

    side = 75
    top = 65

    image_gap = 45
    text_gap = 30
    bottom = 70

    max_text_width = width - 2 * side

    # =========================
    # ПОДГОТОВКА ФОТОГРАФИИ
    # =========================

    try:
        with Image.open(photo_path) as source:

            source = ImageOps.exif_transpose(source)
            source = source.convert("RGB")

            available_width = width - 2 * side

            proportional_height = round(
                source.height * available_width / source.width
            )

            resized = source.resize(
                (available_width, proportional_height),
                Image.Resampling.LANCZOS
            )

            # Слегка сжимаем фотографию по вертикали.
            compressed_height = max(
                1,
                round(proportional_height * 0.88)
            )

            photo = resized.resize(
                (available_width, compressed_height),
                Image.Resampling.LANCZOS
            )

    except Exception as error:
        return None, f"не удалось открыть фотографию: {error}"

    # =========================
    # ПОДГОТОВКА ТЕКСТА
    # =========================

    scratch = Image.new("RGB", (width, 100), "black")
    scratch_draw = ImageDraw.Draw(scratch)

    try:
        # Заголовок — крупнее и жирнее.
        title_font, title_lines = prepare_text(
            scratch_draw,
            title,
            base_size=60,
            min_size=42,
            bold=True,
            max_width=max_text_width,
            max_lines=4
        )

        # Подпись — меньше заголовка, но хорошо читается.
        subtitle_font, subtitle_lines = prepare_text(
            scratch_draw,
            subtitle,
            base_size=42,
            min_size=32,
            bold=False,
            max_width=max_text_width,
            max_lines=5
        )

    except Exception as error:
        return None, f"проблема со шрифтом: {error}"

    # =========================
    # РАСЧЁТ ВЫСОТЫ
    # =========================

    def calculate_text_height(lines, font, spacing):
        total = 0

        for line in lines:
            bounds = scratch_draw.textbbox(
                (0, 0),
                line,
                font=font
            )

            total += bounds[3] - bounds[1] + spacing

        return total

    title_height = calculate_text_height(
        title_lines,
        title_font,
        12
    )

    subtitle_height = calculate_text_height(
        subtitle_lines,
        subtitle_font,
        10
    )

    canvas_height = (
        top
        + compressed_height
        + image_gap
        + title_height
        + text_gap
        + subtitle_height
        + bottom
    )

    # =========================
    # СОЗДАНИЕ МАКЕТА
    # =========================

    canvas = Image.new(
        "RGB",
        (width, canvas_height),
        "black"
    )

    canvas.paste(
        photo,
        (side, top)
    )

    draw = ImageDraw.Draw(canvas)

    y = top + compressed_height + image_gap

    # Заголовок по центру.
    y = draw_centered_lines(
        draw,
        title_lines,
        title_font,
        y,
        width,
        fill="white",
        spacing=12
    )

    y += text_gap

    # Подпись по центру.
    draw_centered_lines(
        draw,
        subtitle_lines,
        subtitle_font,
        y,
        width,
        fill="white",
        spacing=10
    )

    # =========================
    # СОХРАНЕНИЕ
    # =========================

    output_path = OUTPUT_DIR / (
        f"demotivator_{chat_id}_{os.getpid()}_"
        f"{random.randrange(10**9)}.jpg"
    )

    try:
        canvas.save(
            output_path,
            "JPEG",
            quality=94
        )
    except Exception as error:
        return None, f"не удалось сохранить демотиватор: {error}"

    return str(output_path), None
