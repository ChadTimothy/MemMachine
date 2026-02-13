# MemMachine Development Guidelines

## Graph Database: FalkorDB Only

**Do NOT develop for Neo4j.** FalkorDB is the only supported graph database backend for MemMachine.

- All new graph store features must target FalkorDB exclusively
- Neo4j code is legacy and scheduled for removal
- Do not add Neo4j-specific logic, tests, or configuration
- When modifying graph store code, only consider FalkorDB compatibility
- FalkorDB named graphs are the isolation mechanism for workspaces

## Architecture Direction

- Workspaces provide secure tenant isolation (separate FalkorDB named graphs)
- Peers (agents and users) are first-class entities with their own API keys
- Peer-specific memory uses observer/observed scoping (Honcho-style information asymmetry)
- Each peer only has access to memories from sessions they participated in
