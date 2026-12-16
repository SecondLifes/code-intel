# Changelog

All notable changes to CodeIntel are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) ·
Versioning: [SemVer](https://semver.org/).

> **Introduced retroactively, and deliberately not backfilled.** This file
> starts from the current `1.0.0` state rather than reconstructing all 107
> commits — inventing a per-release history that was never recorded would
> produce a document that reads authoritative while being guesswork. The
> `1.0.0` entry describes what the software actually does today; entries
> from here on are written as changes land.
>
> **On version numbers, which currently disagree three ways:**
> `pyproject.toml` declares `1.0.0` (set 2026-07-24) and is treated here as
> authoritative — `settings.json` mirrors it. The repository also carries 90
> `v0.1.x` git tags from an auto-incrementing scheme that stopped on
> 2026-07-26 while development continued for another ~40 commits. Those tags
> are historical build markers, not releases, and are left untouched;
> whether to resume tagging (and from which number) is an open decision.

## Mandatory: record every file that was added, removed or renamed

**Any commit that adds, deletes or renames a file under `.agents/rules/`,
`.agents/commands/`, `.agents/skills/`, `tools/`, or any root-level document
must name that file here, in the same commit.** Not "updated the rules" —
the actual path, and one clause saying what it is for.

Three things in this kit read the file inventory and go wrong silently when
it drifts: `docs/proje-haritasi.md` states what exists and how many, and the
count gate in `tools/verify-kit.ps1` compares those claims against disk;
`tools/generate-ai-configs.ps1` produces one copy or link per source file, so
a file nobody recorded is a file nobody notices going stale; and anyone
auditing this kit later reconstructs what happened from this file plus
`git log`.

A change that only edits the *contents* of an existing file needs no
inventory line — describe the behavior that changed instead. The rule is
about files appearing, disappearing or moving, because those are the changes
that break something else in the kit.

## [Unreleased]

### Fixed

- `tools/verify-kit.ps1`: the placeholder check no longer reads `CHANGELOG.md` and `docs/*-analysis.md`.

- **Removed `tools/register.bat`.** Kits are no longer registered: a folder under the hub's `kits_root` with
  `AGENTS.md` and `settings.json` is a kit. `local-machine-registry.md` updated to match.

- Added Antigravity CLI support: every `.agents/rules/*.md` now declares a `trigger` (replacing `alwaysApply`; `globs` is a comma-separated string).

### Added

- `.agents/commands/maintain.md` — `/maintain [path | system | code]`: senior maintainer procedure that baselines
  with `verify-kit.ps1` and `pytest`, routes findings to `rad-prompt-studio` (AI system layer) or `rad-code-fix`
  (application code), applies them after one consolidated approval, and re-measures. Manual invocation only.
- `tools/select-python.ps1` — shared Python selector, dot-sourced by `install.ps1`, `start-system.ps1` and
  `uninstall.ps1`. Order: `CODEINTEL_PYTHON` (explicit, errors if unsupported) → Python Launcher `py -3.14/-3.13/-3.12`
  → every `python.exe` on PATH in order (Store alias skipped). Returns the interpreter's own `sys.executable`.

### Changed — Python 3.14 support, dependencies upgraded (2026-11-22)

- **Supported Python is now 3.12, 3.13 and 3.14** (was 3.12/3.13). `tools/install.ps1` and `tools/start-system.ps1`
  accept 3.14; their error message now names 3.15 as the unsupported version and says why. **3.15 is not possible
  yet:** no release of `onnxruntime` or `onnxruntime-gpu` ships a cp315 Windows wheel, and neither does
  `py-rust-stemmers` or `tree-sitter`. `pyproject.toml` declares `requires-python = ">=3.12,<3.15"`.
- **`requirements.txt` regenerated** from pip's resolver (binary wheels only, cp314/win_amd64), with every package at
  the newest version its dependents allow: 60 of 86 packages upgraded, among them fastapi 0.165.0, starlette 1.10.0,
  qdrant-client 1.19.1, fastembed/fastembed-gpu 0.9.1, numpy 2.5.5, tree-sitter-language-pack 1.25.2, and major bumps
  for filelock 4, pillow 13, watchdog 7 and xxhash 4. The same set resolves on 3.12 and 3.13. The old
  list was incomplete (transitive dependencies such as `attrs`, `referencing`, `rpds-py`, `iniconfig` were missing);
  the new one is the full resolution. Plain `onnxruntime==1.32.0` is now pinned explicitly because CPU-only installs use it.
- **Critical pin changed: `onnxruntime-gpu` 1.22.0 → 1.26.0.** fastembed 0.9.x requires `>=1.24.2` on Python 3.14 and
  1.22.0 has no cp314 wheel. 1.26.x is the last release whose default PyPI build targets CUDA 12.8 (1.27+ targets
  CUDA 13), and it works with the existing `nvidia-*-cu12` packages: **verified on hardware** (Python 3.14.10,
  RTX 5080, driver 617.42) — the embedding session opens on `CUDAExecutionProvider`, 256 texts embed at 175/s on GPU
  vs 7/s on CPU, and `/api/health` reports `"gpu": true`.
- **Live verification (2026-11-22, Python 3.14.10):** `tools/install.ps1 -EmbeddingMode GPU` exits 0; every
  import used by `src/` loads; tree-sitter parses Pascal without errors; xxhash 3.8.1 and 4.1.0 produce identical
  `xxh3_64` digests (existing chunk IDs stay valid); a hybrid search through `/api/search` returns ranked hits;
  default `pytest` with Qdrant running: 180 passed. `pip check` reports only the expected missing plain
  `onnxruntime`, which the GPU fixup removes on purpose.
- **Held back on purpose:** `mcp` stays on 1.x (1.30.0) because 2.x removes `mcp.server.fastmcp` and moves transport
  settings to `run()`, which breaks `src/mcp_server.py`; `qdrant-client` stays on 1.19.1 because 1.20.0 logged
  "incompatible with server version 1.18.3" against the bundled Qdrant (the client allows a minor gap of at most 1),
  which also keeps `portalocker` on 3.2.0; `huggingface-hub` (1.33.0) and `loguru` (0.7.3) stay below
  their latest major because fastembed caps them.
- `tools/install.ps1` CPU mode: the separate `onnxruntime==1.22.0` install (no cp314 wheel) is replaced by a
  reinstall of the pinned `onnxruntime` after removing any leftover `onnxruntime-gpu`.
- **Fixed:** `tools/start-system.ps1`'s first-run auto-install ran `pip install -r requirements.txt` without the GPU
  fixup, so the plain `onnxruntime` package could silently overwrite the GPU build. It now applies the same
  uninstall + `--no-deps onnxruntime-gpu` reinstall as `install.ps1`.
- **Fixed:** `install.bat` failed whenever an unsupported Python came first on PATH, even with 3.14 installed.
  Windows puts the machine PATH before the user PATH, so a machine-wide 3.15 RC always won and adding 3.14 to the
  user PATH could not fix it. The three scripts took the first `python` on PATH and stopped. They now use
  `tools/select-python.ps1`. Verified on that machine: the first `python` on PATH is 3.15.0rc3, and the installer
  selects 3.14 through `py -3.14`, exits 0, and the panel starts on 3.14 with the embedding session on CUDA.
- `tools/install.bat` now pauses before it closes, so a double-clicked install leaves its output on screen. It also
  returns the installer's real exit code: the `exit /b %errorlevel%` inside the parenthesized block expanded before
  PowerShell ran, and a bare `pause` would have reset it to 0.
- **Fixed:** `tools/install.ps1` ran pip while a panel or MCP server was running on the same interpreter. pip then
  failed with `WinError 5` on `onnxruntime_providers_shared.dll` and left onnxruntime half-installed. The installer
  now lists those processes and stops before pip starts.
- `README.md`, `README.tr-TR.md`, `CONTRIBUTING.md`, `CONTRIBUTING.tr-TR.md`, `AGENTS.md`, `.claude/CLAUDE.md` and
  `.specify/constitution.md` updated to the new Python range and pin.

### Removed — Claude Code and Codex only (owner decision, 2026-11-20)

AI tools other than Claude Code and Codex (Cursor, GitHub Copilot, Gemini/Antigravity, Kiro, Qwen, Kimi) are no
longer supported.

- `.cursor/rules/*.mdc` (5 files: `analysis-output`, `kit-settings`, `local-machine-registry`, `sync-workflow`,
  `testing`) — Cursor rule copies.
- `.cursorignore` — Cursor indexing exclusions; protected nothing for Codex or Claude Code.
- `GEMINI.md`, `.gemini/rules/project-rules.md` — Gemini/Antigravity entry point and summary.
- `.github/copilot-instructions.md` — Copilot pre-prompt.
- `.kiro/steering/frameworks.md`, `product.md`, `structure.md`, `tech.md` — Kiro steering context.

### Changed — Claude Code and Codex only (2026-11-20)

- `tools/generate-ai-configs.ps1` no longer generates `.cursor/rules`; its only targets are `.claude/rules`,
  `.claude/commands` and the `.claude/skills` links.
- `tools/verify-kit.ps1`: the "Cursor rule extension" check was removed; the drift check covers `.claude` only, and the
  count and dead-reference checks read only `AGENTS.md` / `.claude/CLAUDE.md`.
- `sync-workflow.md`, `analysis-output.md`, `AGENTS.md` (header note, the four-file rule is now two files, per-tool
  table), `.claude/CLAUDE.md`, `docs/ai-ignore-strategy.md`, `docs/proje-haritasi.md` and `rad-prompt-studio`'s
  analysis prompt now describe the two tools. The READMEs, `ACKNOWLEDGMENTS*`, `src/mcp_server.py` and
  `static/api.html` still name Gemini CLI among MCP clients that can connect to the server: that is a product
  capability, not kit support. Where Codex reads was checked against the
  official docs (learn.chatgpt.com, openai/codex rust-v0.165.0): `AGENTS.md` from the Git root down to the working
  directory, skills from `.agents/skills/`; there is no repo-level ignore file (`deny_read` lives only in user/admin
  configuration).

### Added

- `.agents/skills/rad-code-fix/` — bundled copy of the workspace's own
  `rad-code-fix` skill: `SKILL.md`, `agents/openai.yaml`,
  `references/finding-taxonomy.md`, `references/probe-patterns.md`,
  `references/toolchain-map.md`. Language- and toolchain-agnostic whole-file
  code auditing — it measures a baseline before changing anything, reports
  findings with evidence, applies approved repairs leaf-first from a dependency
  DAG, implements requested enhancements against acceptance criteria, and
  applies a findings report written elsewhere by re-verifying every entry
  against the code as it stands now rather than trusting it. Now part of the workspace's default skill
  bundle.

## [1.3.0] - 2026-08-11

### Fixed

- **Every request that omitted `collections` failed, in production.** The default
  was hardcoded to `["unidac"]` — a collection that does not exist here — so
  `POST /api/search {"q": "..."}` returned
  `{"error": "... Collection \`unidac\` doesn't exist!"}`. The same stale constant
  sat in `mcp-config.json`'s `default_collections` and in `src/mcp_server.py`,
  meaning the MCP server's default — the AI-facing surface this project exists
  for — was broken too. The test suite *masked* this: every test passed
  `["unidac"]` explicitly, so the default was never exercised. An omitted list
  now means "every non-internal collection" (`retrieval.resolve_collections`), a
  choice that cannot go stale as collections are added and renamed. Regression
  test: `test_search_without_collections_searches_all_of_them`, verified to fail
  against the old default.
- **A missing collection name silently created a junk collection.**
  `IndexReq.collection` also defaulted to `"unidac"`, and `/api/index/start`
  never validated it — so a request that forgot the field would *create* a
  collection by that name and index real data into it. The same stale constant,
  but on the write path, where it did damage rather than just erroring. The name
  is now required and rejected with 400 when blank.
  **Contract change:** clients that relied on the old default must now pass
  `collection` explicitly. Nothing that legitimately worked before breaks — the
  old default only ever produced a junk collection.
- **Tests named a collection that looked real but was not.** The remaining
  `"unidac"` references were in tests where the name is inert (a payload label,
  or a monkeypatched path that never reaches Qdrant) or where its *absence* is
  the point (the graceful-error path of `/api/impact`). They passed, but the name
  implied a real collection and misled readers — and the `/api/impact` case was
  only accidentally correct: had anyone created a collection called `unidac`, the
  test would have silently stopped exercising the error path while staying green.
  All now use a single `MISSING_COLL = "__no_such_collection__"`, and the
  `/api/impact` test asserts up front that the name really is absent.

## [1.2.1] - 2026-08-11

### Fixed

- **Five API tests had been red for months because they hardcoded a collection
  name.** They searched `"unidac"`, but the collection on this machine is
  `"UniDAC 10.3"`; the endpoint returned `{"error": ...}` with no `total`/`hits`,
  so the assertions died on `KeyError` and the failures were written off as "a
  known old problem". This is the same rot that had hollowed out the golden set:
  binding from code to a name someone can rename. `tests/test_api.py` now
  resolves the collection at run time (largest by point count — deterministic and
  most likely to satisfy any query), and `test_symbol_endpoints` likewise pulls
  real type/function names from the live corpus instead of assuming
  `TCRConnection`/`SplitString` exist. Tests skip cleanly when no collection has
  data, so a bare checkout stays green. **The suite is now fully green: 178
  passed, 0 failed** — verified against `Jedi`, a different corpus than the one
  the assertions were originally written for, which is what makes the fix real
  rather than a rename.
- **The verification gate failed on its own documentation.** `tools/verify-kit.ps1`
  searches for leftover `[FILL IN` markers, but flagged `docs/proje-haritasi.md`
  and `CHANGELOG.md`, which only *describe* that check by quoting the marker in
  backticks — a failure nobody could clear except by making the docs wrong. The
  check now strips backtick-quoted spans before matching, so a marker written as
  code is documentation and only a bare one is a real placeholder. Verified both
  ways: the two false positives are gone and a freshly planted unquoted marker is
  still caught.
- **Shipped placeholders in the contributor and security docs.** `CONTRIBUTING.md`,
  `SECURITY.md` and their `.tr-TR` counterparts pointed at
  `[FILL IN: repo URL]/issues`, so every "report it here" link was broken —
  including the security-disclosure link. All six now point at the real
  repository.
- **Both READMEs embedded an image that does not exist.** `docs/images/design-philosophy.png`
  was never generated, so the section rendered a broken image. The embed was
  removed; the section text and its generation prompt (`Prompts/image-prompts.md`,
  Image 3) are untouched, so re-adding one line restores it once the asset exists.

## [1.2.0] - 2026-08-11

### Added

- **Comparison-table scores can now be undone.** Scores influence ranking, so
  leaving "generate a new comparison and overwrite it" as the only correction
  path meant a wrong model guess was effectively permanent. A result card whose
  hit carries a score now shows a "Puanı sıfırla" button (and only then — its
  presence doubles as the signal that this result *is* scored), and Settings
  gained a "Stabilite/Performans Puanları" section listing every stored score
  with per-row reset and a confirmed "Tümünü Sıfırla". The list exists
  deliberately: a chunk pushed *down* by a low score may not appear in results
  at all, so a card-only button would leave exactly the record that needs fixing
  unreachable. Deleting invalidates the score cache immediately rather than
  waiting out its TTL, so the next search is already unaffected.
  New endpoints: `GET /api/compare/scores`, `POST /api/compare/scores/delete`.

## [1.1.0] - 2026-08-11

### Added

- **The Stability/Performance comparison table is now navigable.** The function
  name and the file name in each row jump to that function's source card (which
  opens and briefly flashes so the target is obvious in a long list), and each
  row carries a 🌐 button that opens the file in the side viewer at the
  function's line — without scrolling back to the card first. If the source
  cards are no longer on screen, the jump falls back to the browser view rather
  than doing nothing. Regression test `tests/test_compare_table_links.py` locks
  the link that makes this work at all: the table's jump target and `srcCard()`'s
  real DOM id must stay on the same scheme, otherwise clicking silently does
  nothing.
- **Comparison-table scores now influence search ranking.** Scores are persisted
  per `(collection, chunk_id)` and applied as a deliberately *weak* tie-breaker
  (×0.88–×1.12; a mid-scale score is exactly neutral). They can reorder
  candidates that fusion already scored similarly, but cannot lift an unrelated
  result to the top — the scores are LLM estimates from reading code, not real
  profiling, so a wrong guess must not be able to bury a relevant hit. Re-scoring
  a chunk overwrites its previous score, out-of-range model output is clamped,
  and the shift is shown in the result's "why" tooltip as `puan N/10 ×M`. The
  same multiplier is applied in the rerank branch so enabling rerank does not
  silently discard the effect.

### Fixed

- **The panel kept running stale JavaScript after an update.** The panel's HTML
  pages carry their JavaScript inline and were served with no `Cache-Control`,
  so browsers applied heuristic freshness and reused the cached page — meaning a
  restarted panel still ran the *old* code while the server was serving the new
  one. The failure mode is worse than latency: a fix under test looks like it
  did not work, sending you to debug the wrong place. All four pages (`/`,
  `/settings`, `/api`, `/viewer`) now send `Cache-Control: no-cache`, verified
  by loading an edited page without any cache-busting query. `/static/vendor/*`
  is deliberately excluded — third-party assets should stay cached.
- **The golden set silently measured a collection that did not exist.** 12 of its
  60 questions targeted `RESTRequest4Delphi`, which was never indexed on this
  machine; each scored 0 without any error, so 20% of the benchmark was dead
  weight that made every real improvement look smaller than it was (true MRR
  0.727 was being reported as 0.581). Those questions were removed, and
  `tests/eval.py` now warns loudly about any golden-set collection missing from
  Qdrant so the same rot cannot return unnoticed. New honest baseline over 48
  questions: Recall@8 92%, MRR 0.727, nDCG@8 0.773.
- **The identifier-name boost did not discriminate between partial matches.** It
  had two tiers: ×3.0 when every query word appeared in the name, a flat ×1.5
  when *any* did. For "UUID oluşturma", every candidate with "uuid" in its name
  got the same ×1.5 regardless of how relevant the rest of the name was, so
  outside exact matches the boost added no ranking information — it just lifted
  the whole "matched at least one word" set. The multiplier is now proportional
  to match strength (query coverage, corrected by how much of the name is
  query-relevant), and an exact name match now outranks a name that merely
  contains the query. Measured on the golden set (60 questions, hybrid, k=8):
  overall MRR 0.560 → 0.581, nDCG@8 0.594 → 0.618, Recall@8 70% → 73%; the
  weakest collection mORMot2 went 0.436 → 0.505 and UniDAC reached 100% recall.
  Three rejected alternatives were measured too — a pure-F1 variant regressed
  Jedi (0.656 → 0.601), which is why name-precision carries only half weight.
- **Searching while an answer was still streaming crashed the panel with
  `TypeError: Cannot set properties of null (setting 'innerHTML')`.** `run()`
  only disabled the Go button, but three other paths call it directly — the
  Enter key, suggestion chips (`pick()`) and `jumpTo()`. A second search reset
  `#out`, destroying `#ans`/`#anssrc`/`#cmpwrap` while the previous stream was
  still writing into them; the stale loop then wrote to `null`, and that
  TypeError landed in the old `run()`'s `catch`, painting a red error box over
  the *new* search's results. Searches now carry a sequence number (stale runs
  write nothing) and the previous request is genuinely aborted, which also ends
  the abandoned generation instead of leaving the GPU busy for the rest of a
  ~220 s deep answer — the cause of the "screen freezes, then results appear"
  behaviour. `compareFunctions()` had the identical hazard and is guarded the
  same way. Regression test: `tests/test_panel_overlap.py`, which runs the real
  `run()`/`runAskStream()` extracted from `index.html` against a fake DOM and
  was verified to reproduce the crash on the pre-fix version.
- **Claude Code could not discover any of this kit's skills.** It looks only
  under `.claude/skills/`; `.agents/skills/` is not one of its discovery
  locations, so every skill here was unreachable by trigger matching and only
  worked if the user typed the generated `/<skill-name>` wrapper by hand.
  `tools/generate-ai-configs.ps1` now creates one junction (Windows, no
  elevation needed) / symlink per skill under `.claude/skills/`, pointing back
  at `.agents/skills/`. The links are gitignored and regenerated after a clone,
  so the "symlink degrades on clone" hazard that keeps rules as copies does not
  apply. Verified against `code.claude.com/docs/en/skills`.
- **Cursor ignored every rule in this kit.** `.cursor/rules/` held `.md` files;
  Cursor recognizes only `.mdc` there and silently skips anything else. The
  frontmatter was already correct — only the extension was wrong. The generator
  now writes `.mdc` and sweeps the old `.md` copies instead of leaving both.
  Verified against `cursor.com/docs/rules`.
- **Gemini CLI read nothing.** The AI-tool table pointed it at
  `.gemini/rules/project-rules.md`, but Gemini CLI builds context from the
  `GEMINI.md` hierarchy. Added a root `GEMINI.md` that imports that file rather
  than duplicating it. Verified against `geminicli.com/docs/cli/gemini-md`.
- **`.claude/settings.json` used invented keys.** `allowCommands`/`denyPaths`
  are not Claude Code settings, so the advertised `.env`/`.key` protection and
  the pre-approved generator command never existed. Rewritten to the real
  `permissions.allow`/`permissions.deny` schema.
- Corrected the false claim, repeated across this kit's rules, `AGENTS.md`,
  `docs/ai-ignore-strategy.md`, the READMEs and the generator itself, that
  `.agents/skills/` "is read as a fallback location natively by every supported
  tool." It is not, and that assumption is what left the skills unreachable.
- Fixed the mutually broken links between `prompt-engineer-analyst.md` and
  `design/prompt-patterns.md` in the bundled `rad-prompt-studio`.

### Added

- `.agents/rules/analysis-output.md` — the input-resolution and output-naming
  rule the three bundled `rad-prompt-studio` master prompts reference but which
  was not present in this kit, leaving them unable to resolve a report path.
- `tools/verify-kit.ps1` and `.github/workflows/verify.yml` — a mechanical
  consistency gate (generator drift, Cursor extension, skill-link presence,
  `SKILL.md` frontmatter, `[FILL IN` residue, README image links, `LICENSE`),
  runnable locally as `pwsh tools/verify-kit.ps1` and in CI from one script.


### Added

- **AI-instruction layer** — `.agents/`, `.claude/`, `.cursor/`,
  `.gemini/`, `.github/`, `.kiro/`, `.specify/`, `AGENTS.md`, added via
  `rad-template-builder`'s Extraction Mode so this project participates in
  the workspace's shared-skill ecosystem. Content derived from the real
  codebase and confirmed before writing; no application file was touched
- Bundled skills: `python`, `rad-prompt-studio`, `rad-skill-finder`,
  `rad-web-scraping`, plus `fastapi`, six official `qdrant/skills`, and
  `python-mcp-server-generator`
- `.agents/rules/testing.md` — the real `tests/` vs `tests/manual/` split
  enforced by `pytest.ini`, regression-first test naming, and why
  `test_mcp_rest_parity` is a safety net rather than a manual chore

### Fixed

- Eleven false claims in the newly-written AI-instruction layer, each
  verified against the actual source: a fabricated `Depends(...)` DI
  convention (zero occurrences in `src/`), a "global mutable state" ban
  contradicting the deliberate shared `STATE` dict, "routes never call
  Qdrant directly" against 47 real direct calls, `sse-starlette` named as
  the streaming mechanism when it is never imported, an inverted
  sync-vs-async route-handler rule, two fabricated identifiers, and two
  dead paths

## [1.0.0] - 2026-07-24

Local-first hybrid code intelligence for Delphi/Pascal codebases and ~45
other languages.

### Added

- **Hybrid search** — dense (semantic) + sparse (BM25) retrieval fused by
  this project's own weighted RRF implementation in `src/retrieval.py`,
  with name-match boosting and optional cross-encoder reranking
- **RAG chat with citations** — `/api/ask` and a deep-research mode that
  pulls a symbol's full body plus callers/callees/type-hierarchy/unit
  dependencies into one context pack; SSE-streamed and truncation-aware
- **MCP server** — 17 tools over stdio and optional LAN-facing Streamable
  HTTP, each auto-generating its matching REST endpoint through the
  project's own `@tool` decorator
- **Multi-language chunking** — tree-sitter based, ~45 languages
  structurally with deep support (parent/child AST splitting, import
  extraction) for Delphi/Pascal, Python, C#, C/C++, Java, JS/TS, Go, Rust
- **Symbol graph** — inheritance, references, caller/callee edges in a
  dedicated collection rather than every point's payload
- **Atomic, resumable indexing** — a reindex builds into a staging
  collection and goes live by a single alias swap; the job queue survives
  a restart mid-index
- **Auto-generated manual** — per-collection HTML/PDF/DOCX with a
  collapsible class tree, self-hosted highlighting, AI-assisted TR/EN
  translation
- **Duplicate detection**, **git provenance and impact analysis**, and an
  owner/group registry with role-separated API keys, rate limiting and an
  audit log

### Notes

- `onnxruntime-gpu==1.22.0` is a hand-verified pin. Newer releases need
  CUDA-13 DLLs pip's `nvidia-cu12` packages do not provide, and the GPU
  then falls back to CPU silently. `fastembed` also depends on plain
  `onnxruntime`, so a bare `pip install -r requirements.txt` can overwrite
  the GPU build non-deterministically — `tools/install.ps1` re-applies the
  fix afterward
