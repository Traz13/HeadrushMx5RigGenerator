import argparse
import json
import os
import time
from pathlib import Path
from typing import Any, Dict

from openai import OpenAI
from dotenv import load_dotenv

from rig_ai_agent import RigAIAgent, RigAIAgentConfig
from headrush_effects_library_embedded import LIBRARY, get_prompt_library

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
# LLM Call
# ---------------------------------------------------------
def call_llm_for_rig_spec(prompt: str, agent, model_name: str = "gpt-5") -> str:
    #client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        raise RuntimeError(
            f"OPENAI_API_KEY was not found."
        )

    client = OpenAI(api_key=api_key)

    print("Loading HeadRush effects library ...", flush=True)
    prompt_library = get_prompt_library()

    system_prompt = agent.system_prompt()

    print("Building prompt for LLM ...", flush=True)
    # Static content (rules + full library) comes first and the variable user
    # request comes last, so repeated calls share one long, identical prefix -
    # that's what lets OpenAI's prompt caching apply to the ~99% of this
    # message that never changes between requests.
    # Rules text comes from agent.OUTPUT_RULES (see rig_ai_agent.py) rather
    # than being retyped here, so this block can't drift out of sync with
    # the system prompt's "Hard rules" the way the two used to.
    static_block = (
        agent.rules_block("STRICT OUTPUT RULES:")
        + "\n\nFull HeadRush library JSON:\n"
        + json.dumps(prompt_library)
    )
    user_prompt = static_block + "\n\n" + agent.build_user_prompt(prompt)

    rig_spec_schema = {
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
                    "tempo": {"type": "number"}
                },
                "required": ["name", "author", "color", "tempo"]
            },
            "layout_mode": {
                "type": "string",
                "enum": ["compact", "canonical"]
            },
            "chain": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "kind": {
                            "type": "string",
                            "enum": [
                                "comp",
                                "overdrive",
                                "amp",
                                "cab",
                                "ir",
                                "delay",
                                "reverb",
                                "eq",
                                "modulation",
                                "wah",
                                "filter",
                                "volume",
                                "block"
                            ]
                        },
                        "display_name": {"type": ["string", "null"]},
                        "preset_name": {"type": ["string", "null"]},
                        "model_type": {"type": ["string", "null"]},
                        "cab_type": {"type": ["string", "null"]},
                        "ir_value": {"type": ["string", "null"]},
                        "section": {"type": ["string", "null"]},
                        "params": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "name": {"type": "string"},
                                    "value": {"type": ["string", "number", "boolean", "null"]}
                                },
                                "required": ["name", "value"]
                            }
                        }
                    },
                    "required": [
                        "kind",
                        "display_name",
                        "preset_name",
                        "model_type",
                        "cab_type",
                        "ir_value",
                        "section",
                        "params"
                    ]
                }
            }
        },
        "required": ["meta", "layout_mode", "chain"]
    }

    prompt_chars = len(system_prompt) + len(user_prompt)
    print(
        f"Calling OpenAI (model={model_name}, ~{prompt_chars:,} prompt chars) - "
        f"this can take a while for large prompts ...",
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
                "name": "rig_spec",
                "schema": rig_spec_schema,
                "strict": True,
            }
        },
    )
    elapsed = time.time() - start
    print(f"Received response in {elapsed:.1f}s.", flush=True)

    raw = response.output_text
    json.loads(raw)
    return raw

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

    print("[1/4] Initializing agent ...", flush=True)
    agent = RigAIAgent(
        RigAIAgentConfig(
            rig_dir=rig_dir,
            layout_mode="compact",
            verbose=verbose,
        )
    )

    print("[2/4] Requesting rig spec from LLM ...", flush=True)
    llm_json = call_llm_for_rig_spec(prompt, agent, model_name)

    print("[3/4] Parsing and validating LLM response ...", flush=True)
    spec = agent.plan_from_llm_json(llm_json)

    rig_name = spec.get("meta", {}).get("name", "AI_RIG")

    safe_name = "".join(c if c.isalnum() else "_" for c in rig_name)

    output_path = str(Path(output_dir) / f"{safe_name}.rig")
    spec_path = str(Path(output_dir) / f"{safe_name}.spec.json")

    print(f"[4/4] Compiling rig -> {output_path} ...", flush=True)
    agent.compile_spec(spec, output_path)

    if dump_spec:
        with open(spec_path, "w") as f:
            json.dump(spec, f, indent=2)
        print(f"Spec written -> {spec_path}", flush=True)

    return {
        "rig_path": output_path,
        "spec_path": spec_path,
        "spec": spec,
        "llm_json": llm_json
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