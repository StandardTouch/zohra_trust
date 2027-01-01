# Isolated development bench (1 January 2027)

Location: `~/Desktop/frappe-bench-v16-dev`. The business bench `frappe-bench-v16` is not used by it.

| Part | Development bench |
|---|---|
| Frappe, ERPNext | Own full copies at `ecba56a120` and `d22758970c`, with the existing local change in ERPNext |
| Python environment | Own copy; no `.pth` file or script names the business bench |
| Assets | Own `sites/assets`, built here |
| Database | Own MariaDB, port 33999, data in `db/` |
| Redis | Own, port 13999 |
| Web | Port 8007 |
| Sites | `zohra-dev.localhost` (tests), `zohra-plain.localhost` (ERPNext without this app) |

Start and stop: `./start.sh`, `./stop.sh`. Commands: `./frappe.sh --site zohra-dev.localhost <command>`.

Verified after the build: 200 built asset files of the business bench have unchanged SHA-256 sums, and the revision and `git status` of its Frappe and ERPNext are unchanged.

Still shared:

- The Git object store of `zohra_trust`: the development copy is a worktree of the repository in the business bench.
- The system Node, Python interpreter, MariaDB and Redis binaries.

The old links are kept in `.shared-links/`. The old site `zohra-v16-test.localhost` is no longer linked here and was not changed by the move.

A new test site needs, beyond the setup wizard: Fiscal Year 2025-2026 and a Trust Name in Trust Settings.
