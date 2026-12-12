---
id: unit-names-and-pictures
title: A unit's name is a token of the UNITS dictionary, and its card picture a part of a texture atlas
status: RE
last_verified: 212400 2026-12-12
source: stock-data
topics: [files-and-formats]
trials: [2026-12-12-unit-names-and-pictures-survey]
stock_precedent: all 3,341 units and 17 FOBs of build 212400's unit database resolve to a name and a picture
---
**Where it is.** A unit's `TUnitUIModuleDescriptor`, in the mod SDK's unit database, holds both references.
- **Name:** `NameToken` is a token of the game's UNITS dictionary (one `.dic` per language).
- **Picture:** `ButtonTexture` names an entry of the SDK's `ButtonTexturesUnites.ndf`, whose `FileName` is a `.png`
  path under `Interface/Common/UnitsIcons/NATO` or `/PACT`. No such file ships: the path is the name of a part of an
  atlas.

**The atlas.** There is one per side, `PC/Atlas/UnitIcons-NATO` and `PC/Atlas/UnitIcons-PACT`, in the `ZZ_*.dat`
archives; as with any inner path, the newest revision's copy counts [[edat-revision-chain]].
- `TextureSmall.atlas` is compiled NDF. Each `TTextureSmallContainer` is a page (`TextureFileName`, `Size`). Each
  `TTextureSmall` is a part: `TexturePartFileName` is the `.png` path, `Container` its page, and `MinUV` and `MaxUV`
  its place as fractions of the page. `MinUV` is left out at the page's corner.
- A page is a TGV beside it, up to 4096 x 4096. Its name in the table ends in `.png` and starts with `ZZ:/`; the file
  ends in `.tgv`. A unit's picture is 360 x 184 or 300 x 153.

**Gotcha.** An update ships the atlas again only when it changes: build 212400 has no copy of its own and reads
210942's.

<!-- referenced-by:start -->
## Referenced by

- Trials: [2026-12-12-unit-names-and-pictures-survey](../trials/2026-12-12-unit-names-and-pictures-survey.md)
<!-- referenced-by:end -->
