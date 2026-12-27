# iMail Office preview

Flutter fetches through the active mailbox attachment endpoint and manages loading, errors and navigation. Only an explicit tap starts a same-origin Web Worker. The worker receives bytes and the expected format, never an account ID, mailbox cookie or document URL. It returns JSON for native Flutter text and grids. The worker is terminated on completion, timeout or dismissal.

The GenOffice source snapshot came from the supplied genoffice-main.zip. The TypeScript sources under src/genoffice retain the upstream file names from packages/zip-gate/src, packages/file-parse/src and packages/xlsx-gateway/src/gateway. Local changes are marked in the affected files. See ../web/office/NOTICE.txt for attribution and licenses. The desktop app, enterprise modules, analytics and AI providers are excluded.

Run npm ci --ignore-scripts, npm run build and npm test in this directory with Node 24 and Python 3. Commit the compiled worker alongside the TypeScript so flutter build web works without Node. No remote scripts or Office services are required at runtime.

The preview is deliberately partial. Word uses paragraphs, headings and tables. Excel shows visible worksheets and saved values with basic date handling. PowerPoint follows visible slide order. No graphics, exact layout, macro execution, remote resources or formula evaluation. Password-protected files, other formats, ZIP64, oversized files and unsupported encodings may require download.

Limits include 8 MiB input, 2048 archive entries, 24 MiB declared total and a 24 MiB read budget with 4 MiB per XML part, 12 seconds per worker and 240,000 text characters. The UI flags truncation. Sheet previews are limited to 20 sheets, 250 rows per sheet and columns A through Z. Presentations are limited to the first 80 slide positions.
