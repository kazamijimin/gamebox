const { createClient } = require('@supabase/supabase-js');
require('dotenv').config();

const bucket = process.env.SUPABASE_STORAGE_BUCKET || 'product-images';

function requiredEnv(name) {
  const value = process.env[name];
  if (!value) {
    throw new Error(`${name} is required.`);
  }
  return value;
}

async function listRecursive(supabase, prefix = '') {
  const { data, error } = await supabase.storage.from(bucket).list(prefix, {
    limit: 1000,
    sortBy: { column: 'name', order: 'asc' },
  });
  if (error) throw error;

  const files = [];
  for (const item of data || []) {
    const fullPath = prefix ? `${prefix}/${item.name}` : item.name;
    if (item.metadata) {
      files.push(fullPath);
    } else {
      files.push(...await listRecursive(supabase, fullPath));
    }
  }
  return files;
}

async function main() {
  const supabase = createClient(
    requiredEnv('SUPABASE_URL'),
    requiredEnv('SUPABASE_SERVICE_ROLE_KEY')
  );
  const files = await listRecursive(supabase);
  const categories = files.filter((file) => file.startsWith('categories/'));
  const reviews = files.filter((file) => file.startsWith('reviews/'));

  console.log(`bucket: ${bucket}`);
  console.log(`total files: ${files.length}`);
  console.log(`categories: ${categories.length}`);
  console.log(`reviews: ${reviews.length}`);
  if (categories.length) {
    console.log('category samples:');
    categories.slice(0, 10).forEach((file) => console.log(`- ${file}`));
  }
  if (reviews.length) {
    console.log('review samples:');
    reviews.slice(0, 10).forEach((file) => console.log(`- ${file}`));
  }
}

main().catch((error) => {
  console.error(error && (error.stack || error.message) ? (error.stack || error.message) : error);
  process.exit(1);
});
