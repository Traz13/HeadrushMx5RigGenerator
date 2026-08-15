# HeadRush MX5 Rig Generator

Generates HeadRush MX5 `.rig` files from a plain-English prompt, using an LLM in two
passes — plan the chain, then fill in its parameters — and a template-driven builder
to turn that plan into a real, device-loadable rig file — assembled from **structural
templates harvested from real `.rig` files and raw per-block dumps captured from the
device**, not guessed from scratch.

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

Or launch the desktop GUI (see [GUI](#gui) below):

```
python run_gui.py
```

Optional CLI flags:

| Flag | Default | Purpose |
|---|---|---|
| `--rig-dir` | `./Rigs` | Directory of donor `.rig` files used as structural templates |
| `--output-dir` | `./OutRigs` | Where the generated `.rig` (and `.spec.json`) are written |
| `--model` | `gpt-5-mini` | OpenAI model used for both LLM passes |
| `--no-spec` | off | Skip writing the intermediate `<name>.spec.json` |
| `--quiet` | off | Suppress the step-by-step progress output described below |

Two files are written per run into `--output-dir`:

- `<SafeName>.rig` — the actual HeadRush MX5 rig file
- `<SafeName>.spec.json` — the normalized, validated intermediate spec (handy for debugging what the LLM actually produced)

## Pipeline: from `prompt_rig.py` to a written `.rig` file

The whole run is one call to `create_rig_from_prompt()` in
[prompt_rig.py](prompt_rig.py), which drives five stages across **two LLM calls**
instead of one. With progress output enabled (the default), each stage prints a
`[n/5]` marker so a long-running call never looks hung.

Splitting generation into two passes exists because of one fact about the embedded
library: **every model within a block shares an identical parameter signature** —
verified across all 138 block types, 1,208 models. "Model" only ever changes which
names are available to pick from; it never changes the parameter shape. A single
call that hands the model the full per-model library (~526 KB, ~131K tokens) just to
plan AND fill values in one shot pays for over a thousand parameter lists it never
uses. Passing 1 only needs block/model *names* (~24 KB, ~6K tokens) to decide the
chain; pass 2 only needs the real parameters for the handful of blocks pass 1 chose
(typically a few KB).

```mermaid
sequenceDiagram
    participant CLI as prompt_rig.py (CLI)
    participant Agent as RigAIAgent
    participant OpenAI as OpenAI API
    participant Builder as RigBuilder
    participant Disk as Rigs/ Blocks/ .cache/ OutRigs/

    CLI->>Agent: [1/5] RigAIAgent(RigAIAgentConfig)
    CLI->>Builder: [2/5] RigBuilder(rig_dir, layout_mode)
    Builder->>Disk: load registry from .cache/ (hit) or<br/>scan 270 donor rigs + Blocks/ dumps (miss)
    CLI->>OpenAI: [3/5] call_llm_for_chain_plan(prompt)
    Note right of CLI: plan_system_prompt + block/model<br/>NAME index only (~6K tokens) + strict schema
    OpenAI-->>CLI: chain plan JSON (kind/model/preset - no params)
    CLI->>Agent: normalize_spec / normalize_block_identity
    CLI->>Agent: build_fill_reference(chain_plan, builder)
    Agent->>Builder: get_param_range() per candidate param
    CLI->>OpenAI: [4/5] call_llm_for_param_fill(chain_plan)
    Note right of CLI: fill_system_prompt + per-block param<br/>ids/labels + mined ranges (a few KB)
    OpenAI-->>CLI: param values JSON, keyed by chain index
    CLI->>Agent: merge_plan_and_fill -> plan_from_spec_dict<br/>(validate_spec)
    CLI->>Agent: [5/5] compile_spec(spec, out_path, builder=builder)
    loop each chain entry
        Agent->>Builder: add_comp / add_amp / add_ir / ...
        Builder->>Builder: resolve template, pick slot,<br/>validate + apply params,<br/>warn on mined-range outliers
    end
    Agent->>Builder: export(out_path)
    Builder->>Disk: write <name>.rig
    CLI->>Disk: write <name>.spec.json
```

### [1/5] Initialize the agent

`RigAIAgent(RigAIAgentConfig(rig_dir=..., layout_mode="compact", verbose=...))`
([rig_ai_agent.py](rig_ai_agent.py)) is created. This is just configuration at this
point — no filesystem or network I/O yet. It wraps `LIBRARY`, the embedded,
PDF-derived catalog of every HeadRush block/model/parameter (20 categories, 138
block types, 1,208 models, 11,537 parameters —
[headrush_effects_library_embedded.py](headrush_effects_library_embedded.py)).

### [2/5] Prepare the template registry

A [rig_builder.py](rig_builder.py) `RigBuilder(rig_dir, blocks_dir, layout_mode,
verbose)` is constructed once, up front, and reused for the rest of the run (both
pass 2's range hints and the final compile) rather than rebuilt per use.

Building the registry is what makes generated rigs structurally valid for the real
device instead of hand-guessed JSON — but it's also fully deterministic given
`Rigs/` and `Blocks/`, so it's cached to disk (`compute_registry_fingerprint`,
`get_registry_cache_status`, `build_registry_cache`) and only actually rescanned
when those folders change:

1. **Check the cache.** A fingerprint (file paths + sizes + mtimes — no file
   contents, so this is cheap even on a cache miss) is compared against
   `.cache/template_registry_<hash>.json`, one file per distinct `(rig_dir,
   blocks_dir)` pair. A match skips straight to step 5.
2. **Scan every donor rig.** All 270 `.rig` files in `Rigs/` are parsed. One example
   node is kept per block type actually seen in a real factory rig (first-seen
   wins, currently 53 block types); every rig's chain slot placement (1–11) is
   tallied (`slot_counts`); and every numeric parameter value across every rig is
   folded into a running min/max/count per `(block, param_id)` — `param_ranges`.
3. **Fill the gaps from real device dumps.** The 270 factory rigs only exercise
   ~53 of the device's block types — blocks like Gate, IR, or Panner never happen
   to appear in a saved factory patch. For each block type still missing,
   `_scan_block_dumps()` reads one representative `.block` file from the matching
   `Blocks/<TYPE>/` folder (86 folders, captured directly from the device) and
   `_apply_block_envelope()` adds the `PresetName`/`On`/`Colour` wrapper fields a
   raw dump doesn't have — bringing the registry to 100 block types total, and
   contributing a (single-sample) range for each gap-filled block's parameters.
4. Builds normalized name indexes against the embedded PDF library so
   loosely-typed block/model names resolve to the library's canonical spelling.
5. **Write the cache** (skipped on a hit) so the next `RigBuilder(...)` — even in a
   fresh process — skips straight back to step 1.

`RigBuilder.get_param_range(display_name, param_id)` / `describe_param_ranges()`
query the mined data (alias-aware: tries `Mid`↔`Middle`, primary↔secondary `...2`
before giving up). This is *empirically observed* data — "what real presets
happened to use" — never a device-declared limit, which matters later in step 5.

### [3/5] Pass 1 — plan the chain

`call_llm_for_chain_plan()` in [prompt_rig.py](prompt_rig.py):

1. Reads `OPENAI_API_KEY` (loaded from `.env` via `python-dotenv` at import time).
2. Builds `agent.build_plan_library(builder=builder)` — category → block → the list
   of model/preset names to pick from, with **no parameter data at all** (see above
   for why that's safe to omit here). Passing `builder` also **filters out blocks
   with no structural template** (50 of 132 block names exist in the PDF catalog but
   were never captured in a donor rig or a `Blocks/` dump — e.g. "Kill Seq" — and
   would always fail at compile time no matter how well-formed the spec is), which
   shrinks this further (~82 buildable block names vs. 132 total) and stops the
   model from ever being offered a name it can't actually build. For **Amp** and
   **Cab** it goes one step further — see
   [Model verification](#model-verification-whats-actually-confirmed-on-this-hardware)
   below — splitting each block's model list into `models` (confirmed against real
   device data) and `unverified_models` (documented in the PDF but never actually
   observed), and **IR** gets no model list at all, ever.
3. Builds `agent.plan_system_prompt()` — hard rules scoped to *identity* decisions
   only (`RigAIAgent.PLAN_RULE_KEYS`): use only exact library names, one linear
   chain, correct field for each kind (`display_name` vs. `model_type` vs.
   `cab_type` vs. `ir_value`), no parameters yet.
4. Builds the user prompt as *static content first, variable request last*: the
   rules and plan library come first, the user's actual request last. This ordering
   matters — every call to this pass shares an identical, long prefix, which is
   what lets OpenAI's automatic prompt caching apply to the part that never changes
   between runs.
5. Sends both to `client.responses.create()` with a strict JSON Schema
   (`PLAN_SCHEMA`) — `meta`, `layout_mode`, and a `chain` array of
   `kind`/`display_name`/`preset_name`/`model_type`/`cab_type`/`ir_value`/`section`.
   Deliberately no `params` property in this schema.
6. The parsed plan is run through `normalize_spec()` and, per entry,
   `normalize_block_identity()` — cleaning up naming mistakes like `"Default Gate"`
   → `display_name="Gate"` — *before* pass 2 needs to resolve these names against
   the library.
7. **Defense in depth:** filtering the offered names in step 2 doesn't *guarantee*
   the model won't still name something from its own training-data knowledge of
   HeadRush terminology (the schema has no hard enum over 1,208 names to stop it),
   so every chosen block is checked against `builder.can_build()` right here — if
   anything has no structural template, `create_rig_from_prompt()` raises a clear
   `RigAIAgentError` immediately, before spending a second LLM call on pass 2.

### [4/5] Pass 2 — fill in parameter values

`call_llm_for_param_fill()`:

1. `agent.build_fill_reference(chain_plan, builder)` resolves each block pass 1
   chose back to its real parameter ids + display labels
   (`param_defs_for_lookup()` — reusing `resolve_library_entry()`'s fuzzy matching),
   and attaches a `"range": [min, max]` hint from the mined `param_ranges` wherever
   at least 5 real samples back it up (`RigAIAgent.FILL_RANGE_MIN_SAMPLES`).
2. Builds `agent.fill_system_prompt()` — rules scoped to *parameter values* only
   (`RigAIAgent.FILL_RULE_KEYS`): don't invent param names, use the given shape,
   prefer conservative/playable values, and treat any `"range"` hint as a strong
   (not hard) signal.
3. Sends both to OpenAI with a strict JSON Schema (`FILL_SCHEMA`) — a `chain` array
   of `{"index": ..., "params": [...]}`. This whole request is typically a few KB,
   since it's scoped to only the blocks pass 1 picked (5–8, usually).
4. `agent.merge_plan_and_fill()` combines pass 1's identities with pass 2's values,
   matched by the explicit `index` pass 2 echoes back (not array position), so a
   dropped or reordered entry is left with empty params instead of silently
   attaching the wrong values to the wrong block.

The merged result goes through `agent.plan_from_spec_dict()` — the same
`normalize_spec()` / `validate_spec()` the old single-pass pipeline used, unchanged.
`validate_spec()` still does everything it always did: converts the `params` array
to a dict, re-runs `normalize_block_params()` (common aliases like `Output`→`Gain`)
and `normalize_block_identity()`, and validates **amp** blocks resolve to a real
model with every param belonging to it, while other kinds are soft-validated.

### [5/5] Compile the spec into a `.rig` file

`agent.compile_spec(spec, out_path, builder=builder)` reuses the `RigBuilder` from
step 2 (no second registry scan) to do the real construction work:

1. `builder.set_meta(name, author, color, tempo)` from `spec["meta"]`, and
   `builder.set_layout_mode(...)` in case pass 1 chose something other than the
   default `"compact"`.
2. `builder.clear_chain()`.
3. For each chain entry, in order, `compile_spec` dispatches by `kind` to the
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
     embedded PDF library — an unknown param raises `RigBuilderError` immediately.
   - `_warn_on_param_range_outliers()` checks each value against the mined
     `param_ranges` (padded ±20% of the observed span, skipped below 5 samples) and
     logs an informational note if it's well outside what real presets used — never
     blocking or clamping the build, since this is observed data, not a declared
     device limit.
   - Writes each param value into the node and stores `(display_name, node)` in that
     chain slot.
4. `builder.export(output_path)`:
   - `_build_patch()` assembles the final `Patch.children`: the base `Chain` /
     `Rig` / `Input` / `Output` nodes (copied from the donor, patched with the new
     name/tempo/output volume and each slot's `ModuleTypeN` string), plus every
     filled chain slot's node. Any slot not used by the spec stays `"Empty Slot"`.
   - The donor's outer envelope and `content` are deep-copied, `Patch` is swapped
     for the newly built one, a fresh `id` (UUID4) is assigned, and
     `prog_num`/`readonly` are reset.
   - The result is written to `<output_dir>/<SafeName>.rig` as the final,
     device-loadable file.

Back in `create_rig_from_prompt()`, unless `--no-spec` was passed, the merged and
validated spec is also dumped to `<output_dir>/<SafeName>.spec.json`.

## Model verification: what's actually confirmed on this hardware

The embedded PDF library almost certainly isn't MX5-specific — it documents a
"Vocal" category (HeadRush's separate VX5 vocal processor, not a guitar unit) and
roughly 70% more effect blocks than the MX5's officially advertised ~74 FX. So for
most blocks, the PDF's name list is trusted as-is — but for **Amp** and **Cab**,
where the "model" is a literal selector value the device writes into the file
(`Type` / `CabType`), the same disk scan that builds the template registry also
mines every real value ever actually observed, across all 270 donor rigs and every
`Blocks/` dump (`RigBuilder.get_selector_values()`). Matching is normalized, not
exact-string — real captures and the PDF drift on spelling for the same model (e.g.
the device wrote `"93 MS30"`, the PDF documents `"93 MS-30"`).

As of the last cache rebuild: **31 of 53 Amp models** and **15 of 15 Cab models**
are device-verified this way. `build_plan_library()` offers the verified set as
`models` and the rest as a separately-labeled `unverified_models`, and
`plan_system_prompt()` tells the LLM to prefer `models`, falling back to
`unverified_models` only when the request specifically needs something outside the
verified set.

**IR is handled differently, not just filtered.** IRs are open-ended, user-loaded
files — HeadRush ships 300+ factory IRs plus "virtually unlimited" custom ones, so
there is no fixed catalog to verify against in the first place (this repo has
confirmed exactly zero named IRs in any donor rig or `Blocks/` dump). Rather than
trust the PDF's 30-entry guess, the IR block is always offered with an empty model
list (`RigAIAgent.NO_CATALOG_BLOCKS`), the LLM is explicitly told never to invent
one (`OUTPUT_RULES["no_ir_naming"]`), and `RigBuilder.add_ir()` accepts no name at
all — it leaves the block at its real captured default (an empty string, i.e. no IR
loaded) rather than guessing. Selecting a real IR is a manual, on-device step after
loading the rig, the same as it would be for any HeadRush user.

This data lives in the same on-disk cache as the template registry
(`registry["selector_values"]`) and grows automatically as more donor rigs or
`Blocks/` dumps are added — no manual re-verification needed, just a cache rebuild
(Settings tab → Rebuild Cache, or delete `.cache/` and regenerate a rig).

## Progress output

By default the whole pipeline prints its progress: the `[1/5]`–`[5/5]` stage
markers, prompt size and elapsed time around each of the two OpenAI calls, cache
hit/miss for the template registry, per-chain-entry validation, and each chain slot
as it's filled (plus any mined-range outlier notes from step 5). Pass `--quiet` to
suppress all of it, or construct `RigAIAgentConfig(..., verbose=False)` /
`RigBuilder(..., verbose=False)` directly if you're driving the builder from your
own script.

## GUI

`python run_gui.py` launches a PySide6 desktop app ([gui/](gui/)) with three tabs:

- **Generate** — the prompt box and a live progress view. Generation runs in a
  separate `python desktop_bridge.py` subprocess ([gui/bridge.py](gui/bridge.py))
  so the UI thread never blocks; its `[n/5]` stdout lines drive the same 5-stage
  progress bar described above (`gui/generate_tab.py`'s `STAGE_RE`/`STAGE_LABELS` —
  keep these in sync with `prompt_rig.py`'s stage count if that ever changes again).
- **History** — browses previously generated rigs in the output directory.
- **Settings** — rig/output directories, default model, and a **Template Cache**
  panel showing whether the on-disk registry cache (see step 2 above) exists and is
  fresh for the current `Rigs/`/`Blocks/` paths, with a Build/Rebuild Cache button
  that runs the scan on a background `QThread` (`gui/cache_worker.py`) so it never
  blocks the UI.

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
- [desktop_bridge.py](desktop_bridge.py) — thin CLI entry point the GUI's
  `RigGenerationWorker` shells out to; calls `create_rig_from_prompt()` directly
  (no logic duplicated from `prompt_rig.py`) and prints one final
  `RIG_RESULT_JSON:`-prefixed line the GUI parses for success/failure.
