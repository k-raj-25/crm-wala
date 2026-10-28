# CRM Wala

## Keep the flow map current

`docs/flow-map/CRM-Wala-Flow-Map.html` is the plain-English map of how the whole CRM works, and it gets shared with people outside the team. Any PR that adds a feature or changes how one works must update the map in the same PR:

- edit the diagrams or text in `docs/flow-map/*.py`;
- add a line to `CHANGES` and bump `UPDATED`;
- rebuild with `python3 docs/flow-map/build.py` and commit the regenerated HTML.

See `docs/flow-map/README.md` for details.
