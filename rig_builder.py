import copy
import glob
import json
import os
import re
import uuid
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from headrush_effects_library_embedded import LIBRARY
except ImportError as exc:  # pragma: no cover
    raise ImportError(
        "Could not import headrush_effects_library_embedded.py. Place it next to rig_builder_v6.py"
    ) from exc


class RigBuilderError(Exception):
    pass


class RigBuilder:
    """
    Hybrid HeadRush MX5 rig builder v6.2.

    Structure comes from real .rig files.
    Canonical block/model/parameter definitions come from the embedded PDF-derived library.

    Current scope:
    - single linear chain
    - donor-based outer/control structure for safety
    - exact block node templates learned from real rigs
    - PDF-backed validation and name resolution
    - template fallback within the same PDF block category when an exact donor node is unavailable
    """

    BASE_PATCH_ORDER = ["Chain", "Rig", "Input", "Output"]
    EXCLUDED_TEMPLATE_FILES: Set[str] = set()

    SLOT_FAMILIES = {
        "pre": [1, 2, 3, 4, 5],
        "amp": [6],
        "cab": [7],
        "post": [8, 9, 10],
        "volume": [11],
    }

    BLOCK_SECTION_HINTS = {
        "DynIII Comp": "pre",
        "Gray Comp": "pre",
        "White Boost": "pre",
        "White Boost 2": "pre",
        "Green JRC-OD": "pre",
        "Tri Fuzz": "pre",
        "Black Wah": "pre",
        "Shine Wah": "pre",
        "AIR Filter": "pre",
        "Graphic EQ": "pre",
        "Graphic EQ 2": "pre",
        "Para EQ": "pre",
        "Para EQ 2": "pre",
        "Harm": "pre",
        "Amp": "amp",
        "Amp 2": "amp",
        "Cab": "cab",
        "Cab 2": "cab",
        "IR": "cab",
        "AIR Delay": "post",
        "BBD Delay": "post",
        "Dyn Delay": "post",
        "Tape Echo": "post",
        "Tape Echo 2": "post",
        "AIR Reverb": "post",
        "Eleven Reverb": "post",
        "Spring Reverb": "post",
        "Chorus": "post",
        "Multi Chorus": "post",
        "Orange Phaser": "post",
        "Rotary": "post",
        "Stereo Doubler": "post",
        "Tremolo": "post",
        "Volume": "volume",
    }

    USER_PARAM_ALIASES = {
        "Middle": "Mid",
        "RigLevel": "RigVolume",
        "Level": "RigVolume",
        "gain": "GainA",
        "Gain": "GainA",
        "bass": "Bass",
        "treble": "Treble",
        "mid": "Mid",
        "master": "Master",
        "mix": "Mix",
        "volume": "Volume",
        "feedback": "Feedback",
        "Feedback": "Feedback",
    }

    NON_TWEAKABLE_CHILDREN = {
        "On",
        "Colour",
        "PresetName",
        "PresetName2",
        "DoubleStates",
        "Doubling",
        "Type",
        "Type2",
        "CabType",
        "CabType2",
        "IR",
        "IR2",
    }

    # Wrapper fields every chain-slot block carries in a .rig file, but which
    # a raw device ".block" dump (a bare param snapshot) does not include.
    BLOCK_ENVELOPE_DEFAULTS = {
        "PresetName": {"string": "+DEFAULT", "type": 8},
        "On": {"state": True, "type": 1},
        "Colour": {"string": "Blue", "type": 4},
    }

    def __init__(
        self,
        donor_rig_path: Optional[str] = None,
        rig_dir: str = "./Rigs",
        blocks_dir: str = "./Blocks",
        layout_mode: str = "compact",
        verbose: bool = False,
    ):
        self.verbose = verbose
        self.rig_dir = rig_dir
        if not os.path.exists(self.rig_dir):
            repo_rigs = os.path.join(os.path.dirname(__file__), "Rigs")
            if os.path.exists(repo_rigs):
                self.rig_dir = repo_rigs
        self.blocks_dir = blocks_dir
        if not os.path.isdir(self.blocks_dir):
            repo_blocks = os.path.join(os.path.dirname(__file__), "Blocks")
            if os.path.isdir(repo_blocks):
                self.blocks_dir = repo_blocks
        if layout_mode not in {"compact", "canonical"}:
            raise RigBuilderError("layout_mode must be 'compact' or 'canonical'")
        self.layout_mode = layout_mode
        self.donor_rig_path = donor_rig_path or self._find_default_donor(self.rig_dir)
        if not self.donor_rig_path or not os.path.exists(self.donor_rig_path):
            raise RigBuilderError("No valid donor rig found.")
        self._log(f"Donor rig: {self.donor_rig_path}")

        with open(self.donor_rig_path, "r", encoding="utf-8") as f:
            self.donor_outer = json.load(f)
        self.donor_content = json.loads(self.donor_outer["content"])
        donor_patch = self.donor_content.get("data", {}).get("Patch", {})
        donor_children = donor_patch.get("children", {})
        if not donor_children:
            raise RigBuilderError("Donor rig is missing Patch.children")

        self.registry = self._scan_registry(self.rig_dir)
        self.base_templates = self._build_base_templates(donor_children)
        self._normalized_pdf_model_index = self._build_pdf_model_index()
        self._normalized_pdf_block_index = self._build_pdf_block_index()

        donor_rig = donor_children.get("Rig", {}).get("children", {})
        donor_output = donor_children.get("Output", {}).get("children", {})

        self.name = donor_rig.get("PresetName", {}).get("string", "New Rig")
        self.author = self.donor_outer.get("author", "")
        self.color = self.donor_outer.get("color", 0)
        self.tempo = donor_rig.get("Tempo", {}).get("value", 120)
        self.output_volume = donor_output.get("RigVolume", {}).get("value", 5.5)

        self._slots: Dict[int, Tuple[str, Dict[str, Any]]] = {}
        self._log("RigBuilder ready.")

    def _log(self, message: str):
        if self.verbose:
            print(message, flush=True)

    # ---------- discovery ----------

    def _find_default_donor(self, rig_dir: str) -> Optional[str]:
        preferred = [
            "084 JUMP SWING.rig",
            "259 FUNKY BASS.rig",
        ]
        for name in preferred:
            path = os.path.join(rig_dir, name)
            if os.path.exists(path):
                return path
        for path in sorted(glob.glob(os.path.join(rig_dir, "*.rig"))):
            if os.path.basename(path) not in self.EXCLUDED_TEMPLATE_FILES:
                return path
        return None

    def _scan_registry(self, rig_dir: str) -> Dict[str, Any]:
        templates: Dict[str, Dict[str, Any]] = {}
        slot_counts: Dict[str, Counter] = defaultdict(Counter)

        rig_paths = sorted(glob.glob(os.path.join(rig_dir, "*.rig")))
        self._log(f"Scanning {len(rig_paths)} donor rig files in {rig_dir} ...")
        for i, path in enumerate(rig_paths, 1):
            basename = os.path.basename(path)
            if self.verbose and (i % 50 == 0 or i == len(rig_paths)):
                self._log(f"  ...{i}/{len(rig_paths)} rig files scanned")
            if basename in self.EXCLUDED_TEMPLATE_FILES:
                continue
            try:
                with open(path, "r", encoding="utf-8") as f:
                    outer = json.load(f)
                content = json.loads(outer["content"])
                patch = content["data"]["Patch"]
                children = patch.get("children", {})
                chain_children = children.get("Chain", {}).get("children", {})
            except Exception:
                continue

            for name, node in children.items():
                if name not in templates:
                    templates[name] = copy.deepcopy(node)

            for slot in range(1, 12):
                key = f"ModuleType{slot}"
                module_name = chain_children.get(key, {}).get("string")
                if module_name and module_name != "Empty Slot":
                    slot_counts[module_name][slot] += 1

        if not templates:
            raise RigBuilderError("No usable rig templates found in rig directory.")

        self._log(f"Found {len(templates)} block templates across donor rigs.")

        # The 270 factory rigs only exercise ~50 of the device's block types, so
        # blocks that never happen to appear in a saved patch (Gate, IR, AIR
        # Delay, ...) have no structural donor above. Fill those gaps with the
        # real per-block dumps captured from the device in Blocks/.
        block_library = self._scan_block_library(self.blocks_dir)
        filled = 0
        for name, node in block_library.items():
            if name not in templates:
                templates[name] = self._apply_block_envelope(node)
                filled += 1
        if filled:
            self._log(f"Filled {filled} block type(s) missing from donor rigs using Blocks/ dumps.")

        return {
            "templates": templates,
            "slot_counts": {k: dict(v) for k, v in slot_counts.items()},
        }

    def _scan_block_library(self, blocks_dir: str) -> Dict[str, Dict[str, Any]]:
        """
        Loads raw per-block dumps captured from the device (Blocks/<TYPE>/*.block).
        Each file is keyed by the block's canonical display name in content.data;
        only one file per block type is needed since we just need the parameter
        structure (child names/types) - actual values get overwritten by callers.
        """
        library: Dict[str, Dict[str, Any]] = {}
        if not os.path.isdir(blocks_dir):
            return library

        self._log(f"Scanning block dumps in {blocks_dir} ...")
        for entry in sorted(os.listdir(blocks_dir)):
            block_dir = os.path.join(blocks_dir, entry)
            if not os.path.isdir(block_dir):
                continue
            files = sorted(glob.glob(os.path.join(block_dir, "*.block")))
            if not files:
                continue
            try:
                with open(files[0], "r", encoding="utf-8") as f:
                    outer = json.load(f)
                content = json.loads(outer["content"])
                data = content.get("data", {})
            except Exception:
                continue
            for display_name, node in data.items():
                if display_name not in library and isinstance(node, dict):
                    library[display_name] = copy.deepcopy(node)

        return library

    def _apply_block_envelope(self, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        A raw .block dump only has tweakable params, but a .rig chain slot also
        carries PresetName/On/Colour wrapper fields. Add whichever are missing.
        """
        node = copy.deepcopy(node)
        children = node.setdefault("children", {})
        childorder = node.setdefault("childorder", [])
        for field, default in self.BLOCK_ENVELOPE_DEFAULTS.items():
            if field not in children:
                children[field] = copy.deepcopy(default)
            if field not in childorder:
                childorder.append(field)
        return node

    def _build_base_templates(self, donor_children: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        base = {}
        for key in self.BASE_PATCH_ORDER:
            if key in donor_children:
                base[key] = copy.deepcopy(donor_children[key])
            elif key in self.registry["templates"]:
                base[key] = copy.deepcopy(self.registry["templates"][key])
            else:
                raise RigBuilderError(f"Missing required base template: {key}")
        return base

    # ---------- pdf library helpers ----------

    @staticmethod
    def _normalize_text(value: str) -> str:
        value = value or ""
        value = value.strip()
        if value.startswith("+"):
            value = value[1:]
        return re.sub(r"[^a-z0-9]+", "", value.lower())

    def _build_pdf_model_index(self) -> Dict[str, str]:
        index: Dict[str, str] = {}
        for category in LIBRARY.categories:
            for block in category["blocks"]:
                for model in block["models"]:
                    index[self._normalize_text(model["name"])] = model["name"]
        return index

    def _build_pdf_block_index(self) -> Dict[str, str]:
        index: Dict[str, str] = {}
        for category in LIBRARY.categories:
            for block in category["blocks"]:
                index[self._normalize_text(block["name"])] = block["name"]
        return index

    def _canonical_pdf_block_name(self, name: Optional[str]) -> Optional[str]:
        if not name:
            return None
        matches = LIBRARY.find_blocks(name)
        if matches:
            return matches[0]["block"]["name"]
        return self._normalized_pdf_block_index.get(self._normalize_text(name))

    def _canonical_library_name(self, name: Optional[str]) -> Optional[str]:
        return self._canonical_pdf_model_name(name) or self._canonical_pdf_block_name(name)

    def _pdf_category_for_block(self, block_name: str) -> Optional[str]:
        matches = LIBRARY.find_blocks(block_name)
        if not matches:
            return None
        return matches[0]["category"]

    def _registry_template_candidates(self, requested_name: str) -> List[str]:
        requested_norm = self._normalize_text(requested_name)
        exact = []
        fuzzy = []
        for template_name in self.registry["templates"].keys():
            if template_name in self.BASE_PATCH_ORDER:
                continue
            template_norm = self._normalize_text(template_name)
            if template_norm == requested_norm:
                exact.append(template_name)
            elif requested_norm and (requested_norm in template_norm or template_norm in requested_norm):
                fuzzy.append(template_name)
        return exact + fuzzy

    def _resolve_template_name(self, requested_name: str) -> str:
        if requested_name in self.registry["templates"]:
            return requested_name

        canonical = self._canonical_library_name(requested_name) or requested_name
        if canonical in self.registry["templates"]:
            return canonical

        candidates = self._registry_template_candidates(canonical)
        if candidates:
            return candidates[0]

        pdf_category = self._pdf_category_for_block(canonical)
        if pdf_category:
            category_candidates = []
            for template_name in self.registry["templates"].keys():
                if template_name in self.BASE_PATCH_ORDER:
                    continue
                category = self._pdf_category_for_block(template_name)
                if category and category.lower() == pdf_category.lower():
                    category_candidates.append(template_name)
            if category_candidates:
                slot_counts = self.registry.get("slot_counts", {})
                category_candidates.sort(key=lambda n: sum(slot_counts.get(n, {}).values()), reverse=True)
                return category_candidates[0]

        raise RigBuilderError(
            f"No structural donor template found for '{requested_name}' (canonical: '{canonical}')"
        )

    def _canonical_pdf_model_name(self, name: Optional[str]) -> Optional[str]:
        if not name:
            return None
        model = LIBRARY.find_model(name)
        if model:
            return model.name
        return self._normalized_pdf_model_index.get(self._normalize_text(name))

    def _preferred_block_entry(self, block_name: str) -> Optional[Dict[str, Any]]:
        matches = LIBRARY.find_blocks(block_name)
        if not matches:
            return None
        non_vocal = [m for m in matches if m["category"].lower() != "vocal"]
        return (non_vocal or matches)[0]

    def _block_presets(self, block_name: str) -> List[str]:
        entry = self._preferred_block_entry(block_name)
        if not entry:
            return []
        return [m["name"] for m in entry["block"]["models"]]

    def _block_param_ids_from_pdf(self, block_name: str) -> Set[str]:
        entry = self._preferred_block_entry(block_name)
        if not entry:
            return set()
        param_ids: Set[str] = set()
        for model in entry["block"]["models"]:
            for p in model["parameters"]:
                param_ids.add(p["id"])
        return param_ids

    def _expand_param_ids(self, ids: Set[str], node: Optional[Dict[str, Any]] = None) -> Set[str]:
        expanded = set(ids)
        for pid in list(ids):
            if pid.endswith("2"):
                expanded.add(pid[:-1])
            else:
                expanded.add(f"{pid}2")
        if "Mid" in expanded:
            expanded.add("Middle")
            expanded.add("Middle2")
        if "Middle" in expanded:
            expanded.add("Mid")
            expanded.add("Mid2")
        if node:
            expanded.update(node.get("children", {}).keys())
        return expanded

    def _validate_preset_name(self, block_name: str, preset_name: str):
        presets = self._block_presets(block_name)
        if not presets:
            return
        norm = self._normalize_text(preset_name)
        preset_index = {self._normalize_text(p): p for p in presets}
        if norm not in preset_index:
            preview = ", ".join(presets[:10])
            raise RigBuilderError(
                f"Invalid preset '{preset_name}' for block '{block_name}'. Known PDF presets include: {preview}"
            )

    # ---------- node/template helpers ----------

    @staticmethod
    def _deepcopy(data: Any) -> Any:
        return copy.deepcopy(data)

    def list_block_templates(self) -> List[str]:
        return sorted(k for k in self.registry["templates"].keys() if k not in self.BASE_PATCH_ORDER)

    def list_block_params(self, display_name: str, *, model_name: Optional[str] = None) -> List[str]:
        template_name = self._resolve_template_name(display_name)
        node = self.registry["templates"].get(template_name)
        if node is None:
            raise RigBuilderError(f"Unknown block template: {display_name}")

        allowed: Set[str] = set()
        if template_name in {"Amp", "Amp 2"} and model_name:
            canonical = self._canonical_pdf_model_name(model_name)
            if canonical:
                allowed.update(LIBRARY.model_params(canonical))
        elif template_name in {"Cab", "Cab 2"} and model_name:
            canonical = self._canonical_pdf_model_name(model_name)
            if canonical:
                allowed.update(LIBRARY.model_params(canonical))
        elif template_name == "IR" and model_name:
            canonical = self._canonical_pdf_model_name(model_name)
            if canonical:
                allowed.update(LIBRARY.model_params(canonical))
        else:
            canonical_block = self._canonical_pdf_block_name(display_name) or template_name
            allowed.update(self._block_param_ids_from_pdf(canonical_block))

        allowed = self._expand_param_ids(allowed, node)
        allowed -= self.NON_TWEAKABLE_CHILDREN
        return sorted(allowed)

    def list_block_presets(self, display_name: str) -> List[str]:
        return self._block_presets(display_name)

    def clear_chain(self):
        self._slots = {}
        return self

    def set_meta(
        self,
        *,
        name: Optional[str] = None,
        author: Optional[str] = None,
        color: Optional[int] = None,
        tempo: Optional[float] = None,
        output_volume: Optional[float] = None,
    ):
        if name is not None:
            self.name = name
        if author is not None:
            self.author = author
        if color is not None:
            self.color = color
        if tempo is not None:
            self.tempo = tempo
        if output_volume is not None:
            self.output_volume = output_volume
        return self

    def _instantiate_template(self, display_name: str) -> Dict[str, Any]:
        template_name = self._resolve_template_name(display_name)
        template = self.registry["templates"].get(template_name)
        if template is None:
            raise RigBuilderError(f"Unknown block template: {display_name}")
        return self._deepcopy(template)

    def _canonical_param_name(
        self,
        requested_name: str,
        node: Optional[Dict[str, Any]] = None,
        allowed: Optional[Set[str]] = None,
    ) -> str:
        # A name that's already a real, PDF-declared parameter for this block
        # must never be rewritten - the structural template a block borrows
        # (see _resolve_template_name) may not literally have that field even
        # though it's a legitimate parameter for the block being built.
        if allowed is not None and requested_name in allowed:
            return requested_name
        if node is not None and requested_name in node.get("children", {}):
            return requested_name
        mapped = self.USER_PARAM_ALIASES.get(requested_name)
        if mapped:
            return mapped
        lower = requested_name.lower()
        for alias, canonical in self.USER_PARAM_ALIASES.items():
            if alias.lower() == lower:
                return canonical
        return requested_name

    def _resolve_child_name(
        self, node: Dict[str, Any], requested_name: str, allowed: Optional[Set[str]] = None
    ) -> Optional[str]:
        children = node.setdefault("children", {})
        requested_name = self._canonical_param_name(requested_name, node, allowed)
        if requested_name in children:
            return requested_name

        mapped = self.USER_PARAM_ALIASES.get(requested_name)
        if mapped and mapped in children:
            return mapped

        # Mid <-> Middle
        if requested_name == "Middle" and "Mid" in children:
            return "Mid"
        if requested_name == "Middle2" and "Mid2" in children:
            return "Mid2"
        if requested_name == "Mid" and "Middle" in children:
            return "Middle"
        if requested_name == "Mid2" and "Middle2" in children:
            return "Middle2"

        # Common primary/secondary fallbacks.
        alt_names = []
        if requested_name.endswith("2"):
            alt_names.append(requested_name[:-1])
        else:
            alt_names.append(f"{requested_name}2")
        for alt in alt_names:
            if alt in children:
                return alt

        norm = self._normalize_text(requested_name)
        for child_name in children.keys():
            if self._normalize_text(child_name) == norm:
                return child_name
        return None

    def _set_child_value(self, node: Dict[str, Any], child_name: str, value: Any):
        children = node.setdefault("children", {})
        childorder = node.setdefault("childorder", [])
        resolved_name = self._resolve_child_name(node, child_name)

        if resolved_name is None:
            resolved_name = child_name
            if isinstance(value, bool):
                child = {"state": value, "type": 1}
            elif isinstance(value, (int, float)):
                child = {"value": value, "type": 0}
            else:
                string_type = 8 if resolved_name in {"PresetName", "PresetName2"} else 4
                child = {"string": value, "type": string_type}
            children[resolved_name] = child
            if resolved_name not in childorder:
                childorder.append(resolved_name)
            return

        child = children[resolved_name]
        child_type = child.get("type")

        if child_type == 0:
            child["value"] = value
        elif child_type in (1, 3):
            child["state"] = value
        elif child_type in (4, 8):
            child["string"] = value
        elif "value" in child:
            child["value"] = value
        elif "state" in child:
            child["state"] = value
        elif "string" in child:
            child["string"] = value
        else:
            if isinstance(value, bool):
                child["state"] = value
                child["type"] = 1
            elif isinstance(value, (int, float)):
                child["value"] = value
                child["type"] = 0
            else:
                child["string"] = value
                child["type"] = 4

        if resolved_name not in childorder:
            childorder.append(resolved_name)

    def _validate_effect_params(
        self, display_name: str, node: Dict[str, Any], params: Dict[str, Any]
    ) -> Set[str]:
        canonical_block = self._canonical_pdf_block_name(display_name) or display_name
        allowed_pdf = self._block_param_ids_from_pdf(canonical_block)
        allowed = self._expand_param_ids(allowed_pdf, node) - self.NON_TWEAKABLE_CHILDREN
        if not allowed_pdf:
            allowed = set(node.get("children", {}).keys()) - self.NON_TWEAKABLE_CHILDREN

        if not params:
            return allowed

        normalized_params = {self._canonical_param_name(k, node, allowed): v for k, v in params.items()}
        check_keys = [k for k in normalized_params.keys() if k not in self.NON_TWEAKABLE_CHILDREN]
        invalid = [
            k for k in check_keys
            if k not in allowed and self._resolve_child_name(node, k, allowed) not in allowed
        ]
        if invalid:
            raise RigBuilderError(
                f"Invalid parameter(s) for block '{canonical_block}': {invalid}. "
                f"Allowed params: {sorted(allowed)}"
            )
        return allowed

    def _validate_model_params(
        self, model_name: str, node: Dict[str, Any], params: Dict[str, Any], kind: str
    ) -> Set[str]:
        canonical = self._canonical_pdf_model_name(model_name)
        if canonical is None:
            raise RigBuilderError(f"Unknown {kind} model in PDF library: {model_name}")
        allowed_pdf = set(LIBRARY.model_params(canonical))
        allowed = self._expand_param_ids(allowed_pdf, node) - self.NON_TWEAKABLE_CHILDREN
        normalized_params = {self._canonical_param_name(k, node, allowed): v for k, v in params.items()}
        check_keys = [k for k in normalized_params.keys() if k not in self.NON_TWEAKABLE_CHILDREN]
        invalid = [
            k for k in check_keys
            if k not in allowed and self._resolve_child_name(node, k, allowed) not in allowed
        ]
        if invalid:
            raise RigBuilderError(
                f"Invalid parameter(s) for {kind} model '{canonical}': {invalid}. "
                f"Allowed params: {sorted(allowed)}"
            )
        return allowed

    def _apply_params(self, node: Dict[str, Any], params: Dict[str, Any], allowed: Optional[Set[str]] = None):
        for raw_key, value in params.items():
            self._set_child_value(node, self._canonical_param_name(raw_key, node, allowed), value)

    def _section_for_block(self, display_name: str) -> str:
        if display_name in self.BLOCK_SECTION_HINTS:
            return self.BLOCK_SECTION_HINTS[display_name]

        counts = self.registry["slot_counts"].get(display_name, {})
        if counts:
            ranked = sorted(counts.items(), key=lambda x: (-x[1], x[0]))
            best_slot = ranked[0][0]
            if best_slot == 6:
                return "amp"
            if best_slot == 7:
                return "cab"
            if best_slot == 11:
                return "volume"
            if best_slot in (8, 9, 10):
                return "post"
            return "pre"

        raise RigBuilderError(f"No slot section rule for block: {display_name}")

    def set_layout_mode(self, layout_mode: str):
        if layout_mode not in {"compact", "canonical"}:
            raise RigBuilderError("layout_mode must be 'compact' or 'canonical'")
        self.layout_mode = layout_mode
        return self

    def _find_open_slot(self, section: str) -> int:
        if self.layout_mode == "compact":
            for slot in range(1, 12):
                if slot not in self._slots:
                    return slot
            raise RigBuilderError("No free slots left in chain")

        for slot in self.SLOT_FAMILIES[section]:
            if slot not in self._slots:
                return slot
        raise RigBuilderError(f"No free slots left in section '{section}'")

    def _put_block(
        self,
        slot: int,
        display_name: str,
        *,
        enabled: bool = True,
        params: Optional[Dict[str, Any]] = None,
        preset_name: Optional[str] = None,
        validate_kind: str = "effect",
        model_name: Optional[str] = None,
    ):
        if slot < 1 or slot > 11:
            raise RigBuilderError("Slot must be between 1 and 11")

        self._log(f"  Slot {slot}: {display_name}" + (f" ({preset_name})" if preset_name else ""))
        node = self._instantiate_template(display_name)
        if "On" in node.get("children", {}):
            node["children"]["On"]["state"] = enabled

        if preset_name is not None:
            if display_name not in {"Amp", "Amp 2", "Cab", "Cab 2", "IR"}:
                self._validate_preset_name(display_name, preset_name)
            self._set_child_value(node, "PresetName", preset_name)
            if self._resolve_child_name(node, "PresetName2"):
                try:
                    self._set_child_value(node, "PresetName2", preset_name)
                except RigBuilderError:
                    pass

        params = params or {}
        allowed: Optional[Set[str]] = None
        if validate_kind == "effect":
            allowed = self._validate_effect_params(display_name, node, params)
        elif validate_kind in {"amp", "cab", "ir"}:
            if not model_name:
                raise RigBuilderError(f"model_name is required for validate_kind='{validate_kind}'")
            allowed = self._validate_model_params(model_name, node, params, validate_kind)

        if params:
            self._apply_params(node, params, allowed)
        self._slots[slot] = (display_name, node)
        return self

    # ---------- public block API ----------

    def add_block(
        self,
        display_name: str,
        *,
        enabled: bool = True,
        params: Optional[Dict[str, Any]] = None,
        preset_name: Optional[str] = None,
        section: Optional[str] = None,
        slot: Optional[int] = None,
        **kwargs: Any,
    ):
        canonical_block = self._canonical_pdf_block_name(display_name) or display_name
        if slot is not None:
            chosen_slot = slot
        elif self.layout_mode == "compact":
            # compact mode's _find_open_slot ignores section entirely, so skip
            # resolving one and avoid failing on blocks with no known section
            # (e.g. gap-filled block types that never appear in a donor rig).
            chosen_slot = self._find_open_slot("pre")
        else:
            chosen_section = section or self._section_for_block(canonical_block)
            chosen_slot = self._find_open_slot(chosen_section)

        combined_params = dict(kwargs)
        if params:
            combined_params.update(params)

        return self._put_block(
            chosen_slot,
            canonical_block,
            enabled=enabled,
            params=combined_params or None,
            preset_name=preset_name,
            validate_kind="effect",
        )

    def add_comp(self, display_name: str = "DynIII Comp", **kwargs):
        return self.add_block(display_name, section="pre", **kwargs)

    def add_overdrive(self, display_name: str = "White Boost", **kwargs):
        return self.add_block(display_name, section="pre", **kwargs)

    def add_eq(self, display_name: str = "Graphic EQ", **kwargs):
        return self.add_block(display_name, section="pre", **kwargs)

    def add_wah(self, display_name: str = "Black Wah", **kwargs):
        return self.add_block(display_name, section="pre", **kwargs)

    def add_filter(self, display_name: str = "AIR Filter", **kwargs):
        return self.add_block(display_name, section="pre", **kwargs)

    def add_modulation(self, display_name: str = "Multi Chorus", **kwargs):
        return self.add_block(display_name, section="post", **kwargs)

    def add_delay(self, display_name: str = "AIR Delay", **kwargs):
        params = kwargs.pop("params", None) or {}
        delay_time = kwargs.pop("time", None)
        if delay_time is not None:
            params["Delay"] = delay_time
        if params:
            kwargs["params"] = params
        return self.add_block(display_name, section="post", **kwargs)

    def add_reverb(self, display_name: str = "AIR Reverb", **kwargs):
        return self.add_block(display_name, section="post", **kwargs)

    def add_volume(self, display_name: str = "Volume", **kwargs):
        return self.add_block(display_name, section="volume", **kwargs)

    def add_amp(
        self,
        *,
        display_name: str = "Amp",
        preset_name: Optional[str] = None,
        model_type: Optional[str] = None,
        model: Optional[str] = None,
        enabled: bool = True,
        params: Optional[Dict[str, Any]] = None,
        slot: Optional[int] = None,
        mirror_preset_to_secondary: bool = True,
        mirror_type_to_secondary: bool = True,
        **kwargs: Any,
    ):
        model_type = model_type or model
        combined_params = dict(kwargs)
        if params:
            combined_params.update(params)
        if not model_type and not preset_name:
            raise RigBuilderError("add_amp requires model_type or preset_name")

        canonical = self._canonical_pdf_model_name(model_type or preset_name)
        if canonical is None:
            raise RigBuilderError(f"Unknown amp model in PDF library: {model_type or preset_name}")

        node = self._instantiate_template(display_name)
        node_params: Dict[str, Any] = {}

        final_preset = preset_name or f"+{canonical.upper()}"
        final_type = model_type or canonical
        node_params["PresetName"] = final_preset
        node_params["Type"] = final_type
        if mirror_preset_to_secondary and self._resolve_child_name(node, "PresetName2"):
            node_params["PresetName2"] = final_preset
        if mirror_type_to_secondary and self._resolve_child_name(node, "Type2"):
            node_params["Type2"] = final_type
        if combined_params:
            node_params.update(combined_params)

        chosen_slot = slot if slot is not None else self._find_open_slot("amp")
        return self._put_block(
            chosen_slot,
            display_name,
            enabled=enabled,
            params=node_params,
            validate_kind="amp",
            model_name=canonical,
        )

    def add_cab(
        self,
        *,
        display_name: str = "Cab",
        preset_name: Optional[str] = None,
        cab_type: Optional[str] = None,
        enabled: bool = True,
        params: Optional[Dict[str, Any]] = None,
        slot: Optional[int] = None,
        mirror_to_secondary: bool = True,
    ):
        if not cab_type and not preset_name:
            raise RigBuilderError("add_cab requires cab_type or preset_name")

        canonical = self._canonical_pdf_model_name(cab_type or preset_name)
        if canonical is None:
            raise RigBuilderError(f"Unknown cab model in PDF library: {cab_type or preset_name}")

        node = self._instantiate_template(display_name)
        node_params: Dict[str, Any] = {}
        final_preset = preset_name or f"+{canonical.upper()}"
        final_type = cab_type or canonical
        node_params["PresetName"] = final_preset
        node_params["CabType"] = final_type
        if mirror_to_secondary and self._resolve_child_name(node, "PresetName2"):
            node_params["PresetName2"] = final_preset
        if mirror_to_secondary and self._resolve_child_name(node, "CabType2"):
            node_params["CabType2"] = final_type
        if params:
            node_params.update(params)

        chosen_slot = slot if slot is not None else self._find_open_slot("cab")
        return self._put_block(
            chosen_slot,
            display_name,
            enabled=enabled,
            params=node_params,
            validate_kind="cab",
            model_name=canonical,
        )

    def add_ir(
        self,
        *,
        display_name: str = "IR",
        preset_name: Optional[str] = None,
        ir_value: Optional[str] = None,
        enabled: bool = True,
        params: Optional[Dict[str, Any]] = None,
        slot: Optional[int] = None,
        mirror_to_secondary: bool = True,
    ):
        if not ir_value and not preset_name:
            raise RigBuilderError("add_ir requires ir_value or preset_name")

        canonical = self._canonical_pdf_model_name(ir_value or preset_name)
        if canonical is None:
            raise RigBuilderError(f"Unknown IR model in PDF library: {ir_value or preset_name}")

        node = self._instantiate_template(display_name)
        node_params: Dict[str, Any] = {}
        final_preset = preset_name or f"+{canonical.upper()}"
        final_ir = ir_value or canonical
        node_params["PresetName"] = final_preset
        node_params["IR"] = final_ir
        if mirror_to_secondary and self._resolve_child_name(node, "PresetName2"):
            node_params["PresetName2"] = final_preset
        if mirror_to_secondary and self._resolve_child_name(node, "IR2"):
            node_params["IR2"] = final_ir
        if params:
            node_params.update(params)

        chosen_slot = slot if slot is not None else self._find_open_slot("cab")
        return self._put_block(
            chosen_slot,
            display_name,
            enabled=enabled,
            params=node_params,
            validate_kind="ir",
            model_name=canonical,
        )

    def remove_slot(self, slot: int):
        self._slots.pop(slot, None)
        return self

    # ---------- build/export ----------

    def _build_patch(self) -> Dict[str, Any]:
        children: Dict[str, Any] = {key: self._deepcopy(node) for key, node in self.base_templates.items()}

        rig_node = children["Rig"]
        self._set_child_value(rig_node, "PresetName", self.name)
        if "Tempo" in rig_node.get("children", {}):
            self._set_child_value(rig_node, "Tempo", self.tempo)
        if "TempoFromMaster" in rig_node.get("children", {}):
            self._set_child_value(rig_node, "TempoFromMaster", False)

        output_node = children["Output"]
        if "RigVolume" in output_node.get("children", {}):
            self._set_child_value(output_node, "RigVolume", self.output_volume)

        chain_node = children["Chain"]
        for slot in range(1, 12):
            key = f"ModuleType{slot}"
            value = self._slots[slot][0] if slot in self._slots else "Empty Slot"
            if key in chain_node.get("children", {}):
                self._set_child_value(chain_node, key, value)

        childorder: List[str] = list(self.BASE_PATCH_ORDER)
        for slot in range(1, 12):
            if slot in self._slots:
                display_name, node = self._slots[slot]
                children[display_name] = self._deepcopy(node)
                childorder.append(display_name)

        return {
            "childorder": childorder,
            "children": children,
        }

    def export(self, out_path: str):
        self._log(f"Building patch ({len(self._slots)} block(s) in chain) ...")
        outer = self._deepcopy(self.donor_outer)
        content = self._deepcopy(self.donor_content)

        content.setdefault("data", {})["Patch"] = self._build_patch()
        outer["author"] = self.author
        outer["color"] = self.color
        outer["id"] = str(uuid.uuid4())
        outer["prog_num"] = -1
        outer["readonly"] = False
        outer["content"] = json.dumps(content, separators=(",", ":"))

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(outer, f, indent=2)
        self._log(f"Exported rig -> {out_path}")

    def debug_summary(self) -> Dict[str, Any]:
        return {
            "donor_rig_path": self.donor_rig_path,
            "name": self.name,
            "author": self.author,
            "color": self.color,
            "tempo": self.tempo,
            "output_volume": self.output_volume,
            "layout_mode": self.layout_mode,
            "slots": {str(slot): {"display_name": display_name} for slot, (display_name, _) in sorted(self._slots.items())},
        }


if __name__ == "__main__":
    builder = RigBuilder(rig_dir="/mnt/data", layout_mode="compact")
    builder.set_meta(name="V6 TEST", author="Matt", color=0, tempo=120)
    builder.clear_chain()
    builder.add_comp(params={"Threshold": -30, "Attack": 3, "Release": 25, "Ratio": 4})
    builder.add_overdrive("White Boost", params={"Gain": 25, "Treble": 55, "Bass": 50, "Volume": 60})
    builder.add_amp(
        preset_name="+93 MS-30",
        model_type="93 MS30",
        params={"GainA": 45, "Bass": 55, "Mid": 60, "Treble": 70, "Master": 65},
    )
    builder.add_ir(ir_value="HR 4x12 Tangerine", params={"Mix": 100})
    builder.add_delay("AIR Delay", preset_name="+DEFAULT MONO", params={"Mix": 22})
    builder.add_reverb("AIR Reverb", preset_name="+HALL", params={"Mix": 18})
    out = "/mnt/data/v6_test.rig"
    builder.export(out)
    print(json.dumps(builder.debug_summary(), indent=2))
    print("White Boost params:", builder.list_block_params("White Boost"))
    print(f"Exported {out}")
