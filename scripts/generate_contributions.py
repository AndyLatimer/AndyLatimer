#!/usr/bin/env python3
"""Render a small animated constellation from the public GitHub activity calendar."""

from __future__ import annotations

import calendar
import math
import random
import re
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "assets" / "contributions.gif"
USERNAME = "AndyLatimer"
WIDTH = 1200
HEIGHT = 340
FRAME_COUNT = 48
CELL_SIZE = 13
CELL_GAP = 4
CELL_STEP = CELL_SIZE + CELL_GAP
GRID_Y = 178
LEVEL_COLORS = (
    (20, 29, 47),
    (27, 74, 67),
    (35, 122, 91),
    (60, 180, 119),
    (184, 255, 117),
)


class ContributionPageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.levels: dict[date, int] = {}
        self.heading_parts: list[str] = []
        self._inside_heading = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "h2" and attributes.get("id") == "js-contribution-activity-description":
            self._inside_heading = True
        if tag == "td" and "data-date" in attributes:
            contribution_date = date.fromisoformat(attributes["data-date"] or "")
            level = int(attributes.get("data-level") or "-1")
            if not 0 <= level <= 4:
                raise ValueError(f"Unexpected contribution level {level} for {contribution_date}")
            if contribution_date in self.levels:
                raise ValueError(f"Duplicate contribution date: {contribution_date}")
            self.levels[contribution_date] = level

    def handle_endtag(self, tag: str) -> None:
        if tag == "h2" and self._inside_heading:
            self._inside_heading = False

    def handle_data(self, data: str) -> None:
        if self._inside_heading:
            self.heading_parts.append(data)


def fetch_contributions(today: date) -> tuple[dict[date, int], int, int]:
    url = f"https://github.com/users/{USERNAME}/contributions?to={today.isoformat()}"
    request = Request(
        url,
        headers={
            "Accept": "text/html",
            "Accept-Language": "en-US",
            "User-Agent": "AndyLatimer-ContributionConstellation/1.0",
        },
    )
    with urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"GitHub contributions request returned HTTP {response.status}")
        page = response.read().decode("utf-8")

    parser = ContributionPageParser()
    parser.feed(page)
    summary = " ".join(parser.heading_parts)
    match = re.search(r"([\d,]+)\s+contributions?\s+in\s+(\d{4})", summary, re.IGNORECASE)
    if match is None:
        raise RuntimeError("Could not read the public contribution total from GitHub")

    total = int(match.group(1).replace(",", ""))
    year = int(match.group(2))
    expected_days = 366 if calendar.isleap(year) else 365
    if year != today.year or len(parser.levels) != expected_days:
        raise RuntimeError(
            f"Incomplete contribution calendar for {year}: "
            f"expected {expected_days} dates, received {len(parser.levels)}"
        )
    return parser.levels, total, year


def load_font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    if mono:
        candidates = [
            Path("C:/Windows/Fonts/consola.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
        ]
    elif bold:
        candidates = [
            Path("C:/Windows/Fonts/arialbd.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ]
    else:
        candidates = [
            Path("C:/Windows/Fonts/arial.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ]
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), size)
    raise FileNotFoundError("No supported TrueType font found for the contribution artwork")


def blend(left: tuple[int, int, int], right: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    return tuple(round(left[i] + (right[i] - left[i]) * amount) for i in range(3))


def make_background() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(image)
    stops = ((0.0, (7, 12, 24)), (0.55, (12, 22, 38)), (1.0, (20, 17, 39)))
    for x in range(0, WIDTH, 4):
        position = x / (WIDTH - 1)
        for index in range(len(stops) - 1):
            start, start_color = stops[index]
            end, end_color = stops[index + 1]
            if start <= position <= end:
                color = blend(start_color, end_color, (position - start) / (end - start))
                break
        draw.rectangle((x, 0, x + 3, HEIGHT), fill=color)

    rng = random.Random(2026)
    for _ in range(68):
        x = rng.randrange(25, WIDTH - 25)
        y = rng.choice((rng.randrange(18, 115), rng.randrange(302, 328)))
        radius = rng.choice((1, 1, 2))
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(42, 63, 87))
    draw.rounded_rectangle((1, 1, WIDTH - 2, HEIGHT - 2), radius=25, outline=(54, 72, 96), width=2)
    draw.line((28, 40, 28, 20, 49, 20), fill=(94, 234, 212), width=2)
    draw.line((WIDTH - 49, HEIGHT - 20, WIDTH - 28, HEIGHT - 20, WIDTH - 28, HEIGHT - 41), fill=(192, 132, 252), width=2)
    return image


def contribution_grid(year: int) -> tuple[date, int, int]:
    first_day = date(year, 1, 1)
    grid_start = first_day - timedelta(days=(first_day.weekday() + 1) % 7)
    last_day = date(year, 12, 31)
    columns = (last_day - grid_start).days // 7 + 1
    if columns not in (53, 54):
        raise RuntimeError(f"Unexpected yearly contribution grid width: {columns}")
    grid_width = columns * CELL_SIZE + (columns - 1) * CELL_GAP
    grid_x = (WIDTH - grid_width) // 2
    return grid_start, columns, grid_x


def render_frames(levels: dict[date, int], total: int, year: int) -> list[Image.Image]:
    background = make_background()
    grid_start, columns, grid_x = contribution_grid(year)
    grid_height = 7 * CELL_SIZE + 6 * CELL_GAP
    grid_bottom = GRID_Y + grid_height
    title_font = load_font(31, bold=True)
    subtitle_font = load_font(15, bold=True)
    body_font = load_font(12)
    stat_font = load_font(15, bold=True, mono=True)
    month_font = load_font(11, bold=True, mono=True)
    satellite_font = load_font(10, bold=True, mono=True)
    frames: list[Image.Image] = []

    for frame_index in range(FRAME_COUNT):
        frame = background.copy()
        draw = ImageDraw.Draw(frame)
        pulse = 0.78 + 0.22 * math.sin(frame_index * 2 * math.pi / FRAME_COUNT)
        accent = (round(94 * pulse), round(234 * pulse), round(212 * pulse))

        draw.text((66, 34), "CODE CONSTELLATION", font=title_font, fill=(241, 247, 255))
        draw.text((69, 76), "CONSTELACIÓN DE CÓDIGO", font=subtitle_font, fill=(94, 234, 212))
        draw.text(
            (68, 109),
            "PUBLIC GITHUB CONTRIBUTIONS · CONTRIBUCIONES PÚBLICAS",
            font=body_font,
            fill=(137, 157, 181),
        )

        badge = (884, 42, 1135, 90)
        draw.rounded_rectangle(badge, radius=18, fill=(17, 29, 47), outline=(62, 87, 113), width=1)
        draw.text((badge[0] + 17, badge[1] + 15), f"{total:,} CONTRIBUTIONS · {year}", font=stat_font, fill=(230, 242, 255))

        for month in range(1, 13):
            month_start = date(year, month, 1)
            column = (month_start - grid_start).days // 7
            draw.text((grid_x + column * CELL_STEP, 140), calendar.month_abbr[month].upper(), font=month_font, fill=(117, 139, 165))

        scan_fraction = frame_index / (FRAME_COUNT - 1)
        if scan_fraction <= 0.5:
            scan_fraction *= 2
        else:
            scan_fraction = (1 - scan_fraction) * 2
        scan_column = round(scan_fraction * (columns - 1))
        scan_x = grid_x + scan_column * CELL_STEP + CELL_SIZE // 2

        glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        glow_draw = ImageDraw.Draw(glow)
        glow_draw.rectangle(
            (scan_x - 8, GRID_Y - 4, scan_x + 8, grid_bottom + 2),
            fill=(94, 234, 212, 22),
        )
        glow = glow.filter(ImageFilter.GaussianBlur(6))
        frame = Image.alpha_composite(frame.convert("RGBA"), glow).convert("RGB")
        draw = ImageDraw.Draw(frame)

        for column in range(columns):
            x = grid_x + column * CELL_STEP
            for row in range(7):
                contribution_date = grid_start + timedelta(days=column * 7 + row)
                level = levels.get(contribution_date, 0)
                y = GRID_Y + row * CELL_STEP
                fill = LEVEL_COLORS[level]
                if column == scan_column and level > 0:
                    fill = blend(fill, (149, 255, 229), 0.32)
                outline = (35, 51, 72) if level == 0 else fill
                draw.rounded_rectangle(
                    (x, y, x + CELL_SIZE, y + CELL_SIZE),
                    radius=3,
                    fill=fill,
                    outline=outline,
                    width=1,
                )

        satellite_y = GRID_Y - 16 + round(2 * math.sin(frame_index * 2 * math.pi / 12))
        draw.line((scan_x, satellite_y + 7, scan_x, grid_bottom), fill=(94, 234, 212), width=1)
        draw.rounded_rectangle((scan_x - 11, satellite_y - 4, scan_x + 11, satellite_y + 5), radius=4, fill=(26, 47, 68), outline=accent, width=1)
        draw.rounded_rectangle((scan_x - 3, satellite_y - 2, scan_x + 3, satellite_y + 3), radius=2, fill=(230, 255, 247))
        draw.line((scan_x - 16, satellite_y, scan_x - 11, satellite_y), fill=(192, 132, 252), width=2)
        draw.line((scan_x + 11, satellite_y, scan_x + 16, satellite_y), fill=(192, 132, 252), width=2)
        draw.ellipse((scan_x - 2, satellite_y + 7, scan_x + 2, satellite_y + 11), fill=(249, 115, 22))
        draw.text((grid_x, 307), "MENOS / LESS", font=satellite_font, fill=(137, 157, 181))
        legend_x = grid_x + 98
        for level, color in enumerate(LEVEL_COLORS):
            draw.rounded_rectangle(
                (legend_x + level * 20, 306, legend_x + level * 20 + 13, 319),
                radius=3,
                fill=color,
            )
        draw.text((legend_x + 112, 307), "MÁS / MORE", font=satellite_font, fill=(137, 157, 181))
        draw.text((WIDTH - 272, 307), "WEEKLY SCAN · ESCANEO SEMANAL", font=satellite_font, fill=(94, 234, 212))
        frames.append(frame)

    return frames


def save_animation(frames: list[Image.Image]) -> None:
    palette = frames[0].quantize(colors=128, method=Image.Quantize.FASTOCTREE)
    indexed_frames = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    indexed_frames[0].save(
        OUTPUT,
        save_all=True,
        append_images=indexed_frames[1:],
        duration=100,
        loop=0,
        optimize=True,
        disposal=2,
    )


def main() -> None:
    today = date.today()
    levels, total, year = fetch_contributions(today)
    frames = render_frames(levels, total, year)
    save_animation(frames)
    print(f"Rendered {OUTPUT} ({total:,} public contributions in {year})")


if __name__ == "__main__":
    main()
