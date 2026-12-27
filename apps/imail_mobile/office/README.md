# iMail Office preview

Flutter fetches through the active mailbox attachment endpoint and manages loading, errors and navigation. Only an explicit tap starts a same-origin Web Worker. The worker receives bytes and the expected format, never an account ID, mailbox cookie or document URL. It returns JSON for native Flutter text and grids. The worker is terminated on completion, timeout or dismissal.

The GenOffice source snapshot came from the supplied genoffice-main.zip. The TypeScript sources under src/genoffice retain the upstream file names from packages/zip-gate/src, packages/file-parse/src and packages/xlsx-gateway/src/gateway. Local changes are marked in the affected files. See ../web/office/NOTICE.txt for attribution and licenses. The desktop app, enterprise modules, analytics and AI providers are excluded.

Run npm ci --ignore-scripts, npm run build and npm test in this directory with Node 24 and Python 3. Commit the compiled worker alongside the TypeScript so flutter build web works without Node. No remote scripts or Office services are required at runtime.

The preview is deliberately partial. Word uses paragraphs, headings and tables. Excel shows visible worksheets and saved values with basic date handling. PowerPoint follows visible slide order. No graphics, exact layout, macro execution, remote resources or formula evaluation. Password-protected files, other formats, ZIP64, oversized files and unsupported encodings may require download.

Limits include 8 MiB input, 2048 archive entries, 24 MiB declared total and a 24 MiB read budget with 4 MiB per XML part, 12 seconds per worker and 240,000 text characters. The UI flags truncation. Sheet previews are limited to 20 sheets, 250 rows per sheet and columns A through Z. Presentations are limited to the first 80 slide positions.

## Phase 2 – create and edit a copy

From the right sidebar choose Word, Excel or PowerPoint and use New or Open file. An unclipped attachment preview also offers Edit a copy. Flutter keeps the active edits in memory and asks before discarding changes on in-app back navigation. Save requests a browser download. Confirm the downloaded file before closing or refreshing. This version has no server storage, autosave, collaboration or attachment replacement.

The TypeScript worker uses the GenOffice blank packages in src/templates.ts (base64 snapshots of apps/shell/build/shell-new/blank.docx, blank.xlsx and blank.pptx). It writes fresh XML into trusted templates and checks the result with the preview parser before returning bytes. It never transfers original relationships or active content. Run npm test for create, edit, reopen and invalid input cases.

Word uses plain paragraphs up to 4,000 characters each, including blank lines. Tables import as tab-separated text. Excel supports A1–Z250 per sheet, 512 characters per cell and up to 20 sheets. It converts simple decimal text to numbers, preserves identifiers with leading zeros, imports displayed values and treats typed formulas as literal text. PowerPoint supports a title and up to 99 lines of text on each of 80 slides. Very long text may overflow in presentation software. The preview size and text budgets apply to all formats. Hidden slides, hidden worksheets, hidden rows, layout, images, notes, formatting and formulas are not preserved. These copies are for editing content, not redaction or lossless round trips.

## Phase 3 – formatting, calculations and slide design

These editing features supersede the Phase 2 limitations above. Previews remain text and saved-value views. Open an editable copy to use the new tools.

- Word formats the current or selected paragraphs with bold, italic, underline, highlight, font sizes and colours. Alignment applies document-wide. Import uses the first run of each paragraph and one alignment. Mixed runs, embedded objects, tables and arbitrary layouts do not round-trip.
- Excel recalculates numeric arithmetic (+, -, *, / and parentheses), local references, SUM, AVERAGE, MIN, MAX and COUNT with cell or range arguments. Example: =SUM(A1:A5)*2. Formulas export as real formulas with numeric cached results. The worker uses GenOffice's xlsx-gateway pivot-formula parser and evaluator with bounded local references. Unsupported imports use cached values. New unsupported formulas and cycles prevent export. Calculations use visible imported values, not hidden rows, other sheets or external data. Original string cells beginning with = stay literal until edited.
- PowerPoint supports Paper, Midnight, Sand and Plum themes and stacked, centred and split layouts per slide. The editor previews the design. Exports use native slide backgrounds, shapes and text. iMail reads the design from the slide name. Other slide designs import as text. Check long text for overflow in your presentation application.

## Phase 5 – private cloud documents

Choose Save to cloud once to enable two-second idle autosave for the document. Local files and attachment copies stay local until that choice. From an Office shortcut open Cloud files, then select a file to resume autosave or use Version history to open an older revision as an independent copy. Save the recovered copy explicitly. The normal Save action still downloads a file.

The authenticated API stores up to 100 documents per mailbox and five encrypted revisions per document. Payload limit is 1,500,000 UTF-8 bytes of editable JSON. Titles and editor models are encrypted by the iMail server using the existing secret service. This is not end-to-end encryption. Preserve the existing server encryption key with backups. Hosted scope uses active mailbox ID. External scope includes address, IMAP server, port, security and username. Changing these can change the library. Deletion removes all versions from the active library. Conflicting writes require Save separate copy. Offline changes remain in memory until the server acknowledges a save. A forced close before confirmation can lose pending edits.

Requires the Office schema migration and API before serving this Flutter build. No automatic production migration or deployment.
