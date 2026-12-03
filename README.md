<p align="center"><img src="skill/project-capsule/assets/capsule.svg" width="64" alt="Project Capsule"></p>

# Project Capsule

**A portable application archive for people and AI.**

[Русский](README.ru.md) · [Demo](examples/Lumen-Desk/LIBRARY.html) · [Releases](https://github.com/operfivenine/project-capsule/releases) · [MIT](LICENSE)

Project Capsule keeps versions, source snapshots, packages, documentation and reviewed project context together. Browse an offline library, then give another AI the same folder and two concise entry documents.

**1.0.0-preview.1 — first public Preview.** The toolkit is not a build service, a backup system or proof that archived software works.

![Project overview — synthetic Lumen Desk demo](assets/screenshots/overview-en.jpg)

## What is included

- **AI Skill:** archive organization, meaningful version labels, source provenance and scoped conclusions from available conversations.
- **Offline library:** search, folder tree, builds, configurable collections, galleries, details, favorites and RU/EN.
- **Two entry documents:** `PROJECT_STATE.md` and `SOURCE_MAP.md`, with freshness checks after registry changes.
- **Python tools:** project creation, safe ZIP preview/import, metadata review, audit, selective handoff and optional operation history.
- **Optional desktop window:** a Python/PySide6 viewer. A standalone EXE is not included in this Preview.

## Try the demo

Download the repository or a release ZIP and open `examples/Lumen-Desk/LIBRARY.html` in a browser. The demo is fictional and contains no personal project files. GitHub's file viewer does not run the HTML application; download it first.

For a complete, independently editable demo folder, use the Demo ZIP from Releases. Its toolchain is included. The source checkout also supplies the tools at repository root.

## Create a capsule

Core tools require **Python 3.10+** and its standard library. No pip packages are needed for creation, import or browser viewing.

```sh
python -B tools/new_project.py ../My-Capsule --name "My application" --language en
```

Open `../My-Capsule/LIBRARY.html`. The generated folder contains the templates, tools, Skill and entry documents it needs. Keep your archive outside this product repository.

To preview and then explicitly import a ZIP:

```sh
python -B ../My-Capsule/tools/importer.py preview package.zip --manifest ../My-Capsule/capsule.json
python -B ../My-Capsule/tools/importer.py import package.zip --manifest ../My-Capsule/capsule.json --yes
```

Imports and metadata changes update both catalog views. They do **not** accept releases or confirm that code works. `Archive and library` contains imported materials; no project-specific Themes section is forced on a new project.

## Finish an update

The operator/AI reconciles explicit `project.baseline` and `project.brief` fields in `capsule.json`: stage, environment, next step and known issues. They are declarations with sources, not guesses from the largest version number.

```sh
python -B ../My-Capsule/tools/brief.py preview --project ../My-Capsule
python -B ../My-Capsule/tools/brief.py refresh --project ../My-Capsule --yes
python -B ../My-Capsule/tools/check_context.py --root ../My-Capsule
```

A registry change makes the context freshness certificate stale; the library shows a warning until the brief is reconciled. Handwritten documents and manual edits are protected from silent replacement. See [the context workflow](docs/CONTEXT.md).

## Install the Skill

Download the **Skill ZIP** from Releases and extract its `project-capsule` directory into your agent's personal skills directory. This release bundle includes a small stdlib runtime; Python is installed separately. Invocation and discovery depend on the host agent. You can also explicitly tell any AI to read `ai/SKILL.md` in an existing capsule.

The complete installed Skill can create a project with:

```sh
python <skill-directory>/scripts/create_capsule.py <destination> --name "My application"
```

A checkout installation uses the repository tools instead. The Skill searches only conversations that the host actually exposes; the toolkit itself cannot retrieve an account's chat history.

## Optional desktop window

```sh
python -m pip install -r requirements-desktop.txt
python -B tools/library_window.py --project examples/Lumen-Desk
```

Within a generated project, use `OPEN_LIBRARY.bat` or `OPEN_LIBRARY.sh` after installing the desktop dependency. F5/Ctrl+R reload; Alt+Left/Right navigate. The separate `capsule_gui.py` manager provides import/metadata dialogs when Python Tkinter is available. The modern library is a viewer, not a full editor.

![Preset gallery — synthetic demo](assets/screenshots/gallery-en.jpg)

## Portability and scope

- Capsule files and selected-source maps use relative paths. Reinstall dependencies from recorded requirements rather than copying environments and caches.
- Favorites, interface language and local section edits are device-local. `catalog-view.json` is the portable configuration.
- A source map records logical paths, layers and hashes; it does not guarantee a reproducible build.
- A conversation acknowledgement is interpreted in its scenario and version. Known issues and untested areas remain visible.
- Workflow logging is optional and off by default. Import/metadata provenance still records archive operations.
- No imported code is run during preview/import. Explicit `workflow run` executes only the command the operator authorizes. Opening archived HTML in a viewer may run its JavaScript; treat archive content as untrusted.

## Development and limitations

```sh
python -X utf8 -B -m unittest discover -s tests -p "test_*.py"
python -B scripts/build_demo.py
python -B tools/check_context.py --root examples/Lumen-Desk
```

The optional native window has been checked on Windows with Python 3.13/PySide6 6.11.2. Native macOS/Linux behavior is not yet visually verified. Symlink tests may skip where the platform disallows creating them. Ordinary operation failures have rollback checks; multi-file updates are not power-loss transactions.

See [architecture](docs/ARCHITECTURE.md), [configuration](docs/CONFIGURATION.md), [release notes](docs/RELEASE_NOTES.md) and [contributing](CONTRIBUTING.md). The repository and synthetic demo use MIT; archived applications and optional dependencies retain their own licenses.
