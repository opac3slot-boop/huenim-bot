
import hashlib
import os
import random
import sqlite3
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


# =========================
# НАСТРОЙКИ
# =========================

BASE_DIR = Path(__file__).resolve().parent

DB_DEFAULT = os.path.join("data", "memory.db")
IMAGE_DIR = BASE_DIR / "data" / "chat_images"
OUTPUT_DIR = BASE_DIR / "data" / "demotivators"

DEFAULT_CHANCE = 1

FONT_REGULAR = BASE_DIR / "DejaVuSans.ttf"
FONT_BOLD = BASE_DIR / "DejaVuSans-Bold.ttf"

CANVAS_SIZE = 1200

# Внешняя чёрная рамка
BORDER = 34

# Белая обводка фотографии
PHOTO_OUTLINE = 2

# Чёрный промежуток между фотографией и белой рамкой
PHOTO_BLACK_GAP = 2

# Расстояние между фотографией и текстом
PHOTO_TEXT_GAP = 12


# =========================
# БАЗА ДАННЫХ
# =========================

def init_demotivator_database(db_name=DB_DEFAULT):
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
# ПРОВЕРКА АРХИВА ФОТОГРАФИЙ
# =========================

def get_photo_archive_stats(chat_id, db_name=DB_DEFAULT):
    """
    Проверяет фотографии текущего чата.
    Ничего не удаляет и не изменяет.
    Возвращает количество записей, найденных файлов
    и отсутствующих файлов.
    """

    with sqlite3.connect(db_name) as con:
        rows = con.execute(
            """
            SELECT local_path
            FROM chat_images
            WHERE chat_id = ?
            """,
            (chat_id,)
        ).fetchall()

    total = len(rows)

    found = sum(
        1
        for row in rows
        if row[0] and os.path.isfile(row[0])
    )

    missing = total - found

    return total, found, missing


# =========================
# ШРИФТЫ
# =========================

def load_font(size, bold=False):
    font_path = FONT_BOLD if bold else FONT_REGULAR

    if not font_path.is_file():
        raise RuntimeError(
            f"Не найден файл шрифта: {font_path}"
        )

    try:
        return ImageFont.truetype(str(font_path), size)
    except OSError as error:
        raise RuntimeError(
            f"Не удалось загрузить шрифт: {error}"
        )


# =========================
# РАБОТА С ТЕКСТОМ
# =========================

def wrap_text(draw, text, font, max_width):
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


def prepare_text(
    draw,
    text,
    base_size,
    min_size,
    bold,
    max_width,
    max_lines
):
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


def calculate_text_height(draw, lines, font, spacing):
    total = 0

    for line in lines:
        bounds = draw.textbbox(
            (0, 0),
            line,
            font=font
        )

        total += bounds[3] - bounds[1] + spacing

    return total


def draw_centered_lines(
    draw,
    lines,
    font,
    y,
    canvas_width,
    fill="white",
    spacing=8
):
    for line in lines:
        bounds = draw.textbbox(
            (0, 0),
            line,
            font=font
        )

        text_width = bounds[2] - bounds[0]

        x = (
            (canvas_width - text_width) / 2
            - bounds[0]
        )

        text_y = y - bounds[1]

        draw.text(
            (x, text_y),
            line,
            font=font,
            fill=fill
        )

        y += (bounds[3] - bounds[1]) + spacing

    return y


# =========================
# СОЗДАНИЕ ДЕМОТИВАТОРА
# =========================

def create_demotivator(chat_id, db_name=DB_DEFAULT):

    # Получаем память и фотографии текущего чата.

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

    memories = list(dict.fromkeys(
        text.strip()
        for text in memories
        if text and text.strip()
    ))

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

    width = CANVAS_SIZE
    height = CANVAS_SIZE

    # =========================
    # ПОДГОТОВКА ФОТОГРАФИИ
    # =========================

    try:
        with Image.open(photo_path) as source:
            source = ImageOps.exif_transpose(source)
            photo_original = source.convert("RGB")

    except Exception as error:
        return None, f"не удалось открыть фотографию: {error}"

    # =========================
    # ПОДГОТОВКА ТЕКСТА
    # =========================

    scratch = Image.new("RGB", (width, height), "black")
    scratch_draw = ImageDraw.Draw(scratch)

    text_side = 70
    max_text_width = width - text_side * 2

    try:
        title_font, title_lines = prepare_text(
            scratch_draw,
            title,
            base_size=58,
            min_size=20,
            bold=True,
            max_width=max_text_width,
            max_lines=5
        )

        subtitle_font, subtitle_lines = prepare_text(
            scratch_draw,
            subtitle,
            base_size=40,
            min_size=18,
            bold=False,
            max_width=max_text_width,
            max_lines=6
        )

    except Exception as error:
        return None, f"проблема со шрифтом: {error}"

    # =========================
    # РАСЧЁТ ТЕКСТОВОЙ ОБЛАСТИ
    # =========================

    title_spacing = 8
    subtitle_spacing = 7
    text_gap = 16

    text_top_padding = 20
    text_bottom_padding = 20

    min_text_area = 230
    max_text_area = 500

    title_height = calculate_text_height(
        scratch_draw,
        title_lines,
        title_font,
        title_spacing
    )

    subtitle_height = calculate_text_height(
        scratch_draw,
        subtitle_lines,
        subtitle_font,
        subtitle_spacing
    )

    content_height = (
        title_height
        + text_gap
        + subtitle_height
    )

    text_area_height = max(
        min_text_area,
        content_height
        + text_top_padding
        + text_bottom_padding
    )

    # При длинных фразах уменьшаем шрифты.

    while text_area_height > max_text_area:

        changed = False

        if title_font.size > 20:
            title_font = load_font(
                max(20, title_font.size - 2),
                bold=True
            )

            title_lines = wrap_text(
                scratch_draw,
                title,
                title_font,
                max_text_width
            )

            changed = True

        if subtitle_font.size > 18:
            subtitle_font = load_font(
                max(18, subtitle_font.size - 2),
                bold=False
            )

            subtitle_lines = wrap_text(
                scratch_draw,
                subtitle,
                subtitle_font,
                max_text_width
            )

            changed = True

        title_height = calculate_text_height(
            scratch_draw,
            title_lines,
            title_font,
            title_spacing
        )

        subtitle_height = calculate_text_height(
            scratch_draw,
            subtitle_lines,
            subtitle_font,
            subtitle_spacing
        )

        content_height = (
            title_height
            + text_gap
            + subtitle_height
        )

        text_area_height = max(
            min_text_area,
            content_height
            + text_top_padding
            + text_bottom_padding
        )

        if not changed:
            break

    text_area_height = min(
        text_area_height,
        max_text_area
    )

    # =========================
    # РАЗМЕРЫ ФОТОГРАФИИ
    # =========================

    photo_width = (
        width
        - BORDER * 2
        - (PHOTO_OUTLINE + PHOTO_BLACK_GAP) * 2
    )

    photo_height = (
        height
        - BORDER * 2
        - (PHOTO_OUTLINE + PHOTO_BLACK_GAP) * 2
        - PHOTO_TEXT_GAP
        - text_area_height
    )

    if photo_width <= 0 or photo_height <= 0:
        return None, "недостаточно места для фотографии и текста"

    try:
        # Фото заполняет область целиком.
        # Не обрезается, но может менять пропорции.

        photo = photo_original.resize(
            (photo_width, photo_height),
            Image.Resampling.LANCZOS
        )

    except Exception as error:
        return None, f"не удалось изменить размер фотографии: {error}"

    # =========================
    # СОЗДАНИЕ МАКЕТА
    # =========================

    canvas = Image.new(
        "RGB",
        (width, height),
        "black"
    )

    draw = ImageDraw.Draw(canvas)

    # =========================
    # РАМКИ И ФОТОГРАФИЯ
    # =========================

    # Координаты белой рамки.
    outline_x = BORDER
    outline_y = BORDER

    outline_width = (
        photo_width
        + PHOTO_BLACK_GAP * 2
        + PHOTO_OUTLINE * 2
    )

    outline_height = (
        photo_height
        + PHOTO_BLACK_GAP * 2
        + PHOTO_OUTLINE * 2
    )

    # Белая обводка.
    draw.rectangle(
        (
            outline_x,
            outline_y,
            outline_x + outline_width - 1,
            outline_y + outline_height - 1
        ),
        outline="white",
        width=PHOTO_OUTLINE
    )

    # Чёрный промежуток между фотографией и белой рамкой.
    photo_x = (
        BORDER
        + PHOTO_OUTLINE
        + PHOTO_BLACK_GAP
    )

    photo_y = (
        BORDER
        + PHOTO_OUTLINE
        + PHOTO_BLACK_GAP
    )

    # Вставляем фотографию.
    canvas.paste(
        photo,
        (photo_x, photo_y)
    )

    draw = ImageDraw.Draw(canvas)

    # =========================
    # РАЗМЕЩЕНИЕ ТЕКСТА
    # =========================

    text_start = (
        BORDER
        + outline_height
        + PHOTO_TEXT_GAP
    )

    start_y = (
        text_start
        + (text_area_height - content_height) / 2
    )

    y = draw_centered_lines(
        draw,
        title_lines,
        title_font,
        start_y,
        width,
        fill="white",
        spacing=title_spacing
    )

    y += text_gap

    draw_centered_lines(
        draw,
        subtitle_lines,
        subtitle_font,
        y,
        width,
        fill="white",
        spacing=subtitle_spacing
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
