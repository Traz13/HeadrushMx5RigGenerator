# HeadRush MX5 Rig Generator

Generates HeadRush MX5 `.rig` files from a plain-English prompt, using an LLM to plan
the signal chain and a template-driven builder to turn that plan into a real,
device-loadable rig file — assembled from **structural templates harvested from real
`.rig` files and raw per-block dumps captured from the device**, not guessed from
scratch.

## Setup

```
pip install -r requirements.txt
```

Create a `.env` file next to `prompt_rig.py`:

```
OPENAI_API_KEY=sk-...
```

## Usage

```
python prompt_rig.py "warm clean tone with a slapback delay and a bit of spring reverb"
```

Optional flags:

| Flag | Default | Purpose |
|---|---|---|
| `--rig-dir` | `./Rigs` | Directory of donor `.rig` files used as structural templates |
| `--output-dir` | `./OutRigs` | Where the generated `.rig` (and `.spec.json`) are written |
| `--model` | `gpt-5` | OpenAI model used to plan the rig |
| `--no-spec` | off | Skip writing the intermediate `<name>.spec.json` |
| `--quiet` | off | Suppress the step-by-step progress output described below |

Two files are written per run into `--output-dir`:

- `<SafeName>.rig` — the actual HeadRush MX5 rig file
- `<SafeName>.spec.json` — the normalized, validated intermediate spec (handy for debugging what the LLM actually produced)

## Pipeline: from `prompt_rig.py` to a written `.rig` file

The whole run is one call to `create_rig_from_prompt()` in
[prompt_rig.py](prompt_rig.py), which drives four stages. With progress
output enabled (the default), each stage prints a `[n/4]` marker so a long-running
call never looks hung.

```mermaid
sequenceDiagram
    participant CLI as prompt_rig.py (CLI)
    participant Agent as RigAIAgent
    participant OpenAI as OpenAI API
    participant Builder as RigBuilder
    participant Disk as Rigs/ Blocks/ OutRigs/

    CLI->>Agent: [1/4] RigAIAgent(RigAIAgentConfig)
    CLI->>OpenAI: [2/4] call_llm_for_rig_spec(prompt)
    Note right of CLI: system prompt + full HeadRush<br/>library JSON + strict json_schema
    OpenAI-->>CLI: rig spec JSON
    CLI->>Agent: [3/4] plan_from_llm_json(json)
    Agent->>Agent: normalize_spec / validate_spec<br/>(per chain entry)
    CLI->>Agent: [4/4] compile_spec(spec, out_path)
    Agent->>Builder: RigBuilder(rig_dir, layout_mode)
    Builder->>Disk: scan 270 donor .rig files
    Builder->>Disk: scan Blocks/*/*.block (gap-fill)
    Agent->>Builder: set_meta / clear_chain
    loop each chain entry
        Agent->>Builder: add_comp / add_amp / add_ir / ...
        Builder->>Builder: resolve template, pick slot,<br/>validate + apply params
    end
    Agent->>Builder: export(out_path)
    Builder->>Disk: write <name>.rig
    CLI->>Disk: write <name>.spec.json
```

### [1/4] Initialize the agent

`RigAIAgent(RigAIAgentConfig(rig_dir=..., layout_mode="compact", verbose=...))`
([rig_ai_agent.py](rig_ai_agent.py)) is created. This is just configuration at this
point — no filesystem or network I/O yet. It wraps `LIBRARY`, the embedded,
PDF-derived catalog of every HeadRush block/model/parameter
([headrush_effects_library_embedded.py](headrush_effects_library_embedded.py)).

### [2/4] Ask the LLM for a rig spec

`call_llm_for_rig_spec()` in [prompt_rig.py](prompt_rig.py):

1. Reads `OPENAI_API_KEY` (loaded from `.env` via `python-dotenv` at import time).
2. Loads `get_prompt_library()` — a trimmed view of the embedded library
   (20 categories, ~86 block types, every model and every parameter's `id` +
   `display` label) with only unused metadata (`title`/`subtitle`/top-level
   `stats`/the `*_count` fields) stripped out. Every name the model might need to
   reference is still present; local validation still uses the full, untrimmed
   `get_library()`/`LIBRARY` separately. Cached after the first call.
3. Builds the **system prompt** (`agent.system_prompt()`): hard rules telling the
   model to output a normalized JSON *rig spec* (not raw `.rig` structure), use only
   exact names from the supplied library, keep to a single linear chain, and prefer
   conservative/playable parameter values.
4. Builds the **user prompt** as *static content first, variable request last*: the
   strict output rules and the full trimmed library JSON come first, and the user's
   actual request is appended at the very end. This ordering matters — every call
   shares an identical, very long prefix, which is what lets OpenAI's automatic
   prompt caching apply to the ~99% of the message that never changes between runs.
   Putting the variable text first (the old behavior) would break that prefix match
   on every single call.
5. Sends both to `client.responses.create()` with a strict JSON Schema
   (`rig_spec_schema`) describing the expected shape — `meta` (name/author/color/tempo),
   `layout_mode`, and a `chain` array of blocks with `kind`, `display_name`,
   `preset_name`, `model_type`, `cab_type`, `ir_value`, `section`, and `params`.

This network call is still the slow part of the whole pipeline — the prompt is
large, so a single request can take a while, especially on the first call before
any caching benefit kicks in. With progress output on, the prompt size and elapsed
time are printed around this call so it's clear the process is working, not stuck.

6. The raw JSON text response is sanity-parsed and returned.

### [3/4] Parse and validate the LLM's spec

`agent.plan_from_llm_json()`:

1. `json.loads()` the raw text into a `spec` dict.
2. `normalize_spec()` fills in any missing `meta.author` / `meta.color` /
   `meta.tempo` / `layout_mode` / `chain` from the agent's defaults.
3. `validate_spec()` walks every chain entry and:
   - Converts a `params` array (`[{"name":...,"value":...}]`) into a plain dict.
   - `normalize_block_params()` — rewrites a small set of common aliases (e.g.
     `Mid`→`Middle`, `Output`/`OutputLevel`→`Gain`, compressor `Level`/`Makeup`→`Gain`,
     amp `Gain`→`GainA`, `Depth`→`TremDepth`).
   - `normalize_block_identity()` — cleans up naming mistakes like `"Default Gate"`
     → `display_name="Gate"`, and fills `model_type`/`cab_type`/`ir_value` from
     `display_name` for amp/cab/ir entries.
   - Kind-specific validation against the embedded library: **amp** blocks must
     resolve to a real model (fuzzy-matched via `resolve_amp_model_name`) and every
     param must belong to that model; **cab**/**ir** just need a type/value present;
     other effect kinds are soft-validated (checked if the name resolves in the
     library, otherwise left for `RigBuilder` to resolve).

Any failure here raises `RigAIAgentError` with the invalid field/params called out.

### [4/4] Compile the spec into a `.rig` file

`agent.compile_spec()` does the real construction work, entirely through
[rig_builder.py](rig_builder.py)'s `RigBuilder`:

**Building the template registry** (`RigBuilder.__init__`) — this is the part your
question specifically calls out, since it's what makes generated rigs structurally
valid for the real device instead of hand-guessed JSON:

1. **Pick a donor rig.** Prefers `084 JUMP SWING.rig` or `259 FUNKY BASS.rig` in
   `Rigs/`, else the first `.rig` file alphabetically. This donor supplies the outer
   JSON envelope and the base `Chain`/`Rig`/`Input`/`Output` nodes that every
   generated rig is built on top of.
2. **Scan every donor rig.** All 270 `.rig` files in `Rigs/` are parsed, and one
   example node is kept per block type actually seen in a real factory rig
   (first-seen wins). Each block's chain slot (1–11) is also tallied
   (`slot_counts`), which is how the builder later infers whether an unfamiliar
   block belongs in the pre/amp/cab/post/volume section of the chain.
3. **Fill the gaps from real device dumps.** The 270 factory rigs only exercise
   roughly 50 of the device's actual block types — blocks like Gate, IR, or Panner
   never happen to appear in a saved factory patch. For every block type still
   missing, `_scan_block_library()` reads one representative `.block` file from the
   matching `Blocks/<TYPE>/` folder (86 folders, captured directly from the device)
   and keys it by the display name embedded in that file. Since a raw `.block` dump
   only contains the tweakable parameters — not the `PresetName`/`On`/`Colour`
   wrapper a `.rig` chain slot needs — `_apply_block_envelope()` adds those three
   fields before the block is accepted into the registry.
4. Builds normalized name indexes against the embedded PDF library so
   loosely-typed block/model names (from the LLM or a caller) resolve to the
   library's canonical spelling.

**Applying the spec:**

5. `builder.set_meta(name, author, color, tempo)` from `spec["meta"]`.
6. `builder.clear_chain()`.
7. For each chain entry, in order, `compile_spec` dispatches by `kind` to the
   matching builder method — `add_comp`, `add_overdrive`, `add_eq`, `add_wah`,
   `add_filter`, `add_modulation`, `add_delay`, `add_reverb`, `add_amp`, `add_cab`,
   `add_ir`, `add_volume`, or generic `add_block`. Each of these, via `_put_block()`:
   - Resolves the requested name to a concrete template (`_resolve_template_name`):
     exact match → canonical PDF name → fuzzy substring match → same-PDF-category
     fallback (preferring whichever template appears most often in real rigs).
   - Picks a chain slot: an explicit `slot=`, otherwise the block's usual section
     (compact layout — the default — just takes the first open slot 1–11; canonical
     layout enforces pre=1–5 / amp=6 / cab=7 / post=8–10 / volume=11).
   - Deep-copies the template node, sets `On.state`, sets `PresetName` (mirrored to
     `PresetName2` for stereo-paired blocks) if a preset was given.
   - Validates every supplied param against that block's real parameter set from the
     embedded PDF library (expanded for primary/secondary and Mid/Middle aliasing) —
     an unknown param raises `RigBuilderError` immediately rather than silently being
     dropped or written somewhere wrong.
   - Writes each param value into the node and stores `(display_name, node)` in that
     chain slot.
8. `builder.export(output_path)`:
   - `_build_patch()` assembles the final `Patch.children`: the base `Chain` /
     `Rig` / `Input` / `Output` nodes (copied from the donor, patched with the new
     name/tempo/output volume and each slot's `ModuleTypeN` string), plus every
     filled chain slot's node. Any slot not used by the spec stays `"Empty Slot"`.
   - The donor's outer envelope and `content` are deep-copied, `Patch` is swapped
     for the newly built one, a fresh `id` (UUID4) is assigned, and
     `prog_num`/`readonly` are reset.
   - The result is written to `<output_dir>/<SafeName>.rig` as the final,
     device-loadable file.

Back in `create_rig_from_prompt()`, unless `--no-spec` was passed, the normalized
spec from step 3 is also dumped to `<output_dir>/<SafeName>.spec.json`.

## Progress output

Because step 2's LLM call embeds the full ~550 KB library JSON in the prompt, it can
take a while with no other feedback. By default the whole pipeline prints its
progress: the `[1/4]`–`[4/4]` stage markers, prompt size and elapsed time around the
OpenAI call, per-chain-entry validation, donor/block-library scan counts, and each
chain slot as it's filled. Pass `--quiet` to suppress all of it, or construct
`RigAIAgentConfig(..., verbose=False)` / `RigBuilder(..., verbose=False)` directly if
you're driving the builder from your own script.

## Other files in this repo

- [rig_builder_from_template.py](rig_builder_from_template.py) — an older,
  single-donor-rig builder (predates the template-registry approach above). Not
  used by `prompt_rig.py`.
- [rig_schema.py](rig_schema.py) / [rig_parser.py](rig_parser.py) /
  [rig_exporter.py](rig_exporter.py) — a minimal, separate schema/parse/export
  trio for reading an existing `.rig` file back into a plain `RigSpec`. Not part of
  the generation pipeline.
- [Schemas/](Schemas/) — a standalone extractor (`mx5_schema_extractor.py`) and its
  output, used to derive structural rules from the donor rigs. Not imported by the
  live pipeline.
- [builder_test_clean.py](builder_test_clean.py) /
  [builder_test_clean_reverb.py](builder_test_clean_reverb.py) — small scripts that
  exercise `RigBuilder` directly, without the LLM/agent layer.
