# Current context / Актуальный контекст

The two entry documents are `PROJECT_STATE.md` and `SOURCE_MAP.md`. The first gives the explicit baseline, stage, issues, environment and next step. The second points to the chosen working source map or clearly says that no baseline has been selected.

In new projects, facts are declared under `project.brief` in `capsule.json`:

```json
{
  "baseline": "Example App 0.2.0 — Windows; macOS 0.1.0 Beta",
  "brief": {
    "stage": "Published maintenance branch",
    "environment": "Python 3.13; dependencies in requirements.txt",
    "known_issues": ["One documented playback scenario remains open"],
    "next_step": "Investigate the documented scenario"
  }
}
```

This is a fragment of `project`, not a separate manifest. Update it from real project evidence. New declarations are not generated from filenames or the maximum version number.

1. Review the registry, relevant conversations and release notes.
2. Reconcile these explicit facts and any `ai/WORKING_SOURCE.json` / `ai/VERSION_SUMMARY.json` records.
3. Run `python tools/brief.py preview`.
4. Within the authorized update, run `python tools/brief.py refresh --yes`.
5. Run `python tools/check_context.py` and inspect the generated catalog.

Registry mutations refresh the library and invalidate the brief certificate. They do not automatically acknowledge new conclusions. `ai/BRIEF_REVIEW.json` fingerprints the registry (excluding the two documents' own hash/size fields) and the two document contents. It is a consistency guard, not a semantic validator or test certificate.

Unmanaged brief files are never silently replaced. `refresh --adopt --yes` is an explicit adoption operation that preserves both previous documents under `ai/previous-brief/`. If that backup already exists, preserve/review it first. Manual edits to generated briefs are also protected. `DECISIONS.md` is not rewritten.

The optional selected-source map uses version, build, platform, `files` and optional `build_references`. Each entry records `logical_path`, existing `file_id`, relative `path`, and the actual `sha256`. A source layer map must identify final overrides; missing dependencies are not disguised as present. See the synthetic demo for the minimal format.

Кратко: изменение реестра — не согласование новых выводов. Два MD должны быть обновлены по фактам в рамках разрешённой работы. Ручные решения сохраняются, инфраструктуру можно установить отдельно, а уникальные рабочие материалы должны быть доступны внутри капсулы.
