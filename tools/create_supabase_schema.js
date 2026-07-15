const fs = require('fs');
const path = require('path');
const { Client } = require('pg');
require('dotenv').config();

async function main() {
  const connectionString = process.env.SUPABASE_DB_URL;
  if (!connectionString || connectionString.includes('[YOUR-PASSWORD]')) {
    throw new Error('Set SUPABASE_DB_URL in .env before running this script.');
  }

  const schemaPath = path.join(__dirname, '..', 'docs', 'supabase-product-schema.sql');
  const sql = fs.readFileSync(schemaPath, 'utf8');
  const client = new Client({
    connectionString,
    ssl: { rejectUnauthorized: false },
  });

  await client.connect();
  try {
    await client.query(sql);
    console.log('Created/verified Supabase product and categories tables.');
  } finally {
    await client.end();
  }
}

main().catch((error) => {
  console.error(error && (error.stack || error.message) ? (error.stack || error.message) : error);
  process.exit(1);
});
