import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('./fixtures', import.meta.url));
const mediaTypes = {
  '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript',
  '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.woff2': 'font/woff2',
  '.woff': 'font/woff', '.ico': 'image/x-icon',
};

export async function startServer() {
  const server = createServer(async (request, response) => {
    const route = new URL(request.url, 'http://127.0.0.1').pathname;
    if (!route.startsWith('/fixtures/')) {
      response.writeHead(404).end();
      return;
    }
    const file = resolve(root, decodeURIComponent(route.slice('/fixtures/'.length)));
    if (!file.startsWith(root + sep)) {
      response.writeHead(404).end();
      return;
    }
    try {
      const data = await readFile(file);
      response.writeHead(200, {
        'Content-Type': mediaTypes[extname(file)] ?? 'application/octet-stream',
        'Cache-Control': 'public, max-age=3600',
      });
      response.end(data);
    } catch {
      response.writeHead(404).end();
    }
  });
  await new Promise((ready, failed) => {
    server.once('error', failed);
    server.listen(0, '127.0.0.1', ready);
  });
  return { server, origin: 'http://127.0.0.1:' + server.address().port };
}
