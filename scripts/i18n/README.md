# Languages

The CRM's screens are written in English. Each other language is one JSON file that maps the English text to its translation.
Anything missing simply shows in English, so a new screen never breaks a language; it just shows English until translated.

| What | Where |
|---|---|
| Screens (web app) | `apps/web/src/lib/i18n/locales/<code>.json` |
| Help guide and training tutorials (written by the server) | `backend/app/i18n/locales/<code>.json` |
| List of languages | `apps/web/src/lib/i18n/languages.ts` and `backend/app/services/language.py` |

Languages today: English (`en`, the source), Hindi (`hi`), Hinglish (`hi-Latn`, Hindi in English letters) and Punjabi (`pa`, Gurmukhi).

## How the web app translates

`apps/web/src/lib/i18n/dom.ts` watches the page and swaps English text, placeholders, tooltips and screen-reader labels for the
translation as React puts them on screen. Screens don't need changing to be translated. Things to know when writing screens:

- **Mark what people typed with `translate="no"`**: notes, WhatsApp and email bodies, AI answers. Names and numbers are left
  alone anyway because they aren't in the files.
- **Text with blanks**: a key like `"{0} of {1} free"` matches any text of that shape, and the words filling a blank are
  translated too when they are known (`"Held"` inside `"{0} is now {1}"`). A translation may drop an English-only blank such as
  the plural `s` in `"{0} lead{1}"`, but must never add one.
- **Sentences split by markup** (`<b>3</b> leads need you`) are joined and looked up whole when every child is plain text;
  otherwise each piece is looked up on its own, so keep sentences in one piece where you can.
- **Dates** keep the Indian day-month-year order and English digits; only day and month names change (`Monday`, `Oct`).
  Amounts keep `₹` and Indian grouping (`₹1,25,000`).
- Emails and WhatsApp messages the server sends to clients are never translated.

## Adding or fixing text

1. Write the English in the screen as usual.
2. Add `"English text": "translation"` to each language file (keys sorted; one entry per line is fine).
3. Check how it will look: `node scripts/i18n/try.mjs hi "Your English text"`.
4. See what is still missing: `python3 scripts/i18n/check.py` (add `--list` for the texts).
   Hinglish leaves words people already say in English (Leads, Settings) out on purpose, so it always lists more.

For the Help guide, edit `backend/app/services/help_guide.py`, then add the new sentences to `backend/app/i18n/locales/*.json`.
`backend/tests/test_language.py` fails if a Help article's title or summary has no Hindi or Punjabi version.

## Adding a language

1. Add it to `LANGUAGES` and `LOADERS` in `apps/web/src/lib/i18n/languages.ts`, and to `LANGUAGES` in
   `backend/app/services/language.py` and the `Lang` type in `backend/app/api/v1/language.py`.
2. Create `apps/web/src/lib/i18n/locales/<code>.json` and `backend/app/i18n/locales/<code>.json` (copy `hi.json` and translate).
3. If it uses a new script, add its Noto Sans font in `packages/ui/src/styles.css` (as Devanagari and Gurmukhi are), and add its
   `lang` to the line-height rule there if its letters reach above and below the line.
4. Each language file is loaded only by people who pick that language, so adding one doesn't slow anyone else down.
