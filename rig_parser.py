import json
from rig_schema import RigSpec, BlockSpec


def parse_rig(path: str) -> RigSpec:

    with open(path, "r") as f:
        outer = json.load(f)

    content = json.loads(outer["content"])
    patch = content["data"]["Patch"]

    name = patch["Rig"]["children"]["Name"]["string"]
    tempo = patch["Chain"]["children"]["Tempo"]["value"]

    blocks = []

    for key in patch["childorder"]:
        node = patch.get(key)
        if not node or node["type"] != "Node":
            continue

        children = node.get("children", {})

        enabled = children.get("On", {}).get("state", True)

        params = {}

        for pname, p in children.items():

            if "value" in p:
                params[pname] = p["value"]

            if "string" in p:
                params[pname] = p["string"]

        blocks.append(BlockSpec(key, enabled, params))

    return RigSpec(
        name=name,
        author=outer.get("author", ""),
        color=outer.get("color", 0),
        tempo=tempo,
        blocks=blocks
    )