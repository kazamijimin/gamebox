# GameBox Flask Ecommerce Project

GameBox is a Flask ecommerce marketplace for digital game products. It includes user accounts, seller dashboards, product listings, carts, wishlists, order tracking, reviews, invoices, email notifications, and admin pages.

## Current Project State

The application is currently built as a single Flask app in `app.py`.

Main technologies used:

- Flask
- Flask-Login
- Flask-Mail
- Flask-SocketIO
- Flask-Dance for Google and Facebook login
- Supabase PostgreSQL through `psycopg`
- Pandas for CSV product upload
- FPDF and Pillow for invoice generation
- Bootstrap Icons through npm

The app now reads the Supabase/PostgreSQL connection from environment variables:

```env
SUPABASE_DB_URL=postgresql://postgres:YOUR_PASSWORD@db.zstlheggyoovmkjpegpn.supabase.co:5432/postgres
```

Product images should be moved to Supabase Storage. Existing local files under `static/images` can be uploaded with the migration helper after products exist in Supabase.

## Important Before Pushing To GitHub

Do not push the project publicly in its current state without cleanup.

The current `app.py` contains secrets and local-only configuration, including:

- Flask secret key
- Gmail app password
- Google OAuth client secret
- Facebook OAuth client secret
- Local database credentials

These should be moved to environment variables before publishing.

Recommended files to avoid committing:

- `node_modules/`
- `venv/`
- `.idea/`
- `instance/*.db`
- `instance/*.sql`
- `.env`
- generated invoices in `static/invoices/`
- temporary uploaded private verification files

## Local Setup Notes

This project includes `requirements.txt` so other machines can install the Python dependencies.

Expected Python packages include:

- Flask
- flask-login
- flask-mail
- flask-dance
- flask-socketio
- pandas
- requests
- fpdf
- Pillow
- psycopg
- python-dotenv

## Database

The current application still uses raw SQL queries. The local database connector sends those queries to Supabase PostgreSQL and translates a few legacy SQL patterns while the codebase is being cleaned up.

```sql
WHERE id = %s
```

Important tables referenced by the app include:

- `users`
- `product`
- `categories`
- `cart`
- `order`
- `wishlist`
- `reviews`
- `messages`
- `flash_sales`
- `payouts`

See [docs/supabase-migration-plan.md](docs/supabase-migration-plan.md) for the remaining Supabase cleanup work.

## Supabase Migration Summary

Supabase is the target runtime database. The publishable key is not enough for server-side database migration.

Needed from Supabase:

- Project URL
- Database password or full PostgreSQL connection string
- Service role key only if using Supabase REST/storage admin operations from the backend

The safer target architecture is:

- PostgreSQL database in Supabase for relational data
- Supabase Storage for product images and seller verification files
- Environment variables for all credentials

Product/category CSV import helpers are included if you have product data in CSV form:

```powershell
python tools/import_supabase_catalog.py
```

The import script requires `SUPABASE_DB_URL` in `.env`.

If Python is not available, Node-based migration scripts are also included:

```powershell
node tools/create_supabase_schema.js
node tools/upload_product_images_to_supabase.js
```

## Recommended Next Steps

1. Add `.gitignore`.
2. Add `requirements.txt`.
3. Move secrets into `.env`.
4. Import products into Supabase from a valid source file/export.
5. Move product images to Supabase Storage.
6. Expand the Supabase schema for the remaining app tables.
7. Test product listing, cart, checkout, seller dashboard, and admin flows.
