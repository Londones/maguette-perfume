#!/usr/bin/env python3
"""Fetch verified perfume bottle images from Parfumo and generate PWA icons."""
from __future__ import annotations

import os
import re
import struct
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PERFUMES_DIR = BASE_DIR / "app" / "static" / "images" / "perfumes"
IMAGES_DIR = BASE_DIR / "app" / "static" / "images"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,fr;q=0.8",
}

# (slug, parfumo search query, preferred URL substring keywords)
PERFUMES = [
    ("bleu-de-chanel-edp", "Bleu de Chanel Eau de Parfum Chanel", ["bleu-de-chanel-eau-de-parfum"]),
    ("alien-mugler-edp", "Alien Mugler Eau de Parfum", ["alien-mugler", "alien-thierry-mugler", "alien-eau-de-parfum"]),
    ("chance-chanel-edp", "Chance Eau de Parfum Chanel", ["chance-eau-de-parfum-chanel"]),
    ("miss-dior-edp", "Miss Dior Eau de Parfum 2021 Dior", ["miss-dior-eau-de-parfum", "miss-dior"]),
    ("si-armani-edp", "Si Giorgio Armani Eau de Parfum", ["si-giorgio-armani", "si-eau-de-parfum"]),
    ("miss-dior-blooming-bouquet", "Miss Dior Blooming Bouquet Dior", ["miss-dior-blooming-bouquet"]),
    ("coco-mademoiselle-intense", "Coco Mademoiselle Eau de Parfum Intense Chanel", ["coco-mademoiselle-eau-de-parfum-intense", "coco-mademoiselle-intense"]),
    ("chanel-n5-edp", "Chanel No 5 Eau de Parfum Chanel", ["chanel-n5-eau-de-parfum", "no-5-eau-de-parfum", "n-5-eau-de-parfum"]),
    ("burberry-her-edp", "Burberry Her Eau de Parfum Burberry", ["burberry-her-eau-de-parfum", "burberry-her"]),
    ("gucci-flora-gorgeous-gardenia", "Flora Gorgeous Gardenia Eau de Parfum Gucci", ["flora-gorgeous-gardenia-eau-de-parfum", "flora-gorgeous-gardenia"]),
    ("dior-sauvage-elixir", "Sauvage Elixir Dior", ["sauvage-elixir"]),
    ("joy-dior-edp", "https://fimgs.net/mdimg/perfume/375x500.51285.jpg", []),
    ("ysl-myslf-edp", "MYSLF Eau de Parfum Yves Saint Laurent", ["myslf-eau-de-parfum", "myslf"]),
    ("burberry-hero-edp", "Burberry Hero Eau de Parfum Burberry", ["burberry-hero-eau-de-parfum", "burberry-hero"]),
    ("terre-dhermes-edt", "https://fimgs.net/mdimg/perfume/375x500.17.jpg", []),
    ("la-petite-robe-noire-absolue", "La Petite Robe Noire Eau de Parfum Absolue Guerlain", ["la-petite-robe-noire-eau-de-parfum-absolue", "la-petite-robe-noire-absolue"]),
    ("linterdit-givenchy-edp", "https://fimgs.net/mdimg/perfume/375x500.51488.jpg", []),
    ("lv-fleur-du-desert", "Fleur du Desert Louis Vuitton", ["fleur-du-desert"]),
    ("la-petite-robe-noire-intense", "La Petite Robe Noire Eau de Parfum Intense Guerlain", ["la-petite-robe-noire-eau-de-parfum-intense", "la-petite-robe-noire-intense"]),
]


def fetch_html(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode("utf-8", "ignore")


def find_image_url(query: str, preferred_tokens: list[str]) -> str | None:
    search_url = f"https://www.parfumo.com/s_perfumes.php?lt=1&filter={urllib.parse.quote_plus(query)}"
    html = fetch_html(search_url)
    matches = re.findall(r"https://media\.parfumo\.com/perfumes/[^\s\"'<>]+?\.jpg", html)
    # Deduplicate while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for m in matches:
        clean = m.split("?")[0]
        if clean not in seen:
            seen.add(clean)
            unique.append(clean)
    if not unique:
        return None
    for token in preferred_tokens:
        for u in unique:
            if token in u.lower():
                return f"{u}?width=720&aspect_ratio=1:1"
    return f"{unique[0]}?width=720&aspect_ratio=1:1"


def download_file(url: str, dest: Path) -> int:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = resp.read()
    if not data.startswith(b"\xff\xd8"):
        raise ValueError(f"Not a JPEG from {url}")
    dest.write_bytes(data)
    return len(data)


def generate_pwa_icon(dest: Path, size: int) -> None:
    """Generate a crisp deep-plum (#5B3758) PNG with a cream (#FAF7F2) 'M' monogram."""
    bg = (0x5B, 0x37, 0x58, 255)
    fg = (0xFA, 0xF7, 0xF2, 255)
    accent = (0x8B, 0x6A, 0x88, 255)

    # Create raw RGBA pixel buffer
    pixels = bytearray()
    pad = size * 0.22
    stroke = max(4, int(size * 0.085))
    inner_border = max(2, int(size * 0.035))

    # Draw simple clean geometric M inside subtle cream border frame
    left = int(pad)
    right = int(size - pad)
    top = int(pad * 1.05)
    bottom = int(size - pad * 1.05)
    mid_x = size // 2
    mid_y = int(top + (bottom - top) * 0.58)

    def dist_to_segment(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
        dx, dy = x2 - x1, y2 - y1
        if dx == 0 and dy == 0:
            return ((px - x1) ** 2 + (py - y1) ** 2) ** 0.5
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
        cx, cy = x1 + t * dx, y1 + t * dy
        return ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5

    half_stroke = stroke / 2.0
    frame_in = int(size * 0.08)
    frame_out = int(size * 0.08 + inner_border)

    for y in range(size):
        pixels.append(0)  # PNG filter type 0
        for x in range(size):
            color = bg
            # Subtle inner frame
            in_outer = frame_in <= x < size - frame_in and frame_in <= y < size - frame_in
            in_inner = frame_out <= x < size - frame_out and frame_out <= y < size - frame_out
            if in_outer and not in_inner:
                color = accent

            # 'M' letter segments
            d1 = dist_to_segment(x, y, left, bottom, left, top)
            d2 = dist_to_segment(x, y, left, top, mid_x, mid_y)
            d3 = dist_to_segment(x, y, mid_x, mid_y, right, top)
            d4 = dist_to_segment(x, y, right, top, right, bottom)
            if min(d1, d2, d3, d4) <= half_stroke:
                color = fg
            pixels.extend(color)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack("!I", len(data))
            + tag
            + data
            + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack("!IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(pixels), 9)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    dest.write_bytes(png)


def main() -> None:
    PERFUMES_DIR.mkdir(parents=True, exist_ok=True)
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    generate_pwa_icon(IMAGES_DIR / "icon-192.png", 192)
    generate_pwa_icon(IMAGES_DIR / "icon-512.png", 512)
    print("Generated icon-192.png and icon-512.png")

    failed = []
    for slug, query, tokens in PERFUMES:
        dest = PERFUMES_DIR / f"{slug}.jpg"
        if dest.exists() and dest.stat().st_size > 5000:
            print(f"[SKIP] {slug}: {dest.stat().st_size} bytes (already exists)")
            continue
        try:
            url = query if query.startswith("http") else find_image_url(query, tokens)
            if not url:
                raise RuntimeError("No Parfumo match found")
            size = download_file(url, dest)
            print(f"[OK] {slug}: {size} bytes <- {url}")
        except Exception as exc:
            print(f"[ERR] {slug}: {exc}")
            failed.append(slug)

    if failed:
        raise SystemExit(f"Failed images: {failed}")


if __name__ == "__main__":
    main()
