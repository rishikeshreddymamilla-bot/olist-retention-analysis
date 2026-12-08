"""Generate a small SYNTHETIC dataset with the exact Olist file names and columns.

Use it to check the whole pipeline in about 2 minutes before downloading the real
data from Kaggle. Numbers produced from this data are fake: never report them.

    python tools/make_sample_data.py            # writes data/sample_raw/*.csv
    python run_all.py --sample                  # runs the pipeline on it
"""
from __future__ import annotations

import argparse
import csv
import random

from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "sample_raw"

STATES = {  # state: (lat, lng, weight)
    "SP": (-23.55, -46.63, 40), "RJ": (-22.90, -43.20, 13), "MG": (-19.92, -43.94, 12),
    "RS": (-30.03, -51.23, 6), "PR": (-25.43, -49.27, 5), "SC": (-27.60, -48.55, 4),
    "BA": (-12.97, -38.50, 4), "DF": (-15.79, -47.88, 2), "GO": (-16.68, -49.25, 2),
    "PE": (-8.05, -34.90, 2), "CE": (-3.73, -38.52, 1), "AM": (-3.10, -60.02, 1),
}
CATEGORIES = [
    ("cama_mesa_banho", "bed_bath_table"), ("beleza_saude", "health_beauty"),
    ("esporte_lazer", "sports_leisure"), ("moveis_decoracao", "furniture_decor"),
    ("informatica_acessorios", "computers_accessories"), ("utilidades_domesticas", "housewares"),
    ("relogios_presentes", "watches_gifts"), ("telefonia", "telephony"),
    ("brinquedos", "toys"), ("automotivo", "auto"), ("ferramentas_jardim", "garden_tools"),
    ("perfumaria", "perfumery"), ("bebes", "baby"), ("eletronicos", "electronics"),
    ("pc_gamer", None),  # deliberately untranslated, like the real file
]
COMMENTS = {
    "late_delivery": [
        "O produto ainda não chegou e o prazo já passou.", "Entrega muito atrasada, demorou demais.",
        "Comprei e até agora não recebi, prazo estourado.", "Demorou quase um mês para chegar.",
    ],
    "damaged_wrong_item": [
        "Produto veio quebrado.", "Veio com defeito, não funciona.",
        "Recebi o produto errado, cor diferente da que pedi.", "Chegou danificado e a caixa amassada.",
    ],
    "missing_item": [
        "Comprei dois e veio apenas um.", "Faltou uma peça no pedido.",
        "Pedido incompleto, faltando itens.", "Recebi só uma parte da compra.",
    ],
    "seller_communication": [
        "O vendedor não responde minhas mensagens.", "Péssimo atendimento, ninguém dá retorno.",
        "Entrei em contato várias vezes e sem resposta.", "Loja não responde o e-mail.",
    ],
    "other": ["Não gostei.", "Produto de qualidade ruim.", "Achei caro pelo que é.", "Mais ou menos."],
    "positive": [
        "Ótimo produto, chegou antes do prazo!", "Excelente, recomendo.", "Muito bom, entrega rápida.",
        "Produto conforme anunciado, parabéns.", "Adorei, perfeito.", "Tudo certo, recomendo a loja.",
    ],
}


def rid(rng: random.Random) -> str:
    return "".join(rng.choices("0123456789abcdef", k=32))


def zip5(rng: random.Random) -> str:
    return f"{rng.randint(1000, 99999):05d}"


def write(name: str, header: list[str], rows: list[list], bom: bool = False) -> None:
    path = OUT / name
    with open(path, "w", newline="", encoding="utf-8-sig" if bom else "utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"  {name:<45} {len(rows):>6} rows")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--orders", type=int, default=4000)
    p.add_argument("--seed", type=int, default=7)
    args = p.parse_args()
    rng = random.Random(args.seed)
    OUT.mkdir(parents=True, exist_ok=True)

    states = list(STATES)
    weights = [STATES[s][2] for s in states]

    # zip -> (state, lat, lng)
    zips: dict[str, tuple[str, float, float]] = {}

    def new_zip(state: str) -> str:
        z = zip5(rng)
        lat, lng, _ = STATES[state]
        zips[z] = (state, lat + rng.uniform(-1.5, 1.5), lng + rng.uniform(-1.5, 1.5))
        return z

    sellers = []
    for _ in range(80):
        st = rng.choices(states, weights)[0]
        sellers.append({"id": rid(rng), "zip": new_zip(st), "state": st, "quality": rng.betavariate(5, 2)})

    products = []
    for _ in range(300):
        cat = rng.choice(CATEGORIES)[0]
        products.append({
            "id": rid(rng), "cat": cat if rng.random() > 0.02 else "",
            "price": round(rng.lognormvariate(4.3, 0.8), 2), "weight": rng.randint(100, 15000),
        })

    n_people = int(args.orders * 0.9)
    people = []
    for _ in range(n_people):
        st = rng.choices(states, weights)[0]
        people.append({"uid": rid(rng), "zip": new_zip(st), "state": st})

    start = datetime(2017, 1, 5)
    end = datetime(2018, 8, 25)
    span = (end - start).total_seconds()

    orders, items, payments, reviews, customers = [], [], [], [], []

    def make_order(person, when):
        oid, cid = rid(rng), rid(rng)
        customers.append([cid, person["uid"], person["zip"], f"cidade_{person['state'].lower()}", person["state"]])
        status = rng.choices(["delivered", "shipped", "canceled", "unavailable", "invoiced"], [94, 2, 2, 1, 1])[0]
        approved = when + timedelta(hours=rng.randint(1, 30))
        est = when + timedelta(days=rng.randint(15, 35))
        seller = rng.choice(sellers)
        n_items = rng.choices([1, 2, 3], [88, 9, 3])[0]
        prod = rng.choice(products)
        late_prob = 0.05 + 0.25 * (1 - seller["quality"]) + (0.08 if person["state"] in ("BA", "CE", "PE", "AM", "RJ") else 0)
        is_late = rng.random() < late_prob
        delivered = carrier = ""
        days_late = None
        if status == "delivered":
            if is_late:
                d = est + timedelta(days=rng.randint(1, 25))
            else:
                d = est - timedelta(days=rng.randint(0, 14))
            delivered = d.strftime("%Y-%m-%d %H:%M:%S")
            carrier = (approved + timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
            days_late = (d.date() - est.date()).days
        orders.append([
            oid, cid, status, when.strftime("%Y-%m-%d %H:%M:%S"), approved.strftime("%Y-%m-%d %H:%M:%S"),
            carrier, delivered, est.strftime("%Y-%m-%d 00:00:00"),
        ])
        total = 0.0
        for k in range(1, n_items + 1):
            freight = round(5 + prod["weight"] / 1000 * rng.uniform(1.5, 3.0), 2)
            items.append([oid, k, prod["id"], seller["id"],
                          (approved + timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S"), prod["price"], freight])
            total += prod["price"] + freight
        if rng.random() < 0.95:
            payments.append([oid, 1, "credit_card", rng.choice([1, 1, 2, 3, 6, 10]), round(total, 2)])
        else:  # voucher + boleto split
            v = round(total * 0.3, 2)
            payments.append([oid, 1, "voucher", 1, v])
            payments.append([oid, 2, "boleto", 1, round(total - v, 2)])

        # review score and complaint type
        complaint = None
        if status in ("canceled", "unavailable"):
            score = rng.choices([1, 2, 3], [70, 20, 10])[0]
            complaint = rng.choice(["late_delivery", "seller_communication", "missing_item"])
        elif status != "delivered":
            score = rng.choices([1, 2, 3, 4], [50, 20, 15, 15])[0]
            complaint = "late_delivery"
        elif days_late is not None and days_late > 0:
            score = rng.choices([1, 2, 3, 4, 5], [45, 15, 15, 12, 13])[0]
            complaint = "late_delivery" if rng.random() < 0.75 else rng.choice(["seller_communication", "missing_item"])
        else:
            score = rng.choices([1, 2, 3, 4, 5], [6, 3, 8, 20, 63])[0]
            if score <= 3:
                complaint = rng.choices(["damaged_wrong_item", "missing_item", "seller_communication", "other"],
                                        [40, 20, 15, 25])[0]
        title = message = ""
        if rng.random() < (0.75 if score <= 2 else 0.35):
            message = rng.choice(COMMENTS[complaint] if complaint and score <= 3 else COMMENTS["positive"])
            if rng.random() < 0.05:
                message += "\nObrigado."  # embedded newline, like the real file
            if rng.random() < 0.2:
                title = "Recomendo" if score >= 4 else "Problema"
        rc = (when + timedelta(days=rng.randint(10, 40)))
        if rng.random() < 0.99:
            reviews.append([rid(rng), oid, score, title, message,
                            rc.strftime("%Y-%m-%d 00:00:00"),
                            (rc + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")])
        return score, complaint

    for person in people:
        when = start + timedelta(seconds=rng.random() * span)
        score, complaint = make_order(person, when)
        # chance of coming back depends on the experience
        p_back = 0.10 if score >= 4 else 0.04
        if complaint == "late_delivery":
            p_back *= 0.6
        if complaint == "seller_communication":
            p_back *= 0.5
        if rng.random() < p_back:
            later = when + timedelta(days=rng.randint(5, 200))
            if later < end:
                make_order(person, later)

    write("olist_orders_dataset.csv",
          ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
           "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"], orders)
    write("olist_order_items_dataset.csv",
          ["order_id", "order_item_id", "product_id", "seller_id", "shipping_limit_date", "price", "freight_value"], items)
    write("olist_order_payments_dataset.csv",
          ["order_id", "payment_sequential", "payment_type", "payment_installments", "payment_value"], payments)
    write("olist_order_reviews_dataset.csv",
          ["review_id", "order_id", "review_score", "review_comment_title", "review_comment_message",
           "review_creation_date", "review_answer_timestamp"], reviews)
    write("olist_customers_dataset.csv",
          ["customer_id", "customer_unique_id", "customer_zip_code_prefix", "customer_city", "customer_state"], customers)
    write("olist_sellers_dataset.csv",
          ["seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"],
          [[s["id"], s["zip"], f"cidade_{s['state'].lower()}", s["state"]] for s in sellers])
    write("olist_products_dataset.csv",
          ["product_id", "product_category_name", "product_name_lenght", "product_description_lenght",
           "product_photos_qty", "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"],
          [[p["id"], p["cat"], rng.randint(20, 60), rng.randint(100, 2000), rng.randint(1, 6), p["weight"],
            rng.randint(10, 80), rng.randint(5, 50), rng.randint(10, 60)] for p in products])
    geo_rows = []
    for z, (st, lat, lng) in zips.items():
        for _ in range(rng.randint(1, 3)):
            geo_rows.append([z, round(lat + rng.uniform(-0.01, 0.01), 6), round(lng + rng.uniform(-0.01, 0.01), 6),
                             f"cidade_{st.lower()}", st])
    geo_rows.append(["99999", 42.0, -8.0, "fora", "SP"])  # an outlier outside Brazil, filtered in staging
    write("olist_geolocation_dataset.csv",
          ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng", "geolocation_city", "geolocation_state"],
          geo_rows)
    write("product_category_name_translation.csv", ["product_category_name", "product_category_name_english"],
          [[pt, en] for pt, en in CATEGORIES if en], bom=True)
    print(f"\nSynthetic data written to {OUT}. Load it with: python run_all.py --sample")


if __name__ == "__main__":
    main()
