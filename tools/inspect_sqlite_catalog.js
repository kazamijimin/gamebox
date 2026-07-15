const sqlite3 = require('sqlite3');
const { open } = require('sqlite');

async function inspectDatabase(filename) {
  const db = await open({
    filename,
    driver: sqlite3.Database,
  });

  try {
    const tables = await db.all(
      "select name from sqlite_master where type = 'table' order by name"
    );
    console.log(`\n${filename}`);
    console.log(`tables: ${tables.map((table) => table.name).join(', ') || '(none)'}`);

    for (const table of tables) {
      const count = await db.get(`select count(*) as count from "${table.name}"`);
      console.log(`${table.name}: ${count.count} rows`);
    }

    if (tables.some((table) => table.name === 'product')) {
      const products = await db.all('select * from product limit 5');
      console.log('sample products:');
      console.log(JSON.stringify(products, null, 2));
    }
  } finally {
    await db.close();
  }
}

async function main() {
  for (const filename of ['instance/database.db', 'instance/database.sql']) {
    try {
      await inspectDatabase(filename);
    } catch (error) {
      console.error(`\n${filename}`);
      console.error(error && error.message ? error.message : error);
    }
  }
}

main().catch((error) => {
  console.error(error && (error.stack || error.message) ? (error.stack || error.message) : error);
  process.exit(1);
});
