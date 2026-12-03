# Preview validation

Checked on Windows with Python 3.13 and PySide6 6.11.2 on 2026-12-03.

- Python suite: 122 tests, OK; 4 symlink tests skipped because the environment does not grant the required symlink privileges.
- Neutral project creation, ZIP import, both catalog updates, manual-brief protection, failure rollback, independent statuses and relocation to a path containing Unicode/spaces are covered by the suite.
- Node.js DOM simulation: overview, sections, build details, provenance, AI documents, favorites, search and folder navigation passed. This is a simulation, not a browser rendering test.
- Official Skill quick validator: passed. PyYAML was used only for validation; the core toolkit does not require it.
- Synthetic demo registry and selected-source/context hashes agree. No sample application execution or acceptance is claimed.
- Native Qt window: overview, gallery SVG previews, record details, favorites and RU/EN switching were exercised on Windows. Language and favorites persisted after restart. The window closed with exit code 0 and no profile-lifetime warnings. README screenshots are from that window.
- Public-distribution scan checks Python syntax, local Markdown links and obvious personal paths/token patterns. This scan does not guarantee discovery of every possible secret.

The packaged Skill was extracted outside the source checkout and created a new project in a Unicode/spaces path. That project and the extracted demo both passed context checks and rebuilt their modern catalogs. ZIP integrity and SHA-256 sums were checked. GitHub CI passed all six OS/Python jobs (Windows, macOS, Linux; Python 3.10/3.13) for core commit `83d0cbab58409668504e2c2d29ee2a84764dc3a2`: [run 2](https://github.com/operfivenine/project-capsule/actions/runs/47069688539). The first run exposed a canonical-path comparison bug in optional workflow logging; the fix and a directory-alias regression test are included. The successful core jobs are not a claim of native GUI validation on Linux/macOS. No standalone executable or power-loss durability guarantee is included.
