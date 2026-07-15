import argparse
import os
import re
from pathlib import Path

import psycopg
from dotenv import load_dotenv


TABLES = ("categories", "product", "flash_sales")


def mysql_unescape(value):
    escapes = {
        "0": "\0",
        "b": "\b",
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "Z": "\x1a",
        "'": "'",
        '"': '"',
        "\\": "\\",
    }
    result = []
    index = 0
    while index < len(value):
        if value[index] == "\\" and index + 1 < len(value):
            index += 1
            result.append(escapes.get(value[index], value[index]))
        else:
            result.append(value[index])
        index += 1
    return "".join(result)


def parse_values(text):
    rows = []
    row = []
    token = []
    in_string = False
    escaped = False
    depth = 0

    def finish_value():
        raw = "".join(token).strip()
        token.clear()
        if raw.upper() == "NULL":
            row.append(None)
        elif len(raw) >= 2 and raw[0] == "'" and raw[-1] == "'":
            row.append(mysql_unescape(raw[1:-1]))
        else:
            row.append(raw)

    for char in text.strip():
        if in_string:
            token.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == "'":
                in_string = False
            continue

        if char == "'":
            in_string = True
            token.append(char)
        elif char == "(":
            if depth:
                token.append(char)
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                finish_value()
                rows.append(tuple(row))
                row = []
            else:
                token.append(char)
        elif char == "," and depth == 1:
            finish_value()
        elif depth:
            token.append(char)
    return rows


def extract_table(dump, table):
    pattern = re.compile(
        rf"INSERT INTO `{re.escape(table)}` \((.*?)\) VALUES\s*(.*?);",
        re.DOTALL,
    )
    columns = None
    rows = []
    for match in pattern.finditer(dump):
        current_columns = [part.strip().strip("`") for part in match.group(1).split(",")]
        if columns is not None and columns != current_columns:
            raise RuntimeError(f"Inconsistent columns in {table} inserts")
        columns = current_columns
        rows.extend(parse_values(match.group(2)))
    return columns or [], rows


def storage_url(value, supabase_url, bucket):
    if not value or value.startswith(("http://", "https://")):
        return value
    clean = value.replace("\\", "/").lstrip("/")
    for prefix in ("static/images/", "images/", "static/uploads/", "uploads/"):
        if clean.lower().startswith(prefix):
            clean = clean[len(prefix):]
            break
    return f"{supabase_url}/storage/v1/object/public/{bucket}/{clean}"


def upsert(cursor, table, columns, rows):
    placeholders = ", ".join(["%s"] * len(columns))
    column_sql = ", ".join(f'"{column}"' for column in columns)
    updates = ", ".join(
        f'"{column}" = excluded."{column}"' for column in columns if column != "id"
    )
    query = (
        f'insert into "{table}" ({column_sql}) values ({placeholders}) '
        f'on conflict (id) do update set {updates}'
    )
    cursor.executemany(query, rows)


def reset_sequence(cursor, table):
    cursor.execute(
        "select setval(pg_get_serial_sequence(%s, 'id'), "
        f"coalesce((select max(id) from \"{table}\"), 1), true)",
        (table,),
    )


def main():
    parser = argparse.ArgumentParser(description="Import GameBox catalog data from a MySQL dump.")
    parser.add_argument("dump", type=Path)
    parser.add_argument("--schema-only", action="store_true")
    args = parser.parse_args()

    load_dotenv()
    database_url = os.getenv("SUPABASE_DB_URL")
    supabase_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    bucket = os.getenv("SUPABASE_STORAGE_BUCKET", "product-images")
    if not database_url or not supabase_url:
        raise RuntimeError("SUPABASE_DB_URL and SUPABASE_URL must be set in .env")

    schema = Path("docs/supabase-product-schema.sql").read_text(encoding="utf-8")
    dump = args.dump.read_text(encoding="utf-8", errors="replace")
    extracted = {table: extract_table(dump, table) for table in TABLES}

    product_columns, product_rows = extracted["product"]
    if product_rows:
        product_ids = {row[product_columns.index("id")] for row in product_rows}
        image_index = product_columns.index("product_picture")
        product_rows = [
            tuple(
                storage_url(value, supabase_url, bucket) if index == image_index else value
                for index, value in enumerate(row)
            )
            for row in product_rows
        ]
        extracted["product"] = (product_columns, product_rows)

        flash_columns, flash_rows = extracted["flash_sales"]
        flash_product_index = flash_columns.index("product_id")
        valid_flash_rows = [row for row in flash_rows if row[flash_product_index] in product_ids]
        skipped = len(flash_rows) - len(valid_flash_rows)
        if skipped:
            print(f"Skipped {skipped} orphaned flash-sales with missing products")
        extracted["flash_sales"] = (flash_columns, valid_flash_rows)

    with psycopg.connect(database_url, sslmode="require") as connection:
        with connection.cursor() as cursor:
            cursor.execute(schema)
            if not args.schema_only:
                for table in TABLES:
                    columns, rows = extracted[table]
                    if rows:
                        upsert(cursor, table, columns, rows)
                        reset_sequence(cursor, table)
                        print(f"Imported {len(rows)} rows into {table}")
        connection.commit()


if __name__ == "__main__":
    main()
