# WARNO Studio

A local web app to make scripted Operations: the real map in the centre, the deck, texts and flow beside it. It edits
one document, `operation.json`, and compiles it into the same `modkit.ops` objects the Python examples build, so the
build driver and every gate run unchanged underneath. It never launches WARNO.

```
python -m pip install -e components/core -e components/ops -e components/studio
python -m modkit.studio
```

It reads the map pictures and the unit database from your own install (`warno-setup` sets that up) and ships none.

## The document

`modkit.studio.opdoc` defines it, the parameters of each recipe and each beat kind included.

| Part | Compiles to |
| --- | --- |
| `identity` | scenario id, mod folder, token prefix, menu order |
| `map` | a stock map `modkit.ops.maps` knows, whole or a cut of it |
| `points`, `zones` | LevelDesign items and their zone files |
| `forces` | units standing on the map from the start |
| `deck` | cards added to the player's stock deck [[add-unit-to-deck]]; any card gives the Operation a deployment phase, which needs a player `deploy` zone |
| `flow` | the mission script: the `hold` recipe, with `wave` and `hint` beats |
| `texts` | the dictionaries, US text required |

```python
from modkit.studio import compile, opdoc

doc = opdoc.new("Hold the Neck", "Geisa")
for c in compile.check(doc):
    print("ok  " if c.ok else "FAIL", c.id, c.message, c.where or "")
compile.build(doc, "build/studio/hold-the-neck")
```

## Limits

- The player is NATO, on a clone of the stock challenge the examples start from.
- A starting unit stands on its own: a carrier is a row of its own. A wave's riflemen do ride in their `transport`.
- A rebuild clears its previous output only inside the toolkit's build folder (`modkit.core.paths.build_root`).
