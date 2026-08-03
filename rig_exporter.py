import json


def export_rig(template_path, rig, out_path):

    with open(template_path) as f:
        outer = json.load(f)

    content = json.loads(outer["content"])
    patch = content["data"]["Patch"]

    patch["Rig"]["children"]["Name"]["string"] = rig.name
    patch["Chain"]["children"]["Tempo"]["value"] = rig.tempo

    outer["author"] = rig.author
    outer["color"] = rig.color

    outer["content"] = json.dumps(content)

    with open(out_path, "w") as f:
        json.dump(outer, f, indent=2)