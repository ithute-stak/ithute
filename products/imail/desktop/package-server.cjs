// Next traces the server before startup injection and leaves static files out.
const { cpSync } = require('node:fs');
for (const path of ['.next/server/app/webmail.html', '.next/static', 'public']) {
  cpSync(path, '.next/standalone/' + path, { recursive: true });
}
