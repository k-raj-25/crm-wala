# Seed data

## gurgaon_societies.csv

Named housing societies and townships in Gurgaon (Gurugram), used by `flask demo-data --only societies` to fill
the demo workspace's Projects and Properties › Map.

- **Source:** OpenStreetMap, © OpenStreetMap contributors, licensed under the Open Database License (ODbL).
  Read from the Overture Maps release 2026-11-18.0 (which carries OSM data with each row's OSM id) for the box
  76.85–77.16 E, 28.33–28.54 N.
- **Rows:** areas mapped as `landuse=residential` with a name, named `place` areas (suburbs/neighbourhoods that are
  societies), and named `building=apartments|residential`. Villages, government sectors, DLF phase blocks, colonies,
  PGs/service apartments and unnamed or code-only blocks (e.g. "D-7", "Tower B") were left out by hand, and the same
  society mapped twice was kept once. A few obvious typos were fixed ("The Plam Drive" → "The Palm Drive").
- **Columns:** `name`, `developer` (only when the name itself starts with the builder's name, e.g. "Vipul Greens";
  blank otherwise, never guessed), `sector` (the OSM sector area the society sits in, blank when none),
  `latitude`/`longitude` (a point inside the mapped area), `osm_id` (`w…` way, `r…` relation, `n…` node).
- Societies not mapped in OpenStreetMap are not in the list; add them by hand or with Import.
