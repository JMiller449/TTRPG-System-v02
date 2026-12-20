from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.core.transport import RequestModel
from backend.protocol.state_schema import ActionPayload
from backend.features.sheet_admin.actions.schema import ActionDefinitionPayload


class SetSigilAuthoringAccess(RequestModel):
    type: Literal["set_sigil_authoring_access"]
    instance_id: str = Field(min_length=1)
    enabled: bool


class RimCircleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diameter: float = Field(gt=0, allow_inf_nan=False)
    angle: float = Field(allow_inf_nan=False)


class SigilNodeInput(BaseModel):
    rim: list[RimCircleInput] = Field(default_factory=list)
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    diameter: float = Field(gt=0, allow_inf_nan=False)
    x: float = Field(default=0, allow_inf_nan=False)
    y: float = Field(default=0, allow_inf_nan=False)
    parent_id: str | None = None
    action_id: str | None = None
    mana_cost_step_ids: list[str] = Field(default_factory=list)
    power_step_ids: list[str] = Field(default_factory=list)


class SaveSigil(RequestModel):
    type: Literal["save_sigil"]
    sigil_id: str = Field(min_length=1)
    owner_instance_id: str = Field(min_length=1)
    location: str = ""
    nodes: list[SigilNodeInput] = Field(min_length=1)
    access_instance_ids: list[str] = Field(default_factory=list)
    item_relationship_id: str | None = None
    expected_revision: int | None = Field(default=None, ge=0)


class DeleteSigil(RequestModel):
    type: Literal["delete_sigil"]
    sigil_id: str = Field(min_length=1)
    expected_revision: int = Field(ge=0)


class DuplicateSigil(RequestModel):
    type: Literal["duplicate_sigil"]
    item_relationship_id: str | None = None
    sigil_id: str = Field(min_length=1)


class SigilNodeRequest(RequestModel):
    sigil_id: str = Field(min_length=1)
    node_id: str = Field(min_length=1)
    instance_id: str = Field(min_length=1)


class ProposeSigilAction(SigilNodeRequest):
    type: Literal["propose_sigil_action"]
    expected_revision: int = Field(ge=0)
    action: ActionDefinitionPayload


class ReviewSigilAction(SigilNodeRequest):
    type: Literal["review_sigil_action"]
    expected_revision: int = Field(ge=0)
    decision: Literal["approve", "reject", "standard"]


class ImbueSigil(SigilNodeRequest):
    type: Literal["imbue_sigil"]
    invitation: str
    spell_id: str
    quote: str


class SigilCommand(SigilNodeRequest):
    type: Literal["sigil_command"]
    operation: Literal["invite", "decline", "cancel", "give"]
    recipient_id: str | None = None
    spell_id: str | None = None
    invitation: str | None = None
    expected_revision: int


class PreviewSigil(SigilNodeRequest):
    type: Literal["preview_sigil"]
    mode: Literal["layout", "directory", "quote", "interaction"] = "quote"
    nodes: list[SigilNodeInput] = Field(default_factory=list)
    spell_id: str | None = None
    invitation: str | None = None


class DischargeSigil(SigilNodeRequest):
    type: Literal["discharge_sigil"]


class ActivateSigil(SigilNodeRequest):
    type: Literal["activate_sigil"]
    visibility: Literal["public", "gm"] = "public"
    roll_mode: Literal["normal", "advantage", "disadvantage", "critical"] = "normal"


class CirclePreview(BaseModel):
    id: str
    group_id: str
    area: float
    multiplier: float
    parent_id: str | None


class SigilPreview(BaseModel):
    draft_action: ActionPayload | None = None
    templates: list[str] = Field(default_factory=list)
    inputs: dict[str, str] = Field(default_factory=dict)
    circles: list[CirclePreview] = Field(default_factory=list)
    recipients: dict[str, str] = Field(default_factory=dict)
    spells: dict[str, str] = Field(default_factory=dict)
    quote: str = ""
    available: float = 0
    type: Literal["sigil_preview"] = "sigil_preview"
    request_id: str | None = None
    sigil_id: str
    node_id: str
    mana_cost: int
    multiplier: float
