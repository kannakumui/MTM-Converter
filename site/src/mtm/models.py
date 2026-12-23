"""Worksheet and application inputs, including the V1.1 evidence adapter."""

from typing import Literal
from pydantic import Field, PrivateAttr, StrictInt
from .models_base import Family, Record, Evidence, Number, Protocol, Completion, Relation, InputMode
from .proposal import Proposal
from .motion import Motion


class Segment(Record):
    id: str = Field(min_length=1)
    text: str
    material: str = ""
    equipment: str = ""
    station: str = ""
    groupId: str = ""
    stepId: str = ""
    timestamp: str = ""
    hand: str = ""


class Parameters(Record):
    重量档: str | None = None
    重量kg: Number | None = None
    距离档: StrictInt | None = None
    距离cm: Number | None = None
    抓取: str | None = None
    放置: str | None = None
    类型: str | None = None
    难搬: bool | None = None


class Observation(Record):
    segmentId: str
    quote: str
    start: int
    end: int
    verb: str
    object: str
    hand: str
    actor: str
    origin: str
    target: str
    tool: str
    direction: str
    count: str
    distance: str
    completion: str
    relation: str
    rejected: list[str]


class CompactUnit(Record):
    segmentId: str
    quote: str
    verb: str
    object: str
    actor: str
    hand: str
    origin: str
    target: str
    tool: str
    completion: Completion
    startState: str
    endState: str
    goal: str
    relation: Relation
    family: Family
    kind: str
    standard: str
    known: str
    inferred: str
    missing: str
    rules: str
    alternative: Family
    condition: str
    uncertainty: str


class Unit(CompactUnit):
    motion: Motion | None = None
    modelVerb: str = ""
    revised: bool = False
    reviewFlags: list[str] = Field(default_factory=list)
    offset: int | None = None
    proposal: Proposal | None = None


class Suggestion(Record):
    reason: str = ""
    family: Family
    condition: str
    parameters: Parameters = Field(default_factory=Parameters)


class Action(Record):
    inputMode: InputMode = "工序动作描述"
    segmentIds: list[str] = Field(default_factory=list)
    station: str = ""
    groupId: str = ""
    stepId: str = ""
    timestamp: str = ""
    sourceText: str = ""
    quote: str = ""
    analysisSource: str = ""
    fragments: list[tuple[str, str]] = Field(default_factory=list)
    standardDescription: str = ""
    actionFamily: Family = ""
    actor: str = ""
    hand: str = ""
    verb: str = ""
    object: str = ""
    origin: str = ""
    target: str = ""
    tool: str = ""
    method: str = ""
    parallelGroup: str = ""
    evidence: Evidence = "explicit"
    issue: str = ""
    ruleHints: list[str] = Field(default_factory=list)
    quantity: Number | None = None
    frequency: Number | None = None
    parameters: Parameters = Field(default_factory=Parameters)
    reparse: bool = False
    observations: list[Observation] = Field(default_factory=list)
    repeatRole: Literal["", "first", "following"] = ""
    confirmation: str = ""
    manualFields: list[str] = Field(default_factory=list)
    heldConfirmed: bool = False
    contextUnits: list[Unit] = Field(default_factory=list)
    trailingUnits: list[Unit] = Field(default_factory=list)
    objectId: str = ""
    linkBasis: str = ""
    evidenceUnits: list[Unit] = Field(default_factory=list)
    aiUnits: list[Unit] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    suggestions: list[Suggestion] = Field(default_factory=list)
    choice: str = ""
    boundary: Literal["", "merge", "split"] = ""

    # Editable daily suggestions, kept distinct from formal answers and IE stamps.
    mtmCode: str = ""
    noCount: bool | None = None
    spans: list[dict] = Field(default_factory=list)
    historyFields: list[str] = Field(default_factory=list)
    linkedFields: list[str] = Field(default_factory=list)
    dailyConfirmed: bool = False
    dailySignature: str = ""
    guessed: bool = False

    def facts(self, *, daily=False):
        data = self.model_dump()
        if not daily:
            # Preserve the old field set for IE stamps and the formal bank.
            for field in ("mtmCode", "noCount", "spans", "historyFields", "linkedFields", "dailyConfirmed", "dailySignature", "guessed"):
                data.pop(field, None)
        data["parameters"] = self.parameters.model_dump(exclude_none=True)
        data["suggestions"] = [x.model_dump(exclude_none=True) for x in self.suggestions]
        return data


class ConvertRequest(Record):
    inputMode: InputMode = "工序动作描述"
    useExamples: bool = False
    text: str = Field(min_length=1, max_length=16_000_000)
    station: str = Field(default="", max_length=200)
    format: Literal["text", "json"] = "text"
    forceSemantic: bool = False
    # Offsets refer to the local source block, in Unicode code points.
    cuts: dict[str, list[StrictInt]] = Field(default_factory=dict)
    inputPath: Literal["", "text", "table", "bank", "json", "study", "scope"] = ""
    mode: Literal["local", "ai", "hybrid", "embedded"] = "local"


class Worksheet(Record):
    _source_map: dict | None = PrivateAttr(default=None)
    _unresolved_ids: tuple[str, ...] = PrivateAttr(default=())
    segments: list[Segment] = Field(default_factory=list)
    inputs: list[Action]


class ExportRequest(Worksheet):
    format: Literal["json", "csv"]


class Provider(Record):
    analysisProfile: Literal["auto", "full", "compact"] = "auto"
    protocol: Protocol = "chat"
    baseUrl: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=180)
    enabled: bool = False
