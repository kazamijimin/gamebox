const fs = require('fs');
const path = require('path');
const { Client } = require('pg');
require('dotenv').config();

const categoryNames = [
  'Action',
  'ActionRPG',
  'Adult',
  'Adventure',
  'Anime',
  'Arcade',
  'Card',
  'Casual',
  'Fighting',
  'FPS',
  'Hack',
  'Hidden',
  'Horror',
  'JRPG',
  'Metroidvania',
  'Mystery',
  'OpenWorld',
  'Platformer',
  'RPG',
  'RTS',
  'SciFi',
  'Space',
  'Strategy',
];

const excludedPatterns = [
  /^default/i,
  /^profile_/i,
  /^1024px-UMID/i,
  /^gcash/i,
  /^gotyme/i,
  /^mastercard/i,
  /^paypal/i,
  /^visa/i,
  /^save/i,
  /^sda_page/i,
  /^Screenshot/i,
  /^WIN_/i,
  /^received_/i,
];

function titleFromFilename(filename) {
  const base = path.basename(filename, path.extname(filename));
  return base
    .replace(/^product_\d+_\d+$/i, 'Game Product')
    .replace(/[_-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function isCatalogImage(filename) {
  const ext = path.extname(filename).toLowerCase();
  if (!['.jpg', '.jpeg', '.png', '.gif', '.webp'].includes(ext)) {
    return false;
  }
  return !excludedPatterns.some((pattern) => pattern.test(filename));
}

async function main() {
  const client = new Client({
    connectionString: process.env.SUPABASE_DB_URL,
    ssl: { rejectUnauthorized: false },
  });
  await client.connect();

  try {
    await client.query('begin');

    const categoryIds = [];
    for (const name of categoryNames) {
      const { rows } = await client.query(
        `
          insert into categories (name)
          values ($1)
          on conflict do nothing
          returning id
        `,
        [name]
      );
      if (rows[0]) {
        categoryIds.push(rows[0].id);
      } else {
        const existing = await client.query('select id from categories where name = $1', [name]);
        categoryIds.push(existing.rows[0].id);
      }
    }

    const imageRoot = path.join(__dirname, '..', 'static', 'images');
    const files = fs
      .readdirSync(imageRoot, { withFileTypes: true })
      .filter((entry) => entry.isFile() && isCatalogImage(entry.name))
      .map((entry) => entry.name)
      .sort((a, b) => a.localeCompare(b));

    let inserted = 0;
    let featuredAssigned = 0;

    for (const [index, filename] of files.entries()) {
      const title = titleFromFilename(filename);
      const categoryId = categoryIds[index % categoryIds.length];
      const price = index % 7 === 0 ? 0 : Number((9.99 + (index % 10) * 3).toFixed(2));
      const previousPrice = price === 0 ? 0 : Number((price + 10).toFixed(2));
      const isFeatured = featuredAssigned < 8;
      if (isFeatured) featuredAssigned += 1;

      await client.query(
        `
          insert into product (
            product_name,
            current_price,
            previous_price,
            in_stock,
            product_picture,
            flash_sale,
            date_added,
            description,
            user_id,
            is_featured,
            category_id
          )
          values ($1, $2, $3, $4, $5, $6, now(), $7, null, $8, $9)
        `,
        [
          title || `Game ${index + 1}`,
          price,
          previousPrice,
          25,
          filename,
          'no',
          `${title || 'This game'} is part of the GameBox catalog.`,
          isFeatured,
          categoryId,
        ]
      );
      inserted += 1;
    }

    await client.query('commit');
    console.log(`Seeded ${categoryIds.length} categories.`);
    console.log(`Seeded ${inserted} products from static/images.`);
  } catch (error) {
    await client.query('rollback').catch(() => {});
    throw error;
  } finally {
    await client.end();
  }
}

main().catch((error) => {
  console.error(error && (error.stack || error.message) ? (error.stack || error.message) : error);
  process.exit(1);
});
