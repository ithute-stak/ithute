// Only change the pre-rendered mailbox document. Leave the Next bundles,
// route payload, client navigations and all other pages alone.
const fs = require('node:fs');
const file = '.next/server/app/webmail.html';
const script = fs.readFileSync('fast-start.js', 'utf8');
const html = fs.readFileSync(file, 'utf8');
const styles = '<link rel="stylesheet"';
if (!html.includes(styles) || !html.includes('id="imail-fast"') || script.includes('</script')) {
  throw Error('Unexpected webmail build output');
}
// Keep the critical path independent of the global dashboard stylesheets.
const optimized = html.replaceAll(styles, styles + ' media="print" onload="this.removeAttribute(\'media\')"')
  .replace(/<meta name="viewport"[^>]*>/, tag => tag + '<script>' + script + '</script>');
fs.writeFileSync(file, optimized);
