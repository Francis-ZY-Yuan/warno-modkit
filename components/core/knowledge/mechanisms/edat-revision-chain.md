---
id: edat-revision-chain
title: Game data is a chain of edat archives, read newest revision first
status: RE
last_verified: 212400 2026-11-18
source: stock-data
topics: [files-and-formats, game-updates]
gates: [modkit.core.edat.verify_entry]
trials: [2026-11-02-edat-inventory, 2026-11-12-build-210942-port, 2026-11-17-build-211352-port, 2026-11-18-build-212400-port]
stock_precedent: 13,947 version-2 and 1,434 version-3 archives in the 201602 install; 5,937 archives (146,031 entries) in the 210942 install, 7,710 (154,167 entries) in the 211352 install and 9,483 (162,309 entries) in the 212400 install, all read
---
**What the game does.** The install's `Data/PC` folder holds edat archives per revision. The oldest revision folder
is the full base install. Each `<previous>/<revision>/` folder holds delta archives with only the inner files that
changed in that revision, under the same archive names (thousands of them are empty 8 KiB stubs). Each top-level
`<revision>/` folder holds full copies of the small `*_Definition.dat` scenario packs and of `Glad.dat`. The
content of an inner path is the newest revision's copy.

Two archive versions exist. Version 2 covers everything up to the revision before 201602; version 3 covers
everything shipped with 201602. Both use the same path dictionary. Version 3 has a new header, checks entries with
CRC32 where version 2 used MD5, and writes `/` where version 2 wrote `\`. Older community tools stop at version 2.

Build 210942 rebased the chain to four revisions (193438, 197351, 201602, 210942), so archives that only older
revisions held are gone (a map's own `<map>.dat` among them). It also moved the game's own NDF out of `Glad.dat`:
`Transactions.dat`, in the newest delta folder, ships it as `.txn` files, compiled NDF like `.ndfbin`, each with a
`.txn.tag` and a `.dbg`. The `_Definition` packs of scenarios and maps ship `.txn` files too, one folder per scenario
or map (`NDF/Maps/<map>/MapLoader.txn`).

Build 211352 did not rebase the chain: it added a fifth revision, a `210942/211352/` delta folder and a
top-level `211352/` folder holding a full copy of every map, scenario and decor set `_Definition` pack
([[2026-11-17-build-211352-port]]).

Build 212400 added a sixth revision the same way: a `211352/212400/` delta folder and a top-level `212400/` folder
holding a new `Transactions.dat` and a full copy of every map, scenario and decor set `_Definition` pack
([[2026-11-18-build-212400-port]]).

**Gotchas.**
- On 210942, `Glad.dat` is still installed (build 201602's copy), but the game no longer loads it: read the game's
  NDF from `Transactions.dat` ([[2026-11-12-build-210942-port]]).
- Current GDScript, LevelDesign and other CNDF files are zstd-compressed, so an extraction needs a zstd decoder.
- Scenario scripts still ship as compiled Python (`.xyz`), but build 201602 runs the GDScript instead
  ([[gdscript-is-what-loads]]).

<!-- referenced-by:start -->
## Referenced by

- Trials: [2026-11-02-edat-inventory](../trials/2026-11-02-edat-inventory.md), [2026-11-12-build-210942-port](../trials/2026-11-12-build-210942-port.md), [2026-11-17-build-211352-port](../trials/2026-11-17-build-211352-port.md), [2026-11-18-build-212400-port](../trials/2026-11-18-build-212400-port.md), [2026-12-12-unit-names-and-pictures-survey](../trials/2026-12-12-unit-names-and-pictures-survey.md)
- Gates: [`modkit.core.edat.verify_entry`](../../src/modkit/core/edat.py)
- Skills: [`components/core/skills/warno-setup/references/stock-corpus.md`](../../skills/warno-setup/references/stock-corpus.md)
- Records: [unit-names-and-pictures](unit-names-and-pictures.md)
<!-- referenced-by:end -->
