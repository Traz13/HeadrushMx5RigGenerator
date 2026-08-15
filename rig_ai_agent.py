import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from rig_builder import RigBuilder, RigBuilderError, SELECTOR_FIELDS
from headrush_effects_library_embedded import LIBRARY, get_library


class RigAIAgentError(Exception):
    pass


@dataclass
class RigAIAgentConfig:
    rig_dir: str
    layout_mode: str = "compact"
    default_author: str = "Matt"
    default_color: int = 0
    default_tempo: float = 120.0
    verbose: bool = False


class RigAIAgent:
    """
    AI planner + compiler layer for HeadRush MX5 rigs.

    Responsibilities:
    - use the embedded PDF library as the canonical catalog
    - validate normalized rig specs
    - compile them through RigBuilder v6.2
    """

    def __init__(self, config: RigAIAgentConfig):
        self.config = config
        self.library = LIBRARY

    def _log(self, message: str):
        if self.config.verbose:
            print(message, flush=True)

    # ------------------------------------------------------------------
    # Library helpers
    # ------------------------------------------------------------------

    def _normalize_text(self, text: str) -> str:
        return "".join(ch.lower() for ch in str(text) if ch.isalnum())

    def _iter_library_entries(self):
        data = get_library()

        for category in data.get("categories", []):
            category_name = category.get("name")

            for block in category.get("blocks", []):
                block_name = block.get("name")
                block_models = block.get("models", [])

                # Union of every model's real parameter ids, so a lookup by
                # block name alone (the common case - kind/display_name specs
                # don't pick a specific preset) has something real to
                # validate against instead of an empty placeholder.
                block_param_ids = sorted({
                    p.get("id")
                    for model in block_models
                    for p in model.get("parameters", [])
                    if p.get("id")
                })

                yield {
                    "kind": "block",
                    "category": category_name,
                    "block": block_name,
                    "model": None,
                    "parameters": block_param_ids,
                }

                for model in block_models:
                    model_name = model.get("name")
                    params = [p.get("id") for p in model.get("parameters", []) if p.get("id")]

                    yield {
                        "kind": "model",
                        "category": category_name,
                        "block": block_name,
                        "model": model_name,
                        "parameters": params,
                    }
                    
    def resolve_amp_model_name(self, requested_name: str) -> str:
        """
        Resolve an amp model against the embedded library, allowing:
        - exact match
        - normalized match
        - suffix/contains match
        """
        requested_norm = self._normalize_text(requested_name)

        candidates = []

        for entry in self._iter_library_entries():
            if entry["kind"] != "model":
                continue

            model_name = entry.get("model")
            if not model_name:
                continue

            candidates.append(model_name)

            # exact
            if model_name == requested_name:
                return model_name

            # normalized exact
            if self._normalize_text(model_name) == requested_norm:
                return model_name

        # suffix / contains fallback
        for model_name in candidates:
            model_norm = self._normalize_text(model_name)

            if requested_norm in model_norm or model_norm.endswith(requested_norm):
                return model_name

        raise RigAIAgentError(f"Unknown amp model: {requested_name}")


    def list_amp_model_matches(self, requested_name: str, limit: int = 10) -> list[str]:
        requested_norm = self._normalize_text(requested_name)
        matches = []

        for entry in self._iter_library_entries():
            if entry["kind"] != "model":
                continue

            model_name = entry.get("model")
            if not model_name:
                continue

            model_norm = self._normalize_text(model_name)
            if requested_norm in model_norm or model_norm.endswith(requested_norm):
                matches.append(model_name)

        return sorted(set(matches))[:limit]

    def resolve_library_entry(self, requested_name: str) -> Dict[str, Any]:
        requested_norm = self._normalize_text(requested_name)

        # Exact hit first
        for entry in self._iter_library_entries():
            if entry["model"] == requested_name or entry["block"] == requested_name:
                return entry

        # Normalized hit second
        for entry in self._iter_library_entries():
            if entry["model"] and self._normalize_text(entry["model"]) == requested_norm:
                return entry
            if entry["block"] and self._normalize_text(entry["block"]) == requested_norm:
                return entry

        raise RigAIAgentError(f"Unknown library block/model: {requested_name}")

    def validate_entry_params(self, requested_name: str, params: Dict[str, Any]) -> Dict[str, Any]:
        entry = self.resolve_library_entry(requested_name)
        valid_params = set(entry.get("parameters", []))
        invalid_params = sorted([k for k in params.keys() if k not in valid_params]) if valid_params else []

        return {
            "entry": entry,
            "valid_params": sorted(valid_params),
            "invalid_params": invalid_params,
        }

    def list_known_models(self, search: Optional[str] = None) -> List[str]:
        results = set()
        needle = (search or "").lower()

        for entry in self._iter_library_entries():
            if entry["block"] and (not needle or needle in entry["block"].lower()):
                results.add(entry["block"])
            if entry["model"] and (not needle or needle in entry["model"].lower()):
                results.add(entry["model"])

        return sorted(results)

    def list_model_params(self, model_name: str) -> List[str]:
        try:
            result = self.validate_entry_params(model_name, {})
            return result.get("valid_params", [])
        except RigAIAgentError:
            return []

    # ------------------------------------------------------------------
    # Prompt guidance
    # ------------------------------------------------------------------

    # Single source of truth for every hard constraint told to the model.
    # Three call sites need this text - the system prompt, prompt_rig.py's
    # static_block (prepended to the user message, before the library JSON,
    # for prompt-cache prefix reasons), and build_user_prompt()'s short
    # reminder (after the library JSON, next to the actual request, so key
    # constraints aren't diluted by ~130K tokens of library JSON sitting in
    # between). They used to each hand-write their own paraphrase of these
    # rules, which had already drifted into inconsistent wording across the
    # three copies. Keyed so a caller can pull just a few rules (see
    # build_user_prompt) without repeating the full list a third time.
    OUTPUT_RULES: Dict[str, str] = {
        "known_names": (
            "Use only block names, model names, preset names, IR names, and "
            "parameter names that exist in the provided HeadRush library JSON."
        ),
        "no_aliases": "Do not invent aliases.",
        "no_invented_params": (
            "Do not rename or invent parameter names; if a parameter is not "
            "present on the chosen model, do not include it."
        ),
        "informal_mapping": (
            "If a user uses informal tone language, map it to the closest "
            "exact library entry and use that exact spelling."
        ),
        "params_shape": (
            "Represent params as an array of objects: "
            '[{"name":"GainA","value":72},{"name":"Bass","value":58}]'
        ),
        "single_chain": "Use a single linear chain.",
        "compact_layout": "Prefer compact layout unless asked otherwise.",
        "playable_values": "Prefer conservative, playable values.",
        "json_only": "Output JSON only, matching the required schema.",
        "display_name_canonical": (
            '"display_name" must be the exact, canonical block/model name '
            'from the library, such as "Gate" or "AIR Delay".'
        ),
        "no_preset_in_display_name": (
            'Do not put preset-like names such as "Default Gate" into '
            '"display_name"; use "Gate" and put preset text in "preset_name" only.'
        ),
        "ir_value_field": 'For IR blocks, put the IR name in "ir_value", not "display_name".',
        "cab_type_field": 'For cab blocks, put the cab name in "cab_type", not "display_name".',
        "model_type_field": 'For amp blocks, put the amp model in "model_type", not "display_name".',
        "display_name_for_effects": (
            'Use "display_name" for effect blocks like Gate, AIR Delay, or White Boost.'
        ),
        "prefer_verified_models": (
            'Some blocks list two sets of model names: "models" (confirmed against real '
            'device data) and "unverified_models" (documented but never confirmed on this '
            'hardware). Always prefer a name from "models"; only use "unverified_models" if '
            "the request specifically needs something not in the verified set."
        ),
        "no_ir_naming": (
            "IR blocks have no fixed catalog of real names available - never invent or guess "
            'a specific IR; leave "ir_value" null and let the user pick a real IR on the '
            "device after loading the rig."
        ),
    }

    # Generation is two passes (see prompt_rig.py): pass 1 plans WHICH blocks
    # and WHICH model/preset each one uses (no parameter values yet), pass 2
    # fills in parameter values for just the blocks pass 1 chose. Splitting
    # OUTPUT_RULES keys per pass means each pass's prompt only carries the
    # rules relevant to what it's actually deciding.
    PLAN_RULE_KEYS: Sequence[str] = (
        "known_names",
        "no_aliases",
        "informal_mapping",
        "single_chain",
        "compact_layout",
        "json_only",
        "display_name_canonical",
        "no_preset_in_display_name",
        "ir_value_field",
        "cab_type_field",
        "model_type_field",
        "display_name_for_effects",
        "prefer_verified_models",
        "no_ir_naming",
    )
    FILL_RULE_KEYS: Sequence[str] = (
        "no_invented_params",
        "params_shape",
        "playable_values",
        "json_only",
    )

    def rules_block(self, heading: Optional[str] = None, keys: Optional[Sequence[str]] = None) -> str:
        """Render OUTPUT_RULES (or a subset, via `keys`) as a bulleted list,
        in canonical order, optionally under `heading`."""
        chosen = self.OUTPUT_RULES.values() if keys is None else (self.OUTPUT_RULES[k] for k in keys)
        lines = [heading] if heading else []
        lines.extend(f"- {rule}" for rule in chosen)
        return "\n".join(lines)

    def plan_system_prompt(self) -> str:
        intro = (
            "You are an assistant that plans HeadRush MX5 rig signal chains.\n\n"
            "This is pass 1 of 2: choose WHICH blocks belong in the chain and "
            "WHICH exact model/preset each one uses. Parameter values are not "
            "chosen yet - that happens in a second pass once the exact blocks "
            "are known, against a reference scoped to just those blocks."
        )

        shape = """Output JSON with this shape:
{
  "meta": {
    "name": "...",
    "author": "...",
    "color": 0,
    "tempo": 120
  },
  "layout_mode": "compact",
  "chain": [
    {
      "kind": "comp|overdrive|amp|cab|ir|delay|reverb|eq|modulation|wah|filter|volume|block",
      "display_name": "...",
      "preset_name": "...",
      "model_type": "...",
      "cab_type": "...",
      "ir_value": "...",
      "section": "..."
    }
  ]
}
Do not include a "params" field - that is added in pass 2."""

        return f"{intro}\n\n{self.rules_block('Hard rules:', keys=self.PLAN_RULE_KEYS)}\n\n{shape}"

    def plan_user_prompt(self, user_request: str) -> str:
        reminder = self.rules_block(keys=["single_chain", "json_only"])
        return f"""Plan a HeadRush MX5 rig chain for this request:

{user_request}

{reminder}""".strip()

    def fill_system_prompt(self) -> str:
        intro = (
            "You are an assistant that fills in parameter values for a "
            "HeadRush MX5 rig chain.\n\n"
            "This is pass 2 of 2. The signal chain and every block's exact "
            "model/preset were already chosen in pass 1. For each chain "
            "entry below, choose values only for its listed parameters."
        )

        guidance = (
            'Some parameters include a "range": [min, max] - the span of '
            "values real HeadRush presets actually used for that exact "
            "parameter. It is not a device-enforced limit, just a strong "
            "signal for what a conservative, playable value looks like: "
            "stay within it unless the request clearly calls for something "
            "more extreme (e.g. \"max out the gain\", \"as dark as possible\")."
        )

        shape = """Output JSON with this shape:
{
  "chain": [
    {"index": 0, "params": [{"name":"GainA","value":72}]}
  ]
}
Include exactly one entry per chain index given below, in any order, even
if its params array ends up empty."""

        return (
            f"{intro}\n\n"
            f"{self.rules_block('Hard rules:', keys=self.FILL_RULE_KEYS)}\n\n"
            f"{guidance}\n\n{shape}"
        )

    def fill_user_prompt(self, reference: List[Dict[str, Any]]) -> str:
        return (
            "Fill in parameter values for these chain entries:\n\n"
            + json.dumps(reference)
        )

    # ------------------------------------------------------------------
    # Two-pass library views / merge
    #
    # The full embedded library (~131K tokens) stores a parameter list per
    # *model*, but every model within a block shares an identical parameter
    # signature (verified across all 138 blocks - "model" only ever changes
    # which names are available to pick, never the parameter shape). So pass
    # 1 only needs block/model *names* (build_plan_library, ~6K tokens) to
    # decide chain identity, and pass 2 only needs the real parameter ids for
    # the handful of blocks actually chosen (build_fill_reference, a few KB) -
    # nothing in between ever needs the other ~1,200 models' parameter lists.
    # ------------------------------------------------------------------

    # Below this many real samples, a mined range is too thin to be worth
    # showing the model - see RigBuilder's own _RANGE_WARNING_MIN_SAMPLES,
    # which this mirrors for the same reason.
    FILL_RANGE_MIN_SAMPLES = 5

    # Blocks whose "models" are really a device selector field (see
    # rig_builder.py's _SELECTOR_FIELDS) rather than presets - the PDF names
    # here can be split into verified (device-observed) vs unverified
    # (documented only) using RigBuilder.get_selector_values(). IR is
    # deliberately not in this map - it gets its model list dropped to
    # empty entirely, further down, since it has no fixed catalog at all
    # (open-ended, user-loaded files) rather than a partially-verified one.
    SELECTOR_BLOCKS: Dict[str, str] = {"Amp": "Type", "Cab": "CabType"}

    # No fixed catalog exists for IR names (open-ended, user-loaded files),
    # and none has ever been observed in this repo's real captures either -
    # unlike Amp/Cab, there's no "verified subset" to fall back to, so this
    # block's model list is always dropped to empty rather than tiered.
    NO_CATALOG_BLOCKS = {"IR"}

    def build_plan_library(self, builder: Optional[RigBuilder] = None) -> Dict[str, Any]:
        """Minimal index for pass 1: category -> block -> the list of
        model/preset names to pick from. No parameter data at all.

        Some blocks exist in the PDF parameter catalog (real name, real
        params) but were never captured in a donor rig or a Blocks/ dump -
        RigBuilder has no structural template for them, so picking one
        always fails at compile time no matter how well-formed the rest of
        the spec is (e.g. "Kill Seq": a real Rhythmic-category block with
        no donor rig or Blocks/ example anywhere). When `builder` is given,
        those are filtered out here instead, so pass 1 is never offered a
        name it can't actually build.

        For SELECTOR_BLOCKS (Amp, Cab), the PDF's model list is further
        split into "models" (confirmed by a real Type/CabType value
        somewhere in Rigs/ or Blocks/) and "unverified_models" (documented
        in the PDF but never actually observed on real hardware) - e.g. only
        30 of the PDF's 53 amp models have ever been confirmed. Both are
        offered, but plan_system_prompt() tells the model to prefer the
        verified set. NO_CATALOG_BLOCKS (IR) get an empty model list
        instead, unconditionally - see the class docstring above.
        """
        data = get_library()
        buildable = set(builder.list_block_templates()) if builder is not None else None

        categories = []
        for category in data["categories"]:
            blocks = []
            for block in category["blocks"]:
                name = block["name"]
                if buildable is not None and name not in buildable:
                    continue

                model_names = [m["name"] for m in block["models"]]
                entry: Dict[str, Any] = {"name": name}

                if name in self.NO_CATALOG_BLOCKS:
                    entry["models"] = []
                elif builder is not None and name in self.SELECTOR_BLOCKS:
                    # Normalized (not exact) match - independently-typed real
                    # captures and PDF names drift on punctuation/case for
                    # the same real model (e.g. device "93 MS30" vs PDF
                    # "93 MS-30"; same pattern as "Black OP" vs "Black Op"
                    # found earlier). An exact-string compare undercounts
                    # verified models by treating spelling drift as absence.
                    verified_norm = {
                        self._normalize_text(v)
                        for v in builder.get_selector_values(name, self.SELECTOR_BLOCKS[name])
                    }
                    entry["models"] = [m for m in model_names if self._normalize_text(m) in verified_norm]
                    unverified = [m for m in model_names if self._normalize_text(m) not in verified_norm]
                    if unverified:
                        entry["unverified_models"] = unverified
                else:
                    entry["models"] = model_names

                blocks.append(entry)

            if blocks:
                categories.append({"name": category["name"], "blocks": blocks})
        return {"categories": categories}

    def param_defs_for_lookup(self, lookup_name: str) -> Dict[str, Any]:
        """Resolve a (possibly imprecise) block/model name to its canonical
        block and return that block's parameter defs (id + display label).
        Every model in a block shares one parameter signature, so this
        never needs the specific model pass 1 picked - just the block.

        Excludes RigBuilder's SELECTOR_FIELDS (Type/CabType/MicType/IR) even
        though the PDF documents them as regular parameters (e.g. IR's own
        selector is literally {"id": "IR", "display": "IR File"} in the raw
        data) - those are identity choices made in pass 1 via model_type/
        cab_type/ir_value, not values pass 2 should ever be offered to fill
        in. Missing this exclusion for IR specifically would silently
        reopen exactly the "invent an IR name" problem no_ir_naming (see
        OUTPUT_RULES) is telling the model not to do.
        """
        try:
            entry = self.resolve_library_entry(lookup_name)
        except RigAIAgentError:
            return {"block": lookup_name, "parameters": []}

        matches = LIBRARY.find_blocks(entry["block"])
        if not matches or not matches[0]["block"]["models"]:
            return {"block": entry["block"], "parameters": []}

        params = matches[0]["block"]["models"][0]["parameters"]
        return {
            "block": entry["block"],
            "parameters": [
                {"id": p["id"], "display": p["display"]}
                for p in params
                if p["id"] not in SELECTOR_FIELDS
            ],
        }

    def lookup_name_for_block(self, block: Dict[str, Any]) -> Optional[str]:
        """The name to resolve for PARAMETER lookup purposes - the specific
        model for amp/cab/ir kinds, since that's what selects which real
        parameter ids apply (see param_defs_for_lookup / resolve_library_entry,
        both of which handle a model name directly)."""
        kind = block.get("kind")
        if kind == "amp":
            return block.get("model_type") or block.get("display_name") or "Amp"
        if kind == "cab":
            return block.get("cab_type") or block.get("display_name") or "Cab"
        if kind == "ir":
            return block.get("ir_value") or block.get("display_name") or "IR"
        return block.get("display_name")

    def structural_block_name(self, block: Dict[str, Any]) -> Optional[str]:
        """The name to resolve for STRUCTURAL TEMPLATE purposes - always the
        generic container ("Amp"/"Cab"/"IR") for those kinds, regardless of
        which specific model was chosen, since RigBuilder.add_amp/add_cab/
        add_ir always place into that container node; the model only
        affects parameter validation, never which template gets used. Using
        lookup_name_for_block()'s model-specific result here instead would
        make e.g. every real, buildable amp model look unbuildable, since
        RigBuilder's registry has no per-model templates - only "Amp"."""
        kind = block.get("kind")
        if kind == "amp":
            return "Amp"
        if kind == "cab":
            return "Cab"
        if kind == "ir":
            return "IR"
        return block.get("display_name")

    def build_fill_reference(
        self, chain_plan: List[Dict[str, Any]], builder: Optional[RigBuilder] = None
    ) -> List[Dict[str, Any]]:
        """Per-chain-entry parameter reference for pass 2: for each block
        pass 1 chose, its real parameter ids/labels plus - when `builder` is
        given and enough real samples back it up - the empirically mined
        [min, max] from RigBuilder.get_param_range().
        """
        reference = []
        for index, block in enumerate(chain_plan):
            lookup_name = self.lookup_name_for_block(block)
            defs = (
                self.param_defs_for_lookup(lookup_name)
                if lookup_name
                else {"block": None, "parameters": []}
            )
            block_name = defs["block"] or lookup_name

            parameters = []
            for p in defs["parameters"]:
                entry = {"id": p["id"], "display": p["display"]}
                if builder is not None and block_name:
                    try:
                        stat = builder.get_param_range(block_name, p["id"])
                    except RigBuilderError:
                        stat = None
                    if stat and stat.get("count", 0) >= self.FILL_RANGE_MIN_SAMPLES:
                        entry["range"] = [stat["min"], stat["max"]]
                parameters.append(entry)

            reference.append(
                {
                    "index": index,
                    "kind": block.get("kind"),
                    "block": block_name,
                    "preset_name": block.get("preset_name"),
                    "parameters": parameters,
                }
            )
        return reference

    def merge_plan_and_fill(
        self, chain_plan: List[Dict[str, Any]], fill_result: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Combine pass 1's block identities with pass 2's param values,
        matched by the explicit "index" pass 2 echoes back rather than raw
        array position, so a dropped/reordered entry is silently left with
        empty params instead of attaching the wrong values to the wrong
        block.
        """
        params_by_index: Dict[int, Any] = {}
        for entry in fill_result.get("chain", []):
            idx = entry.get("index")
            if isinstance(idx, int):
                params_by_index[idx] = entry.get("params", [])

        merged = []
        for index, block in enumerate(chain_plan):
            block = dict(block)
            if index not in params_by_index:
                self._log(f"  warning: pass 2 returned no params for chain index {index}; leaving it empty.")
            block["params"] = params_by_index.get(index, [])
            merged.append(block)
        return merged

    # ------------------------------------------------------------------
    # Spec normalization / validation
    # ------------------------------------------------------------------

    def normalize_spec(self, spec: Dict[str, Any]) -> Dict[str, Any]:
        if "meta" not in spec or not isinstance(spec["meta"], dict):
            spec["meta"] = {}

        spec["meta"].setdefault("author", self.config.default_author)
        spec["meta"].setdefault("color", self.config.default_color)
        spec["meta"].setdefault("tempo", self.config.default_tempo)
        spec.setdefault("layout_mode", self.config.layout_mode)
        spec.setdefault("chain", [])

        return spec
        
    def _param_is_native(self, lookup_name: str, param_id: str) -> bool:
        """
        True if param_id is a real, PDF-declared parameter of the block/model
        named lookup_name. Used to stop the aliasing below from renaming a
        parameter that's already valid and semantically distinct for this
        specific block - e.g. Budda Comp has both a real "Gain" and a real
        "Level" that control different things, so "Level" must not be folded
        into "Gain" just because most other compressors only have "Gain".
        """
        if not lookup_name:
            return False
        # Model/preset names are commonly "+"-prefixed (matching the device's
        # own PresetName convention), but the library's own names never are -
        # strip it before lookup, same as resolve_amp_model_name/_normalize_text
        # elsewhere, or a prefixed name silently fails to match here and this
        # whole native-parameter check goes blind.
        if lookup_name.startswith("+"):
            lookup_name = lookup_name[1:]
        model = LIBRARY.find_model(lookup_name)
        if model:
            return param_id in {p.id for p in model.parameters}
        for match in LIBRARY.find_blocks(lookup_name):
            for candidate_model in match["block"]["models"]:
                if param_id in {p["id"] for p in candidate_model["parameters"]}:
                    return True
        return False

    def normalize_block_params(self, block: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalize common AI/user parameter names into HeadRush names.
        Assumes block["params"] is already a dict.
        """
        kind = block.get("kind")
        display_name = (block.get("display_name") or "").strip()
        lookup_name = (block.get("model_type") or "").strip() or display_name

        params = block.get("params", {}) or {}
        if not isinstance(params, dict):
            params = self._params_array_to_dict(params)

        def move(old_key: str, new_key: str):
            if old_key not in params or new_key in params:
                return
            if self._param_is_native(lookup_name, old_key):
                # old_key is already a real, distinct parameter for this
                # specific block/model - don't fold it into new_key.
                return
            params[new_key] = params.pop(old_key)

        # Generic aliases
        move("Mid", "Middle")
        move("Output", "Gain")
        move("OutputLevel", "Gain")
        move("Output Level", "Gain")

        # Compressor-specific aliases
        if kind == "comp" or display_name.lower() == "dyniii comp":
            move("Level", "Gain")
            move("Makeup", "Gain")
            move("MakeupGain", "Gain")
            move("Makeup Gain", "Gain")

        # Amp-oriented alias
        if kind == "amp":
            move("Mid", "Middle")
            # Optional: common amp alias cleanup
            move("Gain", "GainA")
            move("Depth", "TremDepth")

        block["params"] = params
        return block
        
    def normalize_block_identity(self, block: Dict[str, Any]) -> Dict[str, Any]:
        kind = block.get("kind")

        display_name = block.get("display_name")
        preset_name = block.get("preset_name")
        model_type = block.get("model_type")
        cab_type = block.get("cab_type")
        ir_value = block.get("ir_value")

        # Normalize empty-string values to None
        for key in ["display_name", "preset_name", "model_type", "cab_type", "ir_value", "section"]:
            if block.get(key) == "":
                block[key] = None

        # Common preset-ish naming mistakes
        if isinstance(display_name, str):
            cleaned = display_name.strip()

            replacements = {
                "Default Gate": "Gate",
                "Default Noise Gate": "Gate",
                "Noise Gate": "Gate",
            }

            if cleaned in replacements:
                block["display_name"] = replacements[cleaned]
                display_name = block["display_name"]

            elif cleaned.lower().startswith("default "):
                stripped = cleaned[8:].strip()
                try:
                    self.resolve_library_entry(stripped)
                    block["display_name"] = stripped
                    display_name = stripped
                except RigAIAgentError:
                    pass

        # Kind-specific field normalization
        if kind == "amp":
            # If model_type is missing, fall back to display_name - but not
            # when display_name is just the generic block label ("Amp"
            # itself), which isn't a real model name and would fail PDF
            # lookup. That's the expected shape now that IR-style blocks
            # can be planned with no specific model chosen at all.
            if not block.get("model_type") and block.get("display_name") not in (None, "", "Amp"):
                block["model_type"] = block["display_name"]
            # Amp specs usually do not need display_name
            if block.get("display_name") and block.get("model_type"):
                block["display_name"] = None

        elif kind == "cab":
            # Same guard as amp - a bare "Cab" display_name is a generic
            # label, not a real cab_type.
            if not block.get("cab_type") and block.get("display_name") not in (None, "", "Cab"):
                block["cab_type"] = block["display_name"]

        elif kind == "ir":
            # Same guard, and doubly important here: IR blocks are
            # deliberately allowed to have no specific name at all (see
            # RigBuilder.add_ir / OUTPUT_RULES["no_ir_naming"]), so a bare
            # "IR" display_name must stay a no-op, not get promoted into a
            # fake ir_value that then fails PDF lookup.
            if not block.get("ir_value") and block.get("display_name") not in (None, "", "IR"):
                block["ir_value"] = block["display_name"]

        elif kind == "block":
            # Gate is almost always pre
            if block.get("display_name") == "Gate" and not block.get("section"):
                block["section"] = "pre"

        return block

    def _params_array_to_dict(self, params):
        if isinstance(params, dict):
            # Handle accidental single {"name": "...", "value": ...} object
            if "name" in params and "value" in params and len(params) <= 2:
                return {params["name"]: params.get("value")}
            return params

        if isinstance(params, list):
            out = {}
            for item in params:
                if isinstance(item, dict) and "name" in item:
                    out[item["name"]] = item.get("value")
            return out

        return {}
        
    def validate_spec(self, spec: Dict[str, Any]) -> None:
        spec = self.normalize_spec(spec)

        if not isinstance(spec.get("chain"), list):
            raise RigAIAgentError("Spec 'chain' must be a list.")

        chain = spec["chain"]
        self._log(f"Validating {len(chain)} chain entr{'y' if len(chain) == 1 else 'ies'} ...")
        for i, block in enumerate(spec["chain"]):
            if not isinstance(block, dict):
                raise RigAIAgentError(f"Chain entry {i} must be an object.")

            self._log(
                f"  [{i + 1}/{len(chain)}] validating {block.get('kind')}: "
                f"{block.get('display_name') or block.get('model_type') or block.get('cab_type') or block.get('ir_value')}"
            )

            params = self._params_array_to_dict(block.get("params", []))
            block["params"] = params

            block = self.normalize_block_params(block)
            block = self.normalize_block_identity(block)
            spec["chain"][i] = block

            kind = block.get("kind")
            params = block.get("params", {})

            if not isinstance(params, dict):
                raise RigAIAgentError(f"Chain entry {i} params must be a dict.")

            if kind == "amp":
                model_type = block.get("model_type")
                if not model_type:
                    raise RigAIAgentError(f"Chain entry {i} amp is missing 'model_type'.")

                canonical_model = self.resolve_amp_model_name(model_type)
                block["model_type"] = canonical_model

                result = self.validate_entry_params(canonical_model, params)
                invalid = result.get("invalid_params", [])
                if invalid:
                    raise RigAIAgentError(
                        f"Amp '{canonical_model}' has invalid params: {invalid}. "
                        f"Valid params: {result.get('valid_params', [])}"
                    )

            elif kind == "cab":
                cab_type = block.get("cab_type") or block.get("display_name")
                if not cab_type:
                    raise RigAIAgentError(f"Chain entry {i} cab is missing 'cab_type' or 'display_name'.")
                # Keep cab validation permissive for now; builder resolves structure.

            elif kind == "ir":
                # No requirement here, deliberately: IR names are open-ended,
                # user-loaded files with no fixed catalog, so an ir_value is
                # optional. When omitted, compile_spec leaves the block at
                # its real captured default (no IR loaded) rather than
                # guessing a name - see RigBuilder.add_ir().
                pass

            else:
                display_name = block.get("display_name")
                if not display_name:
                    raise RigAIAgentError(f"Chain entry {i} kind '{kind}' is missing 'display_name'.")

                # Effect validation is softer because some rig-visible effect names
                # don't map 1:1 to library models. Validate if resolvable; otherwise
                # let RigBuilder v6.2 do hybrid resolution.
                try:
                    result = self.validate_entry_params(display_name, params)
                except RigAIAgentError:
                    result = None

                if result is not None:
                    invalid = result.get("invalid_params", [])
                    if invalid:
                        raise RigAIAgentError(
                            f"Effect '{display_name}' has invalid params: {invalid}. "
                            f"Valid params: {result.get('valid_params', [])}"
                        )

    # ------------------------------------------------------------------
    # Compiler
    # ------------------------------------------------------------------

    def compile_spec(
        self, spec: Dict[str, Any], out_path: str, *, builder: Optional[RigBuilder] = None
    ) -> str:
        # spec is expected to already be validated (plan_from_llm_json does
        # this). Re-running validate_spec here would just repeat the same
        # per-entry library scan a second time for no behavioral difference -
        # the per-block loop below still normalizes each entry independently,
        # and RigBuilder does its own strict validation regardless.
        spec = self.normalize_spec(spec)

        if builder is None:
            self._log("Initializing RigBuilder from donor rigs ...")
            builder = RigBuilder(
                rig_dir=self.config.rig_dir,
                layout_mode=spec.get("layout_mode", self.config.layout_mode),
                verbose=self.config.verbose,
            )
        else:
            # Reused from an earlier stage (e.g. the two-pass fill step
            # already needed one for get_param_range) - just bring its
            # layout_mode in line with what this spec ended up choosing.
            builder.set_layout_mode(spec.get("layout_mode", self.config.layout_mode))

        meta = spec["meta"]
        builder.set_meta(
            name=meta.get("name", "AI Rig"),
            author=meta.get("author", self.config.default_author),
            color=meta.get("color", self.config.default_color),
            tempo=meta.get("tempo", self.config.default_tempo),
        )

        builder.clear_chain()

        self._log(f"Compiling {len(spec['chain'])} block(s) into chain ...")
        for block in spec["chain"]:
            kind = block.get("kind")

            params = self._params_array_to_dict(block.get("params", []))
            block["params"] = params

            block = self.normalize_block_params(block)
            block = self.normalize_block_identity(block)

            params = block.get("params", {})

            if kind == "comp":
                builder.add_comp(
                    display_name=block.get("display_name", "DynIII Comp"),
                    preset_name=block.get("preset_name"),
                    params=params,
                )

            elif kind == "overdrive":
                builder.add_overdrive(
                    block.get("display_name", "White Boost"),
                    preset_name=block.get("preset_name"),
                    params=params,
                )

            elif kind == "eq":
                builder.add_eq(
                    block.get("display_name", "Graphic EQ"),
                    preset_name=block.get("preset_name"),
                    params=params,
                )

            elif kind == "wah":
                builder.add_wah(
                    block.get("display_name"),
                    preset_name=block.get("preset_name"),
                    params=params,
                )

            elif kind == "filter":
                builder.add_filter(
                    block.get("display_name"),
                    preset_name=block.get("preset_name"),
                    params=params,
                )

            elif kind == "modulation":
                builder.add_modulation(
                    block.get("display_name"),
                    preset_name=block.get("preset_name"),
                    params=params,
                )

            elif kind == "delay":
                builder.add_delay(
                    block.get("display_name", "AIR Delay"),
                    preset_name=block.get("preset_name"),
                    params=params,
                )

            elif kind == "reverb":
                builder.add_reverb(
                    block.get("display_name", "AIR Reverb"),
                    preset_name=block.get("preset_name"),
                    params=params,
                )

            elif kind == "amp":
                builder.add_amp(
                    preset_name=block.get("preset_name"),
                    model_type=block.get("model_type"),
                    params=params,
                )

            elif kind == "cab":
                builder.add_cab(
                    cab_type=block.get("cab_type") or block.get("display_name"),
                    params=params,
                )

            elif kind == "ir":
                builder.add_ir(
                    ir_value=block.get("ir_value"),
                    params=params,
                )

            elif kind == "volume":
                builder.add_volume(
                    params=params,
                )

            elif kind == "block":
                builder.add_block(
                    block.get("display_name"),
                    section=block.get("section", "pre"),
                    preset_name=block.get("preset_name"),
                    params=params,
                )

            else:
                raise RigAIAgentError(f"Unsupported block kind: {kind}")

        builder.export(out_path)
        return out_path

    # ------------------------------------------------------------------
    # LLM output parser
    # ------------------------------------------------------------------

    def plan_from_llm_json(self, llm_json_text: str) -> Dict[str, Any]:
        self._log(f"Parsing LLM response ({len(llm_json_text)} chars) ...")
        try:
            spec = json.loads(llm_json_text)
        except json.JSONDecodeError as e:
            raise RigAIAgentError(f"LLM output was not valid JSON: {e}") from e
        return self.plan_from_spec_dict(spec)

    def plan_from_spec_dict(self, spec: Dict[str, Any]) -> Dict[str, Any]:
        """Same as plan_from_llm_json, for a spec that's already a dict -
        e.g. the merged plan+fill result from the two-pass flow in
        prompt_rig.py, which never needs a JSON string round-trip."""
        spec = self.normalize_spec(spec)
        self.validate_spec(spec)
        return spec