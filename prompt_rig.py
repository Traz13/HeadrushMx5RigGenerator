import argparse
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List

from openai import OpenAI
from dotenv import load_dotenv

from rig_ai_agent import RigAIAgent, RigAIAgentConfig
from headrush_effects_library_embedded import LIBRARY, get_library, get_prompt_library

env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(env_path)

# ---------------------------------------------------------
# LLM Context Builder
# ---------------------------------------------------------

def build_llm_context(agent, user_prompt: str) -> Dict[str, Any]:
    print("Building LLM context from HeadRush library ...", flush=True)
    headrush = get_library()

    common_blocks = [
        "DynIII Comp",
        "Gray Comp",
        "White Boost",
        "Graphic EQ",
        "Para EQ",
        "AIR Delay",
        "Dyn Delay",
        "AIR Reverb",
        "Eleven Reverb",
        "Spring Reverb",
        "Multi Chorus",
        "Stereo Doubler",
        "Volume",
        "IR",
        "Cab",
        "Amp",
    ]
    
    common_param_hints = {
        "DynIII Comp": ["Threshold", "Attack", "Release", "Ratio", "Knee", "Gain"],
        "White Boost": ["Gain", "Treble", "Bass", "Volume"],
        "AIR Delay": ["Delay", "Feedback", "Mix"],
        "AIR Reverb": ["Mix", "Mode", "Size", "Time"]
    }

    suggested_terms: List[str] = ["lead", "clean", "delay", "reverb"]

    suggestions = []

    for term in suggested_terms:
        suggestions.extend(agent.list_known_models(term)[:20])

    suggestions = sorted(set(suggestions))[:80]

    example_spec = {
        "meta": {
            "name": "Example Rig",
            "author": agent.config.default_author,
            "color": agent.config.default_color,
            "tempo": agent.config.default_tempo
        },
        "layout_mode": "compact",
        "chain": [
            {
                "kind": "comp",
                "display_name": "DynIII Comp",
                "preset_name": None,
                "model_type": None,
                "cab_type": None,
                "ir_value": None,
                "section": None,
                "params": [
                    {"name": "Threshold", "value": -30}
                ]
            },
            {
                "kind": "amp",
                "display_name": None,
                "preset_name": "+92 Treadplate Modern",
                "model_type": "+92 Treadplate Modern",
                "cab_type": None,
                "ir_value": None,
                "section": None,
                "params": [
                    {"name": "GainA", "value": 72},
                    {"name": "Bass", "value": 58},
                    {"name": "Middle", "value": 42},
                    {"name": "Treble", "value": 61},
                    {"name": "Presence", "value": 47},
                    {"name": "Master", "value": 68}
                ]
            },
            {
                "kind": "delay",
                "display_name": "AIR Delay",
                "preset_name": "+DEFAULT MONO",
                "model_type": None,
                "cab_type": None,
                "ir_value": None,
                "section": None,
                "params": [
                    {"name": "Mix", "value": 22}
                ]
            }
        ]
    }

    print(f"LLM context built ({len(suggestions)} suggested names, {len(headrush.get('categories', []))} categories).", flush=True)

    return {
        "rig_rules": {
            "layout": "single linear chain",
            "layout_mode": "compact"
        },
        #"common_effect_blocks": common_blocks,
        #"common_param_hints": common_param_hints,
        "blocks": headrush,
        "suggested_library_names": suggestions,
        "example_spec": example_spec
    }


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
    static_block = (
        "STRICT OUTPUT RULES:\n"
        + "- Use only exact names from the provided HeadRush library JSON.\n"
        + "- Do not invent parameter names.\n"
        + "- Do not invent aliases.\n"
        + "- Represent params as an array of objects with this shape:\n"
        + '  [{"name":"GainA","value":72},{"name":"Bass","value":58}]\n'
        + "- If a parameter does not exist on a model, do not include it.\n"
        + "- Return only a rig spec matching the schema.\n\n"
        + '- "display_name" must be the exact block/model name from the library.\n'
        + '- Do not use labels like "Default Gate" as display_name; use "Gate" and put any preset text in "preset_name".\n'
        + '- For IR blocks, store the IR name in "ir_value".\n'
        + '- For cab blocks, store the cab name in "cab_type".\n'
        + '- For amp blocks, store the model in "model_type".\n'
        + '- Use "display_name" for effect blocks.\n\n'
        + "Full HeadRush library JSON:\n"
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