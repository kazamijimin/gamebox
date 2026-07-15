const { Client } = require('pg');
require('dotenv').config();

async function main() {
  const client = new Client({
    connectionString: process.env.SUPABASE_DB_URL,
    ssl: { rejectUnauthorized: false },
  });
  await client.connect();
  try {
    for (const table of ['categories', 'product', 'flash_sales']) {
      const { rows } = await client.query(`select count(*)::int as count from ${table}`);
      console.log(`${table}: ${rows[0].count}`);
    }

    const { rows: products } = await client.query(`
      select p.id, p.product_name, p.category_id, c.name as category_name, p.product_picture
      from product p
      left join categories c on p.category_id = c.id
      order by p.id
      limit 10
    `);
    console.log(JSON.stringify(products, null, 2));
  } finally {
    await client.end();
  }
}

main().catch((error) => {
  console.error(error && (error.stack || error.message) ? (error.stack || error.message) : error);
  process.exit(1);
});
