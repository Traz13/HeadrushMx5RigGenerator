import argparse
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List

from openai import OpenAI
from dotenv import load_dotenv

from rig_ai_agent import RigAIAgent, RigAIAgentConfig, RigAIAgentError
from rig_builder import RigBuilder

env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(env_path)

# ---------------------------------------------------------
# JSON extractor
# ---------------------------------------------------------

def extract_json_object(text: str) -> str:

    text = text.strip()

    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1])

    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end == -1:
        raise ValueError("No JSON found in LLM output.")

    return text[start:end + 1]


# ---------------------------------------------------------
# LLM Call - two passes: plan (which blocks/models) then fill (their params)
#
# The embedded library stores a parameter list per *model* (1,208 of them),
# but every model within a block shares one identical parameter signature -
# "model" only ever changes which names are available to pick, never the
# parameter shape (verified across all 138 blocks). So a single call that
# hands the model the full per-model library to plan AND fill from in one
# shot is paying for ~131K tokens of which only a few hundred end up used.
# Splitting into two calls means pass 1 only needs block/model *names*
# (~6K tokens) to decide the chain, and pass 2 only needs the real
# parameters for the handful of blocks pass 1 actually chose (a few KB).
# ---------------------------------------------------------

_CHAIN_KIND_ENUM = [
    "comp", "overdrive", "amp", "cab", "ir", "delay", "reverb", "eq",
    "modulation", "wah", "filter", "volume", "block",
]

PLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "meta": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "name": {"type": "string"},
                "author": {"type": "string"},
                "color": {"type": "integer"},
                "tempo": {"type": "number"},
            },
            "required": ["name", "author", "color", "tempo"],
        },
        "layout_mode": {"type": "string", "enum": ["compact", "canonical"]},
        "chain": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "kind": {"type": "string", "enum": _CHAIN_KIND_ENUM},
                    "display_name": {"type": ["string", "null"]},
                    "preset_name": {"type": ["string", "null"]},
                    "model_type": {"type": ["string", "null"]},
                    "cab_type": {"type": ["string", "null"]},
                    "ir_value": {"type": ["string", "null"]},
                    "section": {"type": ["string", "null"]},
                },
                "required": [
                    "kind", "display_name", "preset_name", "model_type",
                    "cab_type", "ir_value", "section",
                ],
            },
        },
    },
    "required": ["meta", "layout_mode", "chain"],
}

FILL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "chain": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "index": {"type": "integer"},
                    "params": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "name": {"type": "string"},
                                "value": {"type": ["string", "number", "boolean", "null"]},
                            },
                            "required": ["name", "value"],
                        },
                    },
                },
                "required": ["index", "params"],
            },
        },
    },
    "required": ["chain"],
}


def _openai_client() -> OpenAI:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY was not found.")
    return OpenAI(api_key=api_key)


def call_llm_for_chain_plan(prompt: str, agent, model_name: str, builder: RigBuilder) -> Dict[str, Any]:
    """Pass 1: decide which blocks/models go in the chain. No parameter
    values yet - just identity, against the small block/model-name index
    (see RigAIAgent.build_plan_library). `builder` scopes that index to
    blocks RigBuilder can actually place - some names exist in the PDF
    parameter catalog but were never captured in a donor rig or a Blocks/
    dump (e.g. "Kill Seq"), so offering them here just sets up a guaranteed
    compile-time failure two LLM calls later."""
    client = _openai_client()

    print("Loading HeadRush plan index (buildable block/model names only) ...", flush=True)
    plan_library = agent.build_plan_library(builder=builder)

    system_prompt = agent.plan_system_prompt()

    # Static content (rules + plan index) first, variable user request last -
    # same prompt-cache-friendly ordering as before, just over a much
    # smaller static prefix now.
    static_block = (
        agent.rules_block("STRICT OUTPUT RULES:", keys=agent.PLAN_RULE_KEYS)
        + "\n\nHeadRush block/model index (pass 1 of 2 - no parameters yet):\n"
        + json.dumps(plan_library)
    )
    user_prompt = static_block + "\n\n" + agent.plan_user_prompt(prompt)

    prompt_chars = len(system_prompt) + len(user_prompt)
    print(
        f"Calling OpenAI for chain plan (model={model_name}, ~{prompt_chars:,} prompt chars) ...",
        flush=True,
    )
    start = time.time()
    response = client.responses.create(
        model=model_name,
        input=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": "rig_chain_plan",
                "schema": PLAN_SCHEMA,
                "strict": True,
            }
        },
    )
    elapsed = time.time() - start
    print(f"Received chain plan in {elapsed:.1f}s.", flush=True)
    return json.loads(response.output_text)


def call_llm_for_param_fill(
    chain_plan: List[Dict[str, Any]], agent, model_name: str, builder: RigBuilder
) -> Dict[str, Any]:
    """Pass 2: fill in parameter values for exactly the blocks pass 1
    chose, against a reference scoped to just those blocks (real param
    ids/labels plus mined [min, max] hints where we have enough real
    samples to trust them - see RigAIAgent.build_fill_reference)."""
    client = _openai_client()

    reference = agent.build_fill_reference(chain_plan, builder=builder)
    system_prompt = agent.fill_system_prompt()
    user_prompt = agent.fill_user_prompt(reference)

    prompt_chars = len(system_prompt) + len(user_prompt)
    print(
        f"Calling OpenAI for param fill (model={model_name}, ~{prompt_chars:,} prompt chars) ...",
        flush=True,
    )
    start = time.time()
    response = client.responses.create(
        model=model_name,
        input=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": "rig_param_fill",
                "schema": FILL_SCHEMA,
                "strict": True,
            }
        },
    )
    elapsed = time.time() - start
    print(f"Received param fill in {elapsed:.1f}s.", flush=True)
    return json.loads(response.output_text)

# ---------------------------------------------------------
# Rig generator
# ---------------------------------------------------------

def create_rig_from_prompt(
    prompt: str,
    rig_dir: str,
    output_dir: str,
    model_name: str = "gpt-5",
    dump_spec: bool = True,
    verbose: bool = True,
) -> Dict[str, Any]:

    print("[1/5] Initializing agent ...", flush=True)
    agent = RigAIAgent(
        RigAIAgentConfig(
            rig_dir=rig_dir,
            layout_mode="compact",
            verbose=verbose,
        )
    )

    # Built once up front and reused for both the pass-2 mined-range hints
    # and the final compile - construction is cheap (cache hit) after the
    # first run, so this doesn't cost a second donor-rig scan.
    print("[2/5] Preparing template registry (cached after first run) ...", flush=True)
    builder = RigBuilder(rig_dir=rig_dir, layout_mode="compact", verbose=verbose)

    print("[3/5] Pass 1/2: requesting chain plan from LLM ...", flush=True)
    plan_spec = call_llm_for_chain_plan(prompt, agent, model_name, builder)
    plan_spec = agent.normalize_spec(plan_spec)
    plan_spec["chain"] = [
        agent.normalize_block_identity(dict(block)) for block in plan_spec.get("chain", [])
    ]
    chain_plan = plan_spec["chain"]
    if verbose:
        chosen = ", ".join(
            b.get("model_type") or b.get("cab_type") or b.get("ir_value") or b.get("display_name") or "?"
            for b in chain_plan
        )
        print(f"  Planned {len(chain_plan)} block(s): {chosen}", flush=True)

    # build_plan_library() already scopes pass 1's candidates to buildable
    # blocks, but the model can still ignore that and name something from
    # its own training-data knowledge of HeadRush terminology (the schema
    # has no hard enum over 1,208 names to stop it). Catching that here -
    # before spending a second LLM call on it - turns a cryptic compile-time
    # RigBuilderError into a clear, immediate one.
    unbuildable = [
        (i, agent.structural_block_name(block))
        for i, block in enumerate(chain_plan)
        if not builder.can_build(agent.structural_block_name(block) or "")
    ]
    if unbuildable:
        detail = ", ".join(f"#{i} '{name}'" for i, name in unbuildable)
        raise RigAIAgentError(
            f"Chain plan picked block(s) with no structural template available: {detail}. "
            "These exist in the parameter catalog but were never captured in a donor rig "
            "or a Blocks/ dump, so they can't be built."
        )

    if chain_plan:
        print("[4/5] Pass 2/2: requesting parameter values from LLM ...", flush=True)
        fill_result = call_llm_for_param_fill(chain_plan, agent, model_name, builder)
    else:
        fill_result = {"chain": []}
    merged_chain = agent.merge_plan_and_fill(chain_plan, fill_result)

    spec = dict(plan_spec)
    spec["chain"] = merged_chain
    spec = agent.plan_from_spec_dict(spec)

    rig_name = spec.get("meta", {}).get("name", "AI_RIG")

    safe_name = "".join(c if c.isalnum() else "_" for c in rig_name)

    output_path = str(Path(output_dir) / f"{safe_name}.rig")
    spec_path = str(Path(output_dir) / f"{safe_name}.spec.json")

    print(f"[5/5] Compiling rig -> {output_path} ...", flush=True)
    agent.compile_spec(spec, output_path, builder=builder)

    if dump_spec:
        with open(spec_path, "w") as f:
            json.dump(spec, f, indent=2)
        print(f"Spec written -> {spec_path}", flush=True)

    return {
        "rig_path": output_path,
        "spec_path": spec_path,
        "spec": spec,
        "chain_plan": chain_plan,
        "fill_result": fill_result,
    }


# ---------------------------------------------------------
# CLI
# ---------------------------------------------------------

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("prompt", type=str)

    parser.add_argument("--rig-dir", default="./Rigs", help="Directory containing rig files (default: ./Rigs)")

    parser.add_argument("--output-dir", default="./OutRigs", help="Directory for generated output (default: ./OutRigs)")

    parser.add_argument("--model", default="gpt-5-mini")

    parser.add_argument("--no-spec", action="store_true")

    parser.add_argument("--quiet", action="store_true", help="Suppress step-by-step progress output")

    args = parser.parse_args()

    Path(args.output_dir).mkdir(parents=True, exist_ok=True)

    result = create_rig_from_prompt(
        prompt=args.prompt,
        rig_dir=args.rig_dir,
        output_dir=args.output_dir,
        model_name=args.model,
        dump_spec=not args.no_spec,
        verbose=not args.quiet,
    )

    print("Rig created")
    print(result["rig_path"])


if __name__ == "__main__":
    main()