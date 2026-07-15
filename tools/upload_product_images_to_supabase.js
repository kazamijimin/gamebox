const fs = require('fs');
const path = require('path');
const { createClient } = require('@supabase/supabase-js');
const { Client } = require('pg');
require('dotenv').config();

const bucket = process.env.SUPABASE_STORAGE_BUCKET || 'product-images';

function requiredEnv(name) {
  const value = process.env[name];
  if (!value) {
    throw new Error(`${name} is required.`);
  }
  return value;
}

function contentTypeFor(filename) {
  const ext = path.extname(filename).toLowerCase();
  if (ext === '.png') return 'image/png';
  if (ext === '.gif') return 'image/gif';
  if (ext === '.webp') return 'image/webp';
  return 'image/jpeg';
}

function isRemoteUrl(value) {
  return /^https?:\/\//i.test(value || '');
}

function walkFiles(directory) {
  if (!fs.existsSync(directory)) {
    return [];
  }

  const entries = fs.readdirSync(directory, { withFileTypes: true });
  const files = [];
  for (const entry of entries) {
    const fullPath = path.join(directory, entry.name);
    if (entry.isDirectory()) {
      files.push(...walkFiles(fullPath));
    } else if (entry.isFile()) {
      files.push(fullPath);
    }
  }
  return files;
}

async function ensureBucket(supabase) {
  const { data: buckets, error } = await supabase.storage.listBuckets();
  if (error) throw error;

  if (!buckets.some((item) => item.name === bucket)) {
    const { error: createError } = await supabase.storage.createBucket(bucket, {
      public: true,
    });
    if (createError) throw createError;
  }
}

async function main() {
  const supabaseUrl = requiredEnv('SUPABASE_URL');
  const serviceRoleKey = requiredEnv('SUPABASE_SERVICE_ROLE_KEY');
  const databaseUrl = requiredEnv('SUPABASE_DB_URL');
  const supabase = createClient(supabaseUrl, serviceRoleKey);
  const pgClient = new Client({
    connectionString: databaseUrl,
    ssl: { rejectUnauthorized: false },
  });

  await ensureBucket(supabase);
  await pgClient.connect();

  try {
    const localRoot = path.join(__dirname, '..', 'static', 'images');
    const files = walkFiles(localRoot);
    let uploaded = 0;
    const publicUrls = new Map();

    for (const localPath of files) {
      const storagePath = path
        .relative(localRoot, localPath)
        .replace(/\\/g, '/');
      const file = fs.readFileSync(localPath);
      const { error: uploadError } = await supabase.storage
        .from(bucket)
        .upload(storagePath, file, {
          contentType: contentTypeFor(localPath),
          upsert: true,
        });

      if (uploadError) throw uploadError;

      const { data } = supabase.storage.from(bucket).getPublicUrl(storagePath);
      publicUrls.set(storagePath, data.publicUrl);
      publicUrls.set(path.basename(storagePath), data.publicUrl);
      uploaded += 1;
    }

    const { rows: products } = await pgClient.query(
      'select id, product_picture from product where product_picture is not null'
    );
    let updatedProducts = 0;
    for (const product of products) {
      if (!product.product_picture || isRemoteUrl(product.product_picture)) {
        continue;
      }
      const normalized = product.product_picture.replace(/\\/g, '/').replace(/^images\//, '');
      const publicUrl = publicUrls.get(normalized) || publicUrls.get(path.basename(normalized));
      if (!publicUrl) {
        console.warn(`No uploaded image matched product ${product.id}: ${product.product_picture}`);
        continue;
      }
      await pgClient.query('update product set product_picture = $1 where id = $2', [
        publicUrl,
        product.id,
      ]);
      updatedProducts += 1;
    }

    console.log(`Uploaded ${uploaded} files from static/images to Supabase Storage.`);
    console.log(`Updated ${updatedProducts} product image references.`);
  } finally {
    await pgClient.end();
  }
}

main().catch((error) => {
  console.error(error && (error.stack || error.message) ? (error.stack || error.message) : error);
  process.exit(1);
});
