# Contributing

How to work on the toolkit itself. To use it, start at the [README](README.md); to raise an issue or a request, see
[MAINTAINERS.md](MAINTAINERS.md).

Clone the repository and open the clone in Claude Code. Once you trust the folder, its `.claude/settings.json` registers
the clone as the `warno-modkit` marketplace and enables `warno-core` and `warno-ops`, loaded in place: your edits apply at
the next session or after `/reload-plugins`. `warno-studio` is not enabled there: enable it (`/plugin`) for its skill
and the Studio's MCP server, which runs the clone's `.venv`. [CLAUDE.md](CLAUDE.md) has the rules for what may be committed here.

## Set up

**Python 3.14 is required.** The game's archives are zstd-compressed, and Python reads zstd from 3.14. An older
`python` on your PATH fails, so make the venv with the launcher and use its interpreter for everything:

```
py -3.14 -m venv .venv
.venv/Scripts/python -m pip install -e components/core -e components/ops -e components/studio
```

If pip cannot fetch setuptools, install `setuptools>=69` once and add `--no-build-isolation`.

**PyCharm:**

- **Interpreter:** Settings > Project > Python Interpreter > Add Interpreter > Add Local Interpreter > Select
  existing, and pick the `python` in the repository's `.venv/Scripts/` folder.
- **Tests:** one run configuration per component. Run > Edit Configurations > + > Python, switch the target from
  script to module, and set:
  - module: `unittest`
  - parameters: `discover -s components/core/tests -t components/core/tests` (and `components/ops/...`,
    `components/studio/...` for the others)
  - working directory: the repository root
  - interpreter: the project's `.venv`
- **Imports:** if the editor doesn't resolve `modkit.*` or the examples' packages, mark each `components/<name>/src`
  folder as a Sources Root, and each example's package folder: `components/ops/examples/<example>/code` for Twin
  Strike and Open Door, which are Operation folders, and `components/ops/examples/probes` for the probes. Runs use the
  venv either way.

The same commands work in a terminal:

```
.venv/Scripts/python -m unittest discover -s components/core/tests -t components/core/tests
.venv/Scripts/python -m unittest discover -s components/ops/tests -t components/ops/tests
.venv/Scripts/python -m unittest discover -s components/studio/tests -t components/studio/tests
```

or all three as CI runs them (ops one module per process), with the tests run and skipped per suite:
`.venv/Scripts/python tools/run_tests.py`.

## Your game and corpus

Run `warno-setup` once. It writes `modkit.local.toml` at the repository root (git-ignored)
with `game_dir` (your WARNO folder), `extracted` (the stock corpus, outside the repository and the game folder) and,
optionally, `data_dir`, `build_dir` (where builds write by default; `build/` beside the toml, or in the working
folder without one) and a `deny` list of personal strings the hygiene check refuses. The variables
`MODKIT_GAME_DIR`, `MODKIT_EXTRACTED`, `MODKIT_DATA` and `MODKIT_BUILD` override the file. With neither, the tests
that need stock data skip with a message naming `warno-setup`, and a build stops with one `FAILED:` line naming it.

## Before committing

```
.venv/Scripts/python -m modkit.core.knowledge render
.venv/Scripts/python -m modkit.core.knowledge check .
.venv/Scripts/python -m modkit.core.repocheck --history .
```

and every test suite. `render` regenerates the `knowledge/` folder (its README, the topic pages and the symptom,
status, build, trial and lesson pages), every component's `INDEX.md` and the "referenced by" footers of the
mechanism and lesson pages, and deletes a generated page it no longer writes: commit them with the change.
`repocheck` checks each component's shape and dependencies, the knowledge, and the public-repository hygiene over
every commit: no game data, no local paths or personal data, no references to components this repository does not
hold. After changing a manifest, also run `claude plugin validate .` and `claude plugin validate components/<name>`.

## CI

CI (`.github/workflows/ci.yml`) runs on every pull request to `main` and every push to it, on Windows with
Python 3.14: `ruff check .` (bug rules only, set in `ruff.toml`; the version is pinned in the workflow), the knowledge
check, `knowledge render` (which must leave no diff), `repocheck --history`, `claude plugin validate` on the
marketplace and each plugin, and `tools/run_tests.py` (the ops suite one module per process, the others in one). CI has
no game data, so the tests that need it skip and the run's summary says how many: a green run is not a full run.

## Layout

```
.claude-plugin/marketplace.json   the marketplace: one plugin per component
.claude/settings.json             registers this clone's marketplace and enables core and ops
.github/workflows/ci.yml          CI: lint, the repository checks and the test suites
ruff.toml                         the lint rules
tools/run_tests.py                runs the test suites as CI does (dev tooling, in no plugin)
components/<name>/                one component: .claude-plugin/plugin.json, pyproject.toml, src/modkit/<name>/,
                                  skills/, examples/, knowledge/, tests/
components/ops/examples/<op>/     a worked example as an Operation folder: operation.json, its package in code/,
                                  build.py, docs/ (the probes: a package and build.py)
components/studio/.mcp.json       the Studio's MCP server for Claude Code, which the warno-studio plugin brings
components/<name>/knowledge/      its records, one per file: mechanisms/, trials/, lessons/; its topics.md;
                                  INDEX.md (generated)
knowledge/                        the knowledge map (generated): README.md first, then topics/ and the
                                  symptom, status, build, trial and lesson pages
docs/case-study.md                how the Open Door example was built
docs/game-versions.md             the game builds this was checked on, and what each changed for mods
docs/screenshots/                 the reviewed pictures, and the rule for adding one
NOTICE                            the notice, in full
```
