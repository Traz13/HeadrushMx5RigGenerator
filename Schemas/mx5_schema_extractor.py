
import argparse
import collections
import copy
import glob
import json
import os


def load_rig(path: str):
    with open(path, "r", encoding="utf-8") as f:
        outer = json.load(f)
    content = json.loads(outer["content"])
    return outer, content


def node_fingerprint(node: dict) -> dict:
    return {
        "childorder": node.get("childorder", []),
        "child_keys": list(node.get("children", {}).keys()),
    }


def main():
    parser = argparse.ArgumentParser(description="Extract MX5 rig schema from a folder of .rig files")
    parser.add_argument("input_dir", help="Folder containing .rig files")
    parser.add_argument("output_dir", help="Folder to write extracted schema JSON files")
    parser.add_argument("--exclude", nargs="*", default=[], help="Basenames to exclude")
    args = parser.parse_args()

    rig_paths = [
        p for p in glob.glob(os.path.join(args.input_dir, "*.rig"))
        if os.path.basename(p) not in set(args.exclude)
    ]
    if not rig_paths:
        raise SystemExit("No .rig files found")

    parsed = {}
    for path in rig_paths:
        try:
            outer, content = load_rig(path)
            parsed[os.path.basename(path)] = {"outer": outer, "content": content}
        except Exception as exc:
            print(f"Skipping {path}: {exc}")

    content_key_counts = collections.Counter()
    patch_child_counts = collections.Counter()
    chain_slot_counts = {f"ModuleType{i}": collections.Counter() for i in range(1, 12)}
    block_variants = collections.defaultdict(lambda: collections.defaultdict(list))
    archetypes = collections.Counter()

    for name, data in parsed.items():
        content = data["content"]
        content_key_counts.update(content.keys())

        patch = content["data"]["Patch"]
        children = patch["children"]
        archetypes[tuple(patch["childorder"])] += 1

        for block in patch["childorder"]:
            patch_child_counts[block] += 1

        chain = children["Chain"]["children"]
        for i in range(1, 12):
            chain_slot_counts[f"ModuleType{i}"][chain.get(f"ModuleType{i}", {}).get("string")] += 1

        for block_name, node in children.items():
            sig = json.dumps(node_fingerprint(node), sort_keys=True)
            block_variants[block_name][sig].append(name)

    canonical_templates = {}
    block_report = {}

    for block_name, variants in block_variants.items():
        best_sig, files = max(variants.items(), key=lambda kv: (len(kv[1]), kv[1][0]))
        source_file = files[0]
        node = parsed[source_file]["content"]["data"]["Patch"]["children"][block_name]
        canonical_templates[block_name] = copy.deepcopy(node)
        block_report[block_name] = {
            "observed_in": sum(len(v) for v in variants.values()),
            "variant_count": len(variants),
            "canonical_source_file": source_file,
            "canonical_childorder": node.get("childorder", []),
            "canonical_child_keys": list(node.get("children", {}).keys()),
            "variants": [
                {
                    "count": len(vfiles),
                    "source_files": vfiles[:10],
                    "childorder": json.loads(sig)["childorder"],
                    "child_keys": json.loads(sig)["child_keys"],
                }
                for sig, vfiles in sorted(variants.items(), key=lambda kv: (-len(kv[1]), kv[0]))
            ],
        }

    chain_rules = {}
    for slot, counter in chain_slot_counts.items():
        chain_rules[slot] = {
            "observed": counter.most_common(),
            "non_empty": [(k, v) for k, v in counter.most_common() if k != "Empty Slot"],
        }

    summary = {
        "rig_count": len(parsed),
        "source_files": sorted(parsed.keys()),
        "content_top_level_keys": dict(content_key_counts),
        "patch_child_presence": patch_child_counts.most_common(),
        "archetypes": [
            {"count": count, "patch_childorder": list(order)}
            for order, count in archetypes.most_common()
        ],
        "chain_rules": chain_rules,
        "block_report": block_report,
    }

    os.makedirs(args.output_dir, exist_ok=True)
    with open(os.path.join(args.output_dir, "mx5_rig_schema_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    with open(os.path.join(args.output_dir, "mx5_block_templates.json"), "w", encoding="utf-8") as f:
        json.dump(canonical_templates, f, indent=2)
    with open(os.path.join(args.output_dir, "mx5_chain_rules.json"), "w", encoding="utf-8") as f:
        json.dump(chain_rules, f, indent=2)

    print(f"Extracted schema from {len(parsed)} rig(s) to {args.output_dir}")


if __name__ == "__main__":
    main()
