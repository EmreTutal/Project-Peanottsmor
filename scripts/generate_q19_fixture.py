"""Generate Q19's deterministic OCR fixture from the reviewed BDDK monthly CSV."""

from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "handoff" / "agent_questions_full_v1" / "bddk_monthly.csv"
OUTPUT = ROOT / "tests" / "fixtures" / "web" / "q19_total_credit.png"


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    names = ["arialbd.ttf" if bold else "arial.ttf", "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> None:
    wanted = {"2025-12-01", "2026-06-01"}
    with SOURCE.open(encoding="utf-8", newline="") as handle:
        rows = {row["month_start"]: row for row in csv.DictReader(handle) if row["month_start"] in wanted}
    if set(rows) != wanted:
        raise ValueError(f"Q19 source rows are incomplete: {sorted(rows)}")

    labels = [
        ("2025 Aralık", f"{int(float(rows['2025-12-01']['total_credit_try_million'])):,}".replace(",", ".")),
        ("2026 Haziran", f"{int(float(rows['2026-06-01']['total_credit_try_million'])):,}".replace(",", ".")),
    ]
    canvas = Image.new("RGB", (1280, 650), "white")
    draw = ImageDraw.Draw(canvas)
    navy, blue, pale, gray = "#0B1F3A", "#1769AA", "#EAF3FA", "#52606D"
    draw.rectangle((0, 0, 1280, 112), fill=navy)
    draw.text((52, 28), "BANKACILIK SEKTÖRÜ TOPLAM KREDİ", font=load_font(40, True), fill="white")
    draw.text((52, 126), "BDDK Aylık Bülten • Stok değer • Birim: milyon TL", font=load_font(25), fill=gray)
    draw.rounded_rectangle((44, 188, 1236, 550), radius=22, fill=pale, outline=blue, width=3)
    draw.line((440, 188, 440, 550), fill=blue, width=3)
    draw.line((44, 308, 1236, 308), fill=blue, width=3)
    draw.line((44, 429, 1236, 429), fill=blue, width=3)
    draw.text((86, 226), "Dönem", font=load_font(31, True), fill=navy)
    draw.text((492, 226), "Toplam kredi (milyon TL)", font=load_font(31, True), fill=navy)
    for index, (period, value) in enumerate(labels):
        y = 343 + index * 121
        draw.text((86, y), period, font=load_font(34, True), fill=navy)
        draw.text((492, y), value, font=load_font(40, True), fill="#111827")
    draw.text((52, 585), "Kaynak: BDDK Aylık Bankacılık Sektörü Verileri", font=load_font(22), fill=gray)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(OUTPUT, optimize=True)
    print(OUTPUT)


if __name__ == "__main__":
    main()
