import { gzipSync } from 'node:zlib';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

const limits = [
  { name: 'chat widget', directory: 'apps/chat-widget/dist', limit: 50 * 1024 },
  { name: 'web SDK', directory: 'sdks/web/dist', limit: 5 * 1024 },
];

function javascriptFiles(directory) {
  if (!existsSync(directory)) throw new Error(`Missing build output: ${directory}`);
  return readdirSync(directory, { recursive: true })
    .map((entry) => join(directory, entry))
    .filter((path) => path.endsWith('.js') && statSync(path).isFile());
}

for (const target of limits) {
  const bytes = javascriptFiles(target.directory)
    .reduce((total, path) => total + gzipSync(readFileSync(path)).length, 0);
  const status = bytes <= target.limit ? 'PASS' : 'FAIL';
  console.log(`${status}: ${target.name} gzip=${bytes}B limit=${target.limit}B`);
  if (bytes > target.limit) process.exitCode = 1;
}
