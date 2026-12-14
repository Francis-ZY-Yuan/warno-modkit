# Game versions

Eugen's updates often change how mods are built and loaded, so every gate and record is tied to the game builds it was
checked on.

| Build | Checked |
| --- | --- |
| 201602, 210942, 211352 | **verified**: mods built with the toolkit were played on each. The last play is [Twin Strike on 211352](../components/ops/knowledge/trials/2026-11-18-twin-strike-211352-play4.md) |
| 212400 | stock files and load-time rules checked, and packaging stamps mods with it; Twin Strike [loaded on it](../components/ops/knowledge/trials/2026-11-19-twin-strike-212400-workshop-copy.md), and no full play is recorded, so it is not among the verified builds |
| 217301 | **not checked**: treat every passing gate as provisional until a mod has been played clean on it |

`python -m modkit.core.gamebuild` prints your installed build and the verified ones, with a `GAME BUILD:` warning when yours
is another. The build driver prints the same warning, and the Studio's top bar marks it. It is a warning only: nothing
fails and no output changes. A rules table read from another build does stop a build, until `warno-setup` is run again.

## What each build changed for mods

### 212400

Found in
[2026-11-18-build-212400-port](../components/core/knowledge/trials/2026-11-18-build-212400-port.md):

- The stock scenario templates were re-shipped, so an Operation built on 211352 stops at load with "File not found"
  for its own `Scenario.ndf` until it is rebuilt on 212400:
  [txn-tag-config-hash](../components/ops/knowledge/mechanisms/txn-tag-config-hash.md).

### 211352

Little changed: the load-time rules are 210942's, and packaging stamps mods with the new build
([2026-11-17-build-211352-port](../components/core/knowledge/trials/2026-11-17-build-211352-port.md)).

### 210942

Found in
[2026-11-12-build-210942-port](../components/core/knowledge/trials/2026-11-12-build-210942-port.md):

- The game's own NDF moved from `Glad.dat` to `Transactions.dat`, and compiled NDF ships as `.txn`, scenario and map
  definitions included: [edat-revision-chain](../components/core/knowledge/mechanisms/edat-revision-chain.md).
- The Gameplay files a mod must not ship are now `.txn` files, with `GFX/CriticalEffects` in and
  `GFX/UnitConstantes` out (`modkit.core.packaging.GAMEPLAY_FILES`).
- The load-time rules changed with the classes: [load-time-validation-rules](../components/core/knowledge/mechanisms/load-time-validation-rules.md).

### 201602

- Archives are format version 3 (version 2 up to revision 197351): [edat-revision-chain](../components/core/knowledge/mechanisms/edat-revision-chain.md).
- Operations now run from the compiled GDScript: [gdscript-is-what-loads](../components/ops/knowledge/mechanisms/gdscript-is-what-loads.md).
- The mod's version line and `[Config]` hashes mark a mod outdated after an update:
  [mod-version-and-config-lines](../components/core/knowledge/mechanisms/mod-version-and-config-lines.md).

## After an update

Follow [After a game update](../components/ops/examples/probes/README.md#after-a-game-update): re-run
setup to re-extract (`python -m modkit.core.setup check` reports STALE), rebuild and run the gates, play the probes,
then re-verify the records and bump `last_verified`. Supporting a new build takes a toolkit release, because the
build number is built into the packaging and the stock paths. See also [knowledge/builds.md](../knowledge/builds.md) and
[knowledge/topics/game-updates.md](../knowledge/topics/game-updates.md).
