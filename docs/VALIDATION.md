# Preview validation

Checked on Windows with Python 3.13 and PySide6 6.11.2 on 2026-12-03.

- Python suite: 121 tests, OK; 3 symlink tests skipped because the environment does not grant the required symlink privileges.
- Neutral project creation, ZIP import, both catalog updates, manual-brief protection, failure rollback, independent statuses and relocation to a path containing Unicode/spaces are covered by the suite.
- Node.js DOM simulation: overview, sections, build details, provenance, AI documents, favorites, search and folder navigation passed. This is a simulation, not a browser rendering test.
- Official Skill quick validator: passed. PyYAML was used only for validation; the core toolkit does not require it.
- Synthetic demo registry and selected-source/context hashes agree. No sample application execution or acceptance is claimed.
- Native Qt window: overview, gallery SVG previews, record details, favorites and RU/EN switching were exercised on Windows. The window closed with exit code 0 and no profile-lifetime warnings. README screenshots are from that window.
- Public-distribution scan checks Python syntax, local Markdown links and obvious personal paths/token patterns. This scan does not guarantee discovery of every possible secret.

The packaged Skill was extracted outside the source checkout and created a new project in a Unicode/spaces path. That project and the extracted demo both passed context checks and rebuilt their modern catalogs. ZIP integrity and SHA-256 sums were checked. GitHub CI results are recorded separately when completed. The configured Linux/macOS jobs are not a claim of native GUI validation on those systems. No standalone executable or power-loss durability guarantee is included.
