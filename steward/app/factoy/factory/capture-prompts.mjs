// Loaded only for the Node process running one factory order.
import { mkdirSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';

const order = new URL(import.meta.url).searchParams.get('order');
const home = process.env.DSH_HOME;
const send = globalThis.fetch;
let sequence = 0;

if (home && /^O-[a-f0-9]{16}$/.test(order)) {
  globalThis.fetch = function (url, options) {
    if (options?.method === 'POST' && typeof options.body === 'string' &&
        /\/v1\/(messages|chat\/completions)$/.test(String(url))) {
      try {
        const session = new Headers(options.headers).get('x-deepseek-harness-session-id');
        if (/^session-[a-f0-9-]+$/.test(session)) {
          const dir = join(home, 'factory-prompts', order, session);
          mkdirSync(dir, { recursive: true, mode: 0o700 });
          const file = join(dir, [Date.now(), process.pid, ++sequence].join('-') + '.json.gz');
          const key = process.env.DEEPSEEK_API_KEY;
          const body = key ? options.body.replaceAll(key, '[REDACTED]') : options.body;
          writeFileSync(file + '.tmp', gzipSync(body, { level: 1 }), { mode: 0o600 });
          renameSync(file + '.tmp', file);
        }
      } catch {
        console.error('Factory: unable to save DeepSeek request body');
      }
    }
    return send.apply(this, arguments);
  };
}
