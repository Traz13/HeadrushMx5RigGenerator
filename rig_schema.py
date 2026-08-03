from dataclasses import dataclass, field
from typing import Dict, List, Any


@dataclass
class ParamSpec:
    name: str
    value: Any


@dataclass
class BlockSpec:
    name: str
    enabled: bool = True
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RigSpec:
    name: str
    author: str
    color: int = 0
    tempo: float = 120.0
    blocks: List[BlockSpec] = field(default_factory=list)