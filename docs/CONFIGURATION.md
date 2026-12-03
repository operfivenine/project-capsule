# Catalog configuration

`catalog-view.json` controls presentation without changing registry identities or status dimensions.

```json
{
  "version": 1,
  "sections": [
    {"id":"overview","title":"Обзор проекта","title_en":"Project overview","icon":"home"},
    {"id":"builds","title":"Сборки","title_en":"Builds","icon":"build","collections":["builds"]},
    {"id":"presets","title":"Пресеты","title_en":"Presets","icon":"theme","collections":["presets"],"layout":"gallery"}
  ],
  "overview_sections": ["builds","presets"]
}
```

System views: `overview`, `all`, `favorites`, `ai`. Reserve `settings` and `detail` for the viewer. Collection filters select registry objects; `extensions`/`paths` select registered physical files. Extensions and paths are OR filters. `layout: gallery` enables large preview cards for any suitable collection, not only themes.

Titles and descriptions support `_en` overrides. Icons: home, grid, build, theme, docs, archive, star, ai. `hidden: true` hides a section. Device-local customization in the viewer does not rewrite this file.

`cards` maps existing item IDs to presentation overrides (`title`, `title_en`, `description_en`, `version_label`, `date_label`, `basis`, `versions`, `evidence`). Original titles and provenance remain available in details. Numeric bounds do not imply that every intermediate version exists.

Propose historical labels without changing anything:

```sh
python tools/catalog_view.py capsule.json --output label-proposal.json
```

Review and copy only appropriate proposals into `cards`; they are not automatically accepted on each build.

An optional `ai/VERSION_SUMMARY.json` supplies the overview conclusion. It can contain project, version, build, platform, item_id, verdict_en/verdict_ru, confirmed_en/confirmed_ru, issues_en/issues_ru, scope_en/scope_ru and source records. Set item_id only to an existing registry record. The summary describes evidence and its limits; it does not promote release statuses.
