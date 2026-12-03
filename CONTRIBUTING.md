# Contributing

Keep the core stdlib-only and preserve registry schema 0.1 compatibility. Add project-specific behavior through data/configuration rather than application names in templates or tools.

Run `python -X utf8 -B -m unittest discover -s tests -p "test_*.py"`, rebuild the synthetic demo with `python scripts/build_demo.py`, and check its brief with `python tools/check_context.py --root examples/Lumen-Desk`.

Do not promote archived software status based on a successful build, filename or hash. Preserve IDs, source claims and history. Tests should exercise observable behavior and failure recovery. Do not execute user archive contents as part of tests.

Do not commit personal archives, paths, credentials, environments or generated release ZIPs. Screenshots must use synthetic demo data. Report bugs with the command, toolkit version, OS, expected result and a minimal sanitized fixture.
