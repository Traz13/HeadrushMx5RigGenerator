"""Thin CLI entry point for the Electron desktop app.

Calls create_rig_from_prompt() directly (no logic duplicated from
prompt_rig.py) and, in addition to the normal human-readable progress
lines on stdout, prints exactly one final line prefixed RIG_RESULT_JSON:
followed by a single-line JSON payload describing success or failure.
That marker line is the one thing the Electron main process parses;
everything else is just the existing progress output, unmodified.
"""

import argparse
import json
from pathlib import Path

from prompt_rig import create_rig_from_prompt
from rig_ai_agent import RigAIAgentError

RESULT_PREFIX = "RIG_RESULT_JSON:"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("prompt", type=str)
    parser.add_argument("--rig-dir", default="./Rigs")
    parser.add_argument("--output-dir", default="./OutRigs")
    parser.add_argument("--model", default="gpt-5-mini")
    parser.add_argument("--no-spec", action="store_true")
    args = parser.parse_args()

    Path(args.output_dir).mkdir(parents=True, exist_ok=True)

    try:
        result = create_rig_from_prompt(
            prompt=args.prompt,
            rig_dir=args.rig_dir,
            output_dir=args.output_dir,
            model_name=args.model,
            dump_spec=not args.no_spec,
            verbose=True,
        )
    except RigAIAgentError as e:
        print(RESULT_PREFIX + json.dumps({
            "ok": False,
            "error": str(e),
            "error_type": "RigAIAgentError",
        }), flush=True)
        raise SystemExit(1)
    except RuntimeError as e:
        print(RESULT_PREFIX + json.dumps({
            "ok": False,
            "error": str(e),
            "error_type": "RuntimeError",
        }), flush=True)
        raise SystemExit(1)
    except json.JSONDecodeError as e:
        print(RESULT_PREFIX + json.dumps({
            "ok": False,
            "error": f"LLM response was not valid JSON: {e}",
            "error_type": "JSONDecodeError",
        }), flush=True)
        raise SystemExit(1)
    except Exception as e:
        print(RESULT_PREFIX + json.dumps({
            "ok": False,
            "error": str(e),
            "error_type": type(e).__name__,
        }), flush=True)
        raise SystemExit(1)

    print(RESULT_PREFIX + json.dumps({
        "ok": True,
        "rig_path": result["rig_path"],
        "spec_path": result["spec_path"],
    }), flush=True)


if __name__ == "__main__":
    main()
