import csv
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv


load_dotenv()

EXPORT_DIR = Path("exports")
PRODUCT_COLUMNS = [
    "id",
    "product_name",
    "current_price",
    "previous_price",
    "in_stock",
    "product_picture",
    "flash_sale",
    "date_added",
    "description",
    "user_id",
    "category_id",
]
CATEGORY_COLUMNS = ["id", "name"]


def require_database_url():
    database_url = os.getenv("SUPABASE_DB_URL")
    if not database_url or "[PASSWORD]" in database_url or "[HOST]" in database_url:
        raise RuntimeError(
            "Set SUPABASE_DB_URL in .env to your Supabase PostgreSQL connection string."
        )
    return database_url


def read_csv(path):
    with path.open("r", newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def clean_row(row):
    cleaned = {}
    for key, value in row.items():
        cleaned[key] = None if value == "" else value
    return cleaned


def upsert_rows(cursor, table_name, columns, rows):
    if not rows:
        return 0

    placeholders = ", ".join(["%s"] * len(columns))
    column_list = ", ".join(columns)
    update_columns = [column for column in columns if column != "id"]
    update_clause = ", ".join(
        f"{column} = EXCLUDED.{column}" for column in update_columns
    )
    query = f"""
        INSERT INTO {table_name} ({column_list})
        VALUES ({placeholders})
        ON CONFLICT (id) DO UPDATE SET {update_clause}
    """

    values = [
        tuple(clean_row(row).get(column) for column in columns)
        for row in rows
    ]
    cursor.executemany(query, values)
    return len(rows)


def reset_sequence(cursor, table_name):
    cursor.execute(
        """
        SELECT setval(
            pg_get_serial_sequence(%s, 'id'),
            COALESCE((SELECT MAX(id) FROM """ + table_name + """), 1),
            true
        )
        """,
        (table_name,),
    )


def main():
    database_url = require_database_url()
    categories_path = EXPORT_DIR / "categories.csv"
    products_path = EXPORT_DIR / "products.csv"

    if not categories_path.exists() or not products_path.exists():
        raise RuntimeError(
            "Place categories.csv and products.csv in the exports directory first."
        )

    categories = read_csv(categories_path)
    products = read_csv(products_path)

    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            category_count = upsert_rows(cursor, "categories", CATEGORY_COLUMNS, categories)
            product_count = upsert_rows(cursor, "product", PRODUCT_COLUMNS, products)
            reset_sequence(cursor, "categories")
            reset_sequence(cursor, "product")
        connection.commit()

    print(f"Imported {category_count} categories into Supabase")
    print(f"Imported {product_count} products into Supabase")


if __name__ == "__main__":
    main()
