# Conversation evidence and version conclusions

Use this guide when the user requests project status or authorizes creating/updating a capsule. Produce a concise conclusion about a specific version, supported by relevant evidence.

## Scope and access

Identify the product, version, platform and artifact first. Different platforms or branches can have different current versions. Do not transfer a result between them without evidence.

Use the conversation search or reading features actually available in the host, or user-provided exports. Read only sources relevant to the requested project. A title or search summary helps locate a source but does not replace reading it. Follow the host documentation and the user's access constraints; this guide grants no additional access.

Record which sources and time periods were reviewed. If history is unavailable, state that limitation and use supplied material. Do not claim a complete historical audit after a partial review. Do not send messages to other conversations or services without a separate user instruction.

## Weigh evidence

For each finding, preserve its version/platform, scenario, result, date and source reference. Distinguish:

- A user's confirmation of a specific scenario.
- An observed tool result reported in a source.
- A prior assistant's claim about a test, which remains a historical report.
- Plans, filenames, assumptions and unresolved questions.

A confirmation that opening a document works does not establish that all application features work. No complaints is not a successful test. A published binary, successful build or matching hash is not functional acceptance. A reused filename may refer to a different artifact.

A later message resolves an earlier issue only when its scope matches and the fix is explicitly confirmed. Preserve both sides of conflicting evidence and state the uncertainty. Review available release notes and known issues. Treat labels such as Stable or Accepted as source claims until independently supported.

## Saved conclusion

Save a focused review, for example ai/VERSION_SUMMARY.json or a Markdown report. Include product/version/platform, review date, supported conclusion, confirmed scenarios, open issues, unverified areas, source references and review limits. Keep excerpts minimal and exclude secrets, personal information and unrelated conversations. A public distribution must not include private project history by default.

The conclusion is an analytical summary, not automatic release acceptance. Use a claim such as all features work only when explicit evidence covers that stated scope. A narrower conclusion is usually more useful: startup and document opening are confirmed; export remains unverified.

Creating a review during an authorized capsule update does not change channel, integrity, functional or review statuses and does not execute new tests. Follow the separate status workflow when the user authorizes a status change. Preserve manual decisions in DECISIONS.md. Reconcile the two brief documents according to [current-brief.md](current-brief.md).

## Presentation

Support RU/EN interface labels and optional translations of project descriptions. Preserve original source text and make missing translations apparent. Show a version once in the main card title and keep dates as small separate notes. The classic interface is named Old catalog.
