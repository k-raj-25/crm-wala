# CRM Wala flow map

`CRM-Wala-Flow-Map.html` explains the whole CRM in plain English. It starts with one overview diagram, then has a diagram for each area. It is a single file with every diagram drawn inline, so it can be downloaded, opened in any browser and shared. Nothing else is needed.

**Keep it current.** Any change that adds or changes a feature also updates this map in the same PR.

## Files

| File | What it holds |
| --- | --- |
| `overview.py` | the big overview diagram |
| `details.py` | one function per area diagram |
| `build.py` | the page text: sections, roles table, Do this next list, menu map, Coming next, Not verified and the change log |
| `lib.py` | SVG helpers and `UPDATED`, the date shown on the page |

## Updating it

1. Change the diagram or the text in the files above.
2. Add a line to `CHANGES` in `build.py` and bump `UPDATED` in `lib.py`.
3. If an open PR from "Coming next" (`PENDING` in `build.py`) has merged, take it off that list and draw it into the flow.
4. Rebuild the page and check it in both light and dark:

```bash
python3 docs/flow-map/build.py                  # writes docs/flow-map/CRM-Wala-Flow-Map.html
node docs/flow-map/export-png.js                # optional: overview as crm-flow-overview.png
```

The build needs only Python 3, with no packages to install. The PNG export needs Playwright with Chromium.

Every colour comes from CSS tokens on the page, so the diagrams follow the light or dark theme of whoever opens the file.
