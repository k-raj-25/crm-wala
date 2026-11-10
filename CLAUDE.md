# CRM Wala

## Keep the flow map current

`docs/flow-map/CRM-Wala-Flow-Map.html` is the plain-English map of how the whole CRM works, and it gets shared with people outside the team. Any PR that adds a feature or changes how one works must update the map in the same PR:

- edit the diagrams or text in `docs/flow-map/*.py`;
- add a line to `CHANGES` and bump `UPDATED`;
- rebuild with `python3 docs/flow-map/build.py` and commit the regenerated HTML.

See `docs/flow-map/README.md` for details.

## Keep the Help guide current

The in-app Help page (`/app/help`) and its chat answer only from `backend/app/services/help_guide.py`. When a PR adds a feature or changes a screen, button name or who can do something, update or add the matching article there in the same PR, so Help never describes the CRM wrongly.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
