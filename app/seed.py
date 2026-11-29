"""Idempotent initial seed for the 19 perfumes and historical confirmed sales."""
from __future__ import annotations

from app.database import iso_utc, utc_now, write_tx

INITIAL_PERFUMES = [
    {
        "slug": "bleu-de-chanel-edp",
        "name": "Bleu de Chanel",
        "brand": "Chanel",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "homme",
        "description": "Notes : pamplemousse, gingembre, bois de cèdre, encens et ambre.",
        "image_url": "/static/images/perfumes/bleu-de-chanel-edp.jpg",
        "buying_price_cents": 2500,
        "selling_price_cents": 5000,
        "stock_quantity": 2,
    },
    {
        "slug": "alien-mugler-edp",
        "name": "Alien",
        "brand": "Mugler",
        "concentration": "Eau de Parfum",
        "volume_ml": 90,
        "gender": "femme",
        "description": "Notes : jasmin sambac solaire, bois de cashmeran et ambre blanc.",
        "image_url": "/static/images/perfumes/alien-mugler-edp.jpg",
        "buying_price_cents": 2500,
        "selling_price_cents": 5000,
        "stock_quantity": 2,
    },
    {
        "slug": "chance-chanel-edp",
        "name": "Chance",
        "brand": "Chanel",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "femme",
        "description": "Notes : poivre rose, jasmin, iris, patchouli et vanille douce.",
        "image_url": "/static/images/perfumes/chance-chanel-edp.jpg",
        "buying_price_cents": 2500,
        "selling_price_cents": 5000,
        "stock_quantity": 2,
    },
    {
        "slug": "miss-dior-edp",
        "name": "Miss Dior",
        "brand": "Dior",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "femme",
        "description": "Notes : rose centifolia, pivoine, iris poudré et vanille crémeuse.",
        "image_url": "/static/images/perfumes/miss-dior-edp.jpg",
        "buying_price_cents": 2500,
        "selling_price_cents": 5000,
        "stock_quantity": 1,
    },
    {
        "slug": "si-armani-edp",
        "name": "Sì",
        "brand": "Giorgio Armani",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "femme",
        "description": "Notes : nectar de cassis, rose de mai, freesia, patchouli et vanille.",
        "image_url": "/static/images/perfumes/si-armani-edp.jpg",
        "buying_price_cents": 2800,
        "selling_price_cents": 5600,
        "stock_quantity": 3,
    },
    {
        "slug": "miss-dior-blooming-bouquet",
        "name": "Miss Dior Blooming Bouquet",
        "brand": "Dior",
        "concentration": "Eau de Toilette",
        "volume_ml": 100,
        "gender": "femme",
        "description": "Notes : bergamote, pivoine fraîche, rose de Damas et muscs blancs.",
        "image_url": "/static/images/perfumes/miss-dior-blooming-bouquet.jpg",
        "buying_price_cents": 2800,
        "selling_price_cents": 5600,
        "stock_quantity": 2,
    },
    {
        "slug": "coco-mademoiselle-intense",
        "name": "Coco Mademoiselle Intense",
        "brand": "Chanel",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "femme",
        "description": "Notes : orange de Sicile, rose, patchouli intense, fève tonka et vanille.",
        "image_url": "/static/images/perfumes/coco-mademoiselle-intense.jpg",
        "buying_price_cents": 2200,
        "selling_price_cents": 4400,
        "stock_quantity": 0,
    },
    {
        "slug": "chanel-n5-edp",
        "name": "N°5",
        "brand": "Chanel",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "femme",
        "description": "Notes : aldéhydes, ylang-ylang, rose de mai, jasmin et bois de santal.",
        "image_url": "/static/images/perfumes/chanel-n5-edp.jpg",
        "buying_price_cents": 3200,
        "selling_price_cents": 6400,
        "stock_quantity": 0,
    },
    {
        "slug": "burberry-her-edp",
        "name": "Burberry Her",
        "brand": "Burberry",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "femme",
        "description": "Notes : fruits rouges, jasmin, violette, ambre sec et musc.",
        "image_url": "/static/images/perfumes/burberry-her-edp.jpg",
        "buying_price_cents": 2800,
        "selling_price_cents": 5600,
        "stock_quantity": 1,
    },
    {
        "slug": "gucci-flora-gorgeous-gardenia",
        "name": "Flora Gorgeous Gardenia",
        "brand": "Gucci",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "femme",
        "description": "Notes : fleur de poirier, gardénia blanc, jasmin et sucre roux.",
        "image_url": "/static/images/perfumes/gucci-flora-gorgeous-gardenia.jpg",
        "buying_price_cents": 3200,
        "selling_price_cents": 6400,
        "stock_quantity": 2,
    },
    {
        "slug": "dior-sauvage-elixir",
        "name": "Sauvage Elixir",
        "brand": "Dior",
        "concentration": "Elixir",
        "volume_ml": 100,
        "gender": "homme",
        "description": "Notes : pamplemousse, cannelle, cardamome, lavande et bois de réglisse.",
        "image_url": "/static/images/perfumes/dior-sauvage-elixir.jpg",
        "buying_price_cents": 3200,
        "selling_price_cents": 6400,
        "stock_quantity": 2,
    },
    {
        "slug": "joy-dior-edp",
        "name": "Joy",
        "brand": "Dior",
        "concentration": "Eau de Parfum",
        "volume_ml": 90,
        "gender": "femme",
        "description": "Notes : bergamote, mandarine, rose de Grasse, jasmin et santal crémeux.",
        "image_url": "/static/images/perfumes/joy-dior-edp.jpg",
        "buying_price_cents": 3200,
        "selling_price_cents": 6400,
        "stock_quantity": 2,
    },
    {
        "slug": "ysl-myslf-edp",
        "name": "MYSLF",
        "brand": "Yves Saint Laurent",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "homme",
        "description": "Notes : bergamote fraîche, fleur d'oranger de Tunisie et bois ambrés.",
        "image_url": "/static/images/perfumes/ysl-myslf-edp.jpg",
        "buying_price_cents": 2500,
        "selling_price_cents": 5000,
        "stock_quantity": 2,
    },
    {
        "slug": "burberry-hero-edp",
        "name": "Burberry Hero",
        "brand": "Burberry",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "homme",
        "description": "Notes : aiguilles de pin, benjoin, encens et trio de bois de cèdre.",
        "image_url": "/static/images/perfumes/burberry-hero-edp.jpg",
        "buying_price_cents": 2800,
        "selling_price_cents": 5600,
        "stock_quantity": 2,
    },
    {
        "slug": "terre-dhermes-edt",
        "name": "Terre d'Hermès",
        "brand": "Hermès",
        "concentration": "Eau de Toilette",
        "volume_ml": 100,
        "gender": "homme",
        "description": "Notes : orange amère, pamplemousse, poivre, silex et vétiver.",
        "image_url": "/static/images/perfumes/terre-dhermes-edt.jpg",
        "buying_price_cents": 2500,
        "selling_price_cents": 5000,
        "stock_quantity": 2,
    },
    {
        "slug": "la-petite-robe-noire-absolue",
        "name": "La Petite Robe Noire Absolue",
        "brand": "Guerlain",
        "concentration": "Eau de Parfum Absolue",
        "volume_ml": 100,
        "gender": "femme",
        "description": "Notes : cerise noire, bergamote, rose fumée, thé noir et patchouli.",
        "image_url": "/static/images/perfumes/la-petite-robe-noire-absolue.jpg",
        "buying_price_cents": 2500,
        "selling_price_cents": 5000,
        "stock_quantity": 1,
    },
    {
        "slug": "linterdit-givenchy-edp",
        "name": "L'Interdit",
        "brand": "Givenchy",
        "concentration": "Eau de Parfum",
        "volume_ml": 80,
        "gender": "femme",
        "description": "Notes : poire, fleur d'oranger, tubéreuse, jasmin et vétiver-patchouli.",
        "image_url": "/static/images/perfumes/linterdit-givenchy-edp.jpg",
        "buying_price_cents": 2500,
        "selling_price_cents": 5000,
        "stock_quantity": 2,
    },
    {
        "slug": "lv-fleur-du-desert",
        "name": "Fleur du Désert",
        "brand": "Louis Vuitton",
        "concentration": "Eau de Parfum",
        "volume_ml": 100,
        "gender": "mixte",
        "description": "Notes : miel, fleur d'oranger, jasmin, rose centifolia et bois d'oud.",
        "image_url": "/static/images/perfumes/lv-fleur-du-desert.jpg",
        "buying_price_cents": 3500,
        "selling_price_cents": 7000,
        "stock_quantity": 0,
    },
    {
        "slug": "la-petite-robe-noire-intense",
        "name": "La Petite Robe Noire Intense",
        "brand": "Guerlain",
        "concentration": "Eau de Parfum Intense",
        "volume_ml": 100,
        "gender": "femme",
        "description": "Notes : myrtille, barbe à papa, rose bulgare, vanille et bois de santal.",
        "image_url": "/static/images/perfumes/la-petite-robe-noire-intense.jpg",
        "buying_price_cents": 2500,
        "selling_price_cents": 5000,
        "stock_quantity": 1,
    },
]

# Historical sold bottles before the website launched (7 lines, 11 bottles)
HISTORICAL_SOLD_ITEMS = [
    ("alien-mugler-edp", 2),
    ("miss-dior-edp", 1),
    ("coco-mademoiselle-intense", 1),
    ("chanel-n5-edp", 3),
    ("burberry-her-edp", 1),
    ("terre-dhermes-edt", 2),
    ("la-petite-robe-noire-absolue", 1),
]


def seed_initial_data() -> None:
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM perfumes").fetchone()
        if int(existing["cnt"]) > 0:
            return

        slug_to_row: dict[str, tuple[int, dict]] = {}
        for p in INITIAL_PERFUMES:
            cur = conn.execute(
                """
                INSERT INTO perfumes (
                    slug, name, brand, concentration, volume_ml, gender,
                    description, image_url, buying_price_cents, selling_price_cents,
                    stock_quantity, reserved_quantity, active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?)
                """,
                (
                    p["slug"],
                    p["name"],
                    p["brand"],
                    p["concentration"],
                    p["volume_ml"],
                    p["gender"],
                    p["description"],
                    p["image_url"],
                    p["buying_price_cents"],
                    p["selling_price_cents"],
                    p["stock_quantity"],
                    now_str,
                    now_str,
                ),
            )
            slug_to_row[p["slug"]] = (int(cur.lastrowid), p)

        total_sell = 0
        total_buy = 0
        for slug, qty in HISTORICAL_SOLD_ITEMS:
            _, p = slug_to_row[slug]
            total_sell += p["selling_price_cents"] * qty
            total_buy += p["buying_price_cents"] * qty

        cur = conn.execute(
            """
            INSERT INTO orders (
                order_code, customer_name, customer_phone, customer_note,
                status, total_selling_cents, total_buying_cents,
                is_historical, created_at, confirmed_at
            ) VALUES (?, ?, ?, ?, 'paid', ?, ?, 1, ?, ?)
            """,
            (
                "CMD-0001",
                "Ventes initiales (historique)",
                "",
                "Ventes réalisées avant la mise en ligne du site.",
                total_sell,
                total_buy,
                now_str,
                now_str,
            ),
        )
        order_id = int(cur.lastrowid)

        for slug, qty in HISTORICAL_SOLD_ITEMS:
            pid, p = slug_to_row[slug]
            conn.execute(
                """
                INSERT INTO order_items (
                    order_id, perfume_id, perfume_name, brand, volume_ml,
                    quantity, unit_selling_cents, unit_buying_cents
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    pid,
                    p["name"],
                    p["brand"],
                    p["volume_ml"],
                    qty,
                    p["selling_price_cents"],
                    p["buying_price_cents"],
                ),
            )
