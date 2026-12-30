"""Copies the few models and animations that the island uses out of Kenney's free kits (CC0) into frontend/public/world.

Unpack the kits into .cache/kits first: https://kenney.nl/assets. python scripts/kits.py
"""

import json
import shutil
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KITS, OUT = ROOT / ".cache" / "kits", ROOT / "frontend" / "public" / "world"
MOST = 3_000_000
PETS = "fox cat panda penguin bunny koala beaver parrot tiger deer pig lion monkey polar raccoon mouse".split()
PEOPLE = [f"{x}-{y}" for x in ("female", "male") for y in "abcdef"]
USED = {
    "cube-pets": ("cube-pets_3.0", "GLB format", [f"animal-{x}" for x in PETS], "idle walk sleep look-around wave dig head-tilt positive".split()),
    "mini-characters": ("mini-characters", "GLB format", [f"character-{x}" for x in PEOPLE], "idle walk sit interact-right emote-yes emote-no".split()),
    "pirate-kit": ("pirate-kit", "GLB format", "palm-detailed-bend palm-detailed-straight palm-bend palm-straight rocks-a rocks-b rocks-sand-a grass-plant "
                   "grass-patch grass flag-high-pennant ship-large boat-row-large barrel crate chest structure-platform-dock structure-roof".split(), []),
    "survival-kit": ("survival-kit", "GLB format", "tree tree-tall grass-large rock-flat-grass signpost campfire-pit tree-log rock-sand-a bedroll".split(), []),
    "nature-kit": ("nature-kit", "GLTF format", "stone_tallA stone_tallE stone_tallH stone_largeA path_stoneCircle flower_redA flower_yellowB flower_purpleC tree_oak "
                   "tree_default plant_bushDetailed".split(), []),
    "furniture-kit": ("furniture-kit", "GLTF format", "desk laptop computerScreen computerKeyboard bookcaseClosedWide bookcaseOpen books wall wallWindow floorFull rugRound "
                      "rugRectangle tableRound tableCoffee pottedPlant lampRoundTable plantSmall1 pillowBlue bench".split(), []),
}


WIDE = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}
REST = {"translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}


def still(j: dict, body: bytes) -> None:
    """Drops the tracks of parts that stay where they are during an animation. They are most of the file."""
    def numbers(i: int) -> list[tuple]:
        a = j["accessors"][i]
        v, n = j["bufferViews"][a["bufferView"]], WIDE[a["type"]]
        if a["componentType"] != 5126 or v.get("byteStride", 4 * n) != 4 * n:
            raise SystemExit("These numbers are stored in a way that this script does not read.")
        return list(struct.iter_unpack(f"<{n}f", body[(at := v.get("byteOffset", 0) + a.get("byteOffset", 0)):at + 4 * n * a["count"]]))
    for a in j.get("animations", []):
        kept = []
        for c in a["channels"]:
            target, s = c["target"], a["samplers"][c["sampler"]]
            rest = j["nodes"][target["node"]].get(target["path"], REST[target["path"]])
            if any(abs(x - y) > 1e-4 for key in numbers(s["output"]) for x, y in zip(key, rest)):
                kept.append(c)
        samplers = [dict(a["samplers"][c["sampler"]]) for c in kept]
        a["channels"], a["samplers"] = [c | {"sampler": n} for n, c in enumerate(kept)], samplers


def smaller(data: bytes, keep: list[str]) -> bytes:
    """The same model with only these animations, and only the numbers that are still used."""
    size = struct.unpack("<I", data[12:16])[0]
    j, body = json.loads(data[20:20 + size]), data[28 + size:]
    if missing := set(keep) - {a["name"] for a in j.get("animations", [])}:
        raise SystemExit(f"This model has no {missing}")
    j["animations"] = [a for a in j.get("animations", []) if a["name"] in keep]
    if not j["animations"]:
        del j["animations"]
    still(j, body)
    places = []  # every place that points to a list of numbers
    for m in j["meshes"]:
        for p in m["primitives"]:
            p["attributes"].pop("TANGENT", None)  # only for bump maps, and these have none
            places += [(p["attributes"], k) for k in p["attributes"]] + ([(p, "indices")] if "indices" in p else [])
    for a in j.get("animations", []):
        places += [(s, k) for s in a["samplers"] for k in ("input", "output")]
    places += [(s, "inverseBindMatrices") for s in j.get("skins", []) if "inverseBindMatrices" in s]
    used = sorted({o[k] for o, k in places})
    new = {old: n for n, old in enumerate(used)}
    for o, k in places:
        o[k] = new[o[k]]
    j["accessors"] = [j["accessors"][i] for i in used]
    views = sorted({a["bufferView"] for a in j["accessors"] if "bufferView" in a} | {i["bufferView"] for i in j.get("images", []) if "bufferView" in i})
    out, kept = b"", []
    for i in views:
        v = j["bufferViews"][i]
        start = v.get("byteOffset", 0)
        kept.append(v | {"byteOffset": len(out)})
        out += body[start:start + v["byteLength"]]
        out += b"\0" * (-len(out) % 4)
    place = {old: n for n, old in enumerate(views)}
    for x in [a for a in j["accessors"] if "bufferView" in a] + [i for i in j.get("images", []) if "bufferView" in i]:
        x["bufferView"] = place[x["bufferView"]]
    j["bufferViews"], j["buffers"] = kept, [{"byteLength": len(out)}]
    head = json.dumps(j, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    return struct.pack("<4sII", b"glTF", 2, 28 + len(head) + len(out)) + struct.pack("<I4s", len(head), b"JSON") + head + struct.pack("<I4s", len(out), b"BIN\0") + out


if __name__ == "__main__":
    total, island, one = 0, 0, 0
    for name, (folder, kind, models, clips) in USED.items():
        source, out = KITS / folder / "Models" / kind, OUT / name
        licence = (KITS / folder / "License.txt").read_text(encoding="utf-8", errors="replace")
        if "CC0" not in licence:
            raise SystemExit(f"{name} is not CC0")
        out.mkdir(parents=True, exist_ok=True)
        (out / "License.txt").write_text(licence, encoding="utf-8")
        if (source / "Textures" / "colormap.png").is_file():
            (out / "Textures").mkdir(exist_ok=True)
            shutil.copyfile(source / "Textures" / "colormap.png", out / "Textures" / "colormap.png")
        for model in models:
            (out / f"{model}.glb").write_bytes(smaller((source / f"{model}.glb").read_bytes(), clips))
        if clips:  # small pictures, for choosing a character
            (out / "faces").mkdir(exist_ok=True)
            for model in models:
                shutil.copyfile(KITS / folder / "Previews" / f"{model}.png", out / "faces" / f"{model}.png")
        size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
        total += size
        if name in ("cube-pets", "mini-characters"):
            one = max(one, size // len(models))
        else:
            island += size
        print(f"{name:16} {len(models):3} models {size / 1000:7.0f} kB")
    visitor = island + 10 * one
    print(f"all files {total / 1000:.0f} kB. A visitor who sees 10 different characters loads {visitor / 1000:.0f} kB")
    if visitor > MOST:
        raise SystemExit("That is more than the limit of 3 MB.")
