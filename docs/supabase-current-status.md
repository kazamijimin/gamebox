# Supabase Migration: Current Status

## Root Cause

The Flask runtime uses `db_connector.py` and `SUPABASE_DB_URL`, so it connects to Supabase PostgreSQL instead of XAMPP/MySQL.

The storefront was empty because Supabase Storage contained image files while the Supabase `categories`, `product`, and `flash_sales` tables had no matching catalog rows. Storage uploads do not create PostgreSQL records.

## Completed Catalog Migration

`tools/import_mysql_dump_catalog.py` reads the phpMyAdmin export `data (3).sql`, converts its catalog inserts, and upserts them into Supabase. It also converts legacy product-image filenames into public URLs in the `product-images` Storage bucket.

Run it with:

```powershell
.venv\Scripts\python.exe tools\import_mysql_dump_catalog.py "C:\Users\balli\Downloads\FlaskProjectEcom\data (3).sql"
```

The import contains 22 categories and 23 products. The three old flash-sale rows are skipped because they reference products that were deleted before the MySQL export. New flash sales can be created normally in the app.

## Image Flow

New product, profile, seller-ID, and review uploads go directly to Supabase Storage. Templates call `asset_url()`, which accepts either a complete Supabase URL or a Storage object path.

The Storage bucket must remain public for browser images and email images to load.

## Personal Data

This catalog migration intentionally excludes users, passwords, addresses, orders, messages, carts, and reviews. Those records contain account or personal data and need a separate reviewed migration.

## GitHub Security

Do not commit `.env`, the database password, or the Supabase service-role key. Rotate the database password and service-role key that were shared in chat before publishing the repository.
