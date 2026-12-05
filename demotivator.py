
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
    """Загружает шрифты из корня репозитория."""

    font_path = FONT_BOLD if bold else FONT_REGULAR

    if not font_path.is_file():
        raise RuntimeError(
            f"Не найден файл шрифта: {font_path}"
        )

    try:
        return ImageFont.truetype(
            str(font_path),
            size
        )
    except OSError as error:
        raise RuntimeError(
            f"Не удалось загрузить шрифт: {error}"
        )


# =========================
# РАБОТА С ТЕКСТОМ
# =========================

def wrap_text(draw, text, font, max_width):
    """Переносит текст по словам и при необходимости по буквам."""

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
    """Подбирает размер шрифта под длину фразы."""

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
    """Вычисляет высоту блока текста."""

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
    """Рисует каждую строку строго по центру."""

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
    """
    Создаёт квадратный демотиватор 1:1.

    Фотография растягивается под размер области:
    - не обрезается;
    - заполняет область целиком;
    - может немного менять пропорции.

    Текст берётся исключительно из памяти текущего чата.
    """

    # Получаем память и фотографии только текущего чата.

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

    # =========================
    # РАЗМЕРЫ МАКЕТА
    # =========================

    width = 1200
    height = 1200

    # Текстовые поля.
    text_side = 50
    max_text_width = width - text_side * 2

    # Отступы в чёрной области.
    text_top_padding = 24
    text_bottom_padding = 24
    text_gap = 16

    # Минимальная и максимальная высота области текста.
    min_text_area = 230
    max_text_area = 500

    # =========================
    # ПОДГОТОВКА ФОТОГРАФИИ
    # =========================

    try:
        with Image.open(photo_path) as source:
            source = ImageOps.exif_transpose(source)
            source = source.convert("RGB")

            # Пока не меняем размер фотографии.
            photo_original = source.copy()

    except Exception as error:
        return None, f"не удалось открыть фотографию: {error}"

    # =========================
    # ПОДГОТОВКА ТЕКСТА
    # =========================

    scratch = Image.new(
        "RGB",
        (width, height),
        "black"
    )

    scratch_draw = ImageDraw.Draw(scratch)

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
    # РАСЧЁТ ВЫСОТЫ ТЕКСТА
    # =========================

    title_spacing = 8
    subtitle_spacing = 7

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

    # Если текста слишком много, постепенно уменьшаем шрифты.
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

    # Не даём текстовой области выйти за пределы квадрата.
    text_area_height = min(
        text_area_height,
        max_text_area
    )

    # Область фотографии занимает всё оставшееся место.
    image_height = height - text_area_height

    # =========================
    # ПОДГОНКА ФОТОГРАФИИ
    # =========================

    try:
        # Здесь фотография растягивается ровно под размеры области.
        # Ничего не обрезается, чёрных полей не остаётся.
        photo = photo_original.resize(
            (width, image_height),
            Image.Resampling.LANCZOS
        )

    except Exception as error:
        return None, f"не удалось изменить размер фотографии: {error}"

    # =========================
    # СОЗДАНИЕ КВАДРАТА
    # =========================

    canvas = Image.new(
        "RGB",
        (width, height),
        "black"
    )

    # Фотография занимает всю верхнюю часть изображения.
    canvas.paste(
        photo,
        (0, 0)
    )

    draw = ImageDraw.Draw(canvas)

    # =========================
    # РАЗМЕЩЕНИЕ ТЕКСТА
    # =========================

    text_start = image_height

    # Центрируем весь текстовый блок по вертикали
    # внутри чёрной полосы.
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
