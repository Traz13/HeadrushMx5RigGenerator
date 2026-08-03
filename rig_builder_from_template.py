import json
import copy
from typing import Any, Dict, Optional


class RigBuilder:
    """
    Builds a HeadRush MX5 .rig file by starting from a known-good template rig.

    Usage:
        builder = RigBuilder("084 JUMP SWING.rig")
        builder.set_meta(name="My Rig", author="Matt", color=9, tempo=120)

        builder.set_block_enabled("Amp", True)
        builder.set_block_string("Amp", "PresetName", "+93 MS-30")
        builder.set_block_string("Amp", "Type", "93 MS30")
        builder.set_block_param("Amp", "GainA", 45)
        builder.set_block_param("Amp", "Bass", 55)
        builder.set_block_param("Amp", "Middle", 60)
        builder.set_block_param("Amp", "Treble", 70)
        builder.set_block_param("Amp", "Presence", 40)

        builder.export("MY_RIG.rig")
    """

    def __init__(self, template_path: str):
        self.template_path = template_path

        with open(template_path, "r", encoding="utf-8") as f:
            self.outer = json.load(f)

        if "content" not in self.outer:
            raise ValueError("Invalid .rig file: missing outer 'content' field.")

        self.content = json.loads(self.outer["content"])

        try:
            self.patch = self.content["data"]["Patch"]
        except KeyError as e:
            raise ValueError(f"Invalid .rig file: missing patch structure: {e}")

    # ----------------------------
    # Basic helpers
    # ----------------------------

    def _get_patch_childorder(self):
        return self.patch.get("childorder", [])

    def list_blocks(self):
        return list(self._get_patch_childorder())

    def has_block(self, block_name: str) -> bool:
        return block_name in self.patch and isinstance(self.patch[block_name], dict)

    def get_block(self, block_name: str) -> Dict[str, Any]:
        if not self.has_block(block_name):
            raise KeyError(f"Block '{block_name}' not found in patch.")
        block = self.patch[block_name]
        if block.get("type") != "Node":
            raise ValueError(f"Patch entry '{block_name}' exists but is not a Node block.")
        return block

    def get_block_children(self, block_name: str) -> Dict[str, Any]:
        block = self.get_block(block_name)
        if "children" not in block:
            block["children"] = {}
        return block["children"]

    def _ensure_child(self, block_name: str, child_name: str, type_id: int, default_key: str, default_value: Any):
        children = self.get_block_children(block_name)
        if child_name not in children:
            children[child_name] = {
                default_key: default_value,
                "type": type_id
            }
        return children[child_name]

    # ----------------------------
    # Meta
    # ----------------------------

    def set_meta(
        self,
        name: Optional[str] = None,
        author: Optional[str] = None,
        color: Optional[int] = None,
        tempo: Optional[float] = None,
    ):
        if name is not None:
            rig_children = self.get_block_children("Rig")
            if "Name" not in rig_children:
                rig_children["Name"] = {"string": name, "type": 8}
            else:
                rig_children["Name"]["string"] = name

        if author is not None:
            self.outer["author"] = author

        if color is not None:
            self.outer["color"] = color

        if tempo is not None:
            chain_children = self.get_block_children("Chain")
            if "Tempo" not in chain_children:
                chain_children["Tempo"] = {"value": tempo, "type": 0}
            else:
                chain_children["Tempo"]["value"] = tempo

        return self

    # ----------------------------
    # Block state / params
    # ----------------------------

    def set_block_enabled(self, block_name: str, enabled: bool):
        child = self._ensure_child(
            block_name=block_name,
            child_name="On",
            type_id=1,
            default_key="state",
            default_value=enabled
        )
        child["state"] = enabled
        return self

    def set_block_param(self, block_name: str, param_name: str, value: float):
        """
        Sets a numeric parameter. Creates it if missing.
        """
        child = self._ensure_child(
            block_name=block_name,
            child_name=param_name,
            type_id=0,
            default_key="value",
            default_value=value
        )
        child["value"] = value
        return self

    def set_block_string(self, block_name: str, param_name: str, value: str, type_id: int = 4):
        """
        Sets a string parameter. For model/preset-like fields you may want type_id=8.
        """
        child = self._ensure_child(
            block_name=block_name,
            child_name=param_name,
            type_id=type_id,
            default_key="string",
            default_value=value
        )
        child["string"] = value
        child["type"] = type_id
        return self

    def set_block_state(self, block_name: str, param_name: str, value: bool, type_id: int = 1):
        child = self._ensure_child(
            block_name=block_name,
            child_name=param_name,
            type_id=type_id,
            default_key="state",
            default_value=value
        )
        child["state"] = value
        child["type"] = type_id
        return self

    def get_param(self, block_name: str, param_name: str) -> Any:
        children = self.get_block_children(block_name)
        if param_name not in children:
            raise KeyError(f"Param '{param_name}' not found in block '{block_name}'.")

        child = children[param_name]
        if "value" in child:
            return child["value"]
        if "string" in child:
            return child["string"]
        if "state" in child:
            return child["state"]
        return child

    # ----------------------------
    # Convenience methods
    # ----------------------------

    def set_amp_model(
        self,
        preset_name: str,
        model_type: str,
        mirrored: bool = True
    ):
        """
        Updates the Amp block's main model fields.
        Example:
            preset_name = "+93 MS-30"
            model_type  = "93 MS30"
        """
        self.set_block_string("Amp", "PresetName", preset_name, type_id=8)
        self.set_block_string("Amp", "Type", model_type, type_id=4)

        if mirrored:
            # Some sample rigs appear to carry a second mirrored state.
            self.set_block_string("Amp", "Type2", model_type, type_id=4)

        return self

    def set_amp_params(self, mirrored: bool = True, **params: float):
        """
        Example:
            builder.set_amp_params(GainA=45, Bass=55, Middle=60, Treble=70, Presence=40)
        """
        for key, value in params.items():
            self.set_block_param("Amp", key, value)

            if mirrored and key.endswith("2") is False:
                alt_key = f"{key}2"
                amp_children = self.get_block_children("Amp")
                if alt_key in amp_children:
                    self.set_block_param("Amp", alt_key, value)

        return self

    def set_ir(
        self,
        preset_name: Optional[str] = None,
        ir_file: Optional[str] = None,
        gain: Optional[float] = None,
        hi_cut: Optional[float] = None,
        lo_cut: Optional[float] = None,
        mix: Optional[float] = None,
        block_name: str = "IR"
    ):
        if preset_name is not None:
            self.set_block_string(block_name, "PresetName", preset_name, type_id=8)
        if ir_file is not None:
            self.set_block_string(block_name, "IR", ir_file, type_id=4)
        if gain is not None:
            self.set_block_param(block_name, "Gain", gain)
        if hi_cut is not None:
            self.set_block_param(block_name, "HiCut", hi_cut)
        if lo_cut is not None:
            self.set_block_param(block_name, "LoCut", lo_cut)
        if mix is not None:
            self.set_block_param(block_name, "Mix", mix)
        return self

    def set_delay(
        self,
        delay_ms: Optional[float] = None,
        feedback: Optional[float] = None,
        mix: Optional[float] = None,
        block_name: str = "AIR Delay"
    ):
        if delay_ms is not None:
            # Different delay blocks may use different field names in some rigs.
            # In your sample, "Delay" is a likely candidate.
            self.set_block_param(block_name, "Delay", delay_ms)
        if feedback is not None:
            self.set_block_param(block_name, "Feedback", feedback)
        if mix is not None:
            self.set_block_param(block_name, "Mix", mix)
        return self

    def set_named_block_params(self, block_name: str, **params: Any):
        """
        Generic helper that figures out whether a param should be written
        as numeric, string, or boolean based on Python type.
        """
        for key, value in params.items():
            if isinstance(value, bool):
                self.set_block_state(block_name, key, value)
            elif isinstance(value, (int, float)):
                self.set_block_param(block_name, key, value)
            elif isinstance(value, str):
                type_id = 8 if key.lower() in {"presetname", "name"} else 4
                self.set_block_string(block_name, key, value, type_id=type_id)
            else:
                raise TypeError(
                    f"Unsupported param type for {block_name}.{key}: {type(value).__name__}"
                )
        return self

    # ----------------------------
    # Export / debug
    # ----------------------------

    def to_outer_dict(self) -> Dict[str, Any]:
        outer = copy.deepcopy(self.outer)
        content = copy.deepcopy(self.content)
        outer["content"] = json.dumps(content, separators=(",", ":"))
        return outer

    def export(self, out_path: str, pretty: bool = True):
        self.outer["content"] = json.dumps(
            self.content,
            indent=None if not pretty else 2
        )

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(self.outer, f, indent=2 if pretty else None)

    def debug_summary(self) -> Dict[str, Any]:
        name = None
        tempo = None

        if self.has_block("Rig"):
            rig_children = self.get_block_children("Rig")
            name = rig_children.get("Name", {}).get("string")

        if self.has_block("Chain"):
            chain_children = self.get_block_children("Chain")
            tempo = chain_children.get("Tempo", {}).get("value")

        return {
            "author": self.outer.get("author"),
            "color": self.outer.get("color"),
            "name": name,
            "tempo": tempo,
            "blocks": self.list_blocks(),
        }