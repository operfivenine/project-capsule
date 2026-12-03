# Architecture

`capsule.json` schema 0.1 is the canonical registry. Original files live alongside it; metadata refers to relative paths and stable IDs.

- `capsule.py`: validation, physical-link augmentation, hash audit and the classic `INDEX.html` renderer.
- `build_library.py` + `templates/library.html`: modern standalone `LIBRARY.html`; inline JSON and script, no external assets required by the UI.
- `catalog_view.py`: presentation settings and a read-only proposal for readable historical labels.
- `brief.py`: two short registry-backed entry documents, a freshness certificate and ordinary-error rollback. It renders explicit metadata; it does not infer architecture, current versions or acceptance.
- `check_context.py`: entry-document and optional selected-source-map checks.
- `importer.py`, `metadata.py`: preview/confirmation workflows; new records preserve history.
- `workflow.py`, `knowledge.py`, `intelligence.py`, legacy `context.py`: opt-in operations, reviewed knowledge and proposals. The legacy context helper does not replace the required brief reconciliation.
- `library_window.py`: optional PySide6 window. Native navigation and requests are limited to local project files; executable/script links are revealed instead of launched.

The complete Skill release packages the stdlib tools and templates under its `runtime/`. The source repository keeps one authoritative copy of those files and generates the Skill artifact during packaging.

No background service, account backend or chat-history scraper is shipped. Conversation review is performed by the host agent with its available connectors or user-provided exports.

Generated project tooling is intentionally copied into an archive for portability. The checked-in demo omits duplicated tools/templates from Git; the downloadable Demo ZIP includes them.
