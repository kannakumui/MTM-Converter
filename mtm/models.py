"""Validation at API, provider and rule-engine boundaries."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt

Family = Literal["A", "P", "H", "B", "Z", "K", "VA", "PROC", ""]
Evidence = Literal["explicit", "uncertain", "inferred", "negated"]
Protocol = Literal["chat", "responses", "ollama", "llama"]
Number = StrictInt | StrictFloat


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_max_length=200000)


class Segment(Record):
    id: str = Field(min_length=1)
    text: str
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


class Action(Record):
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

    def facts(self):
        data = self.model_dump()
        data["parameters"] = self.parameters.model_dump(exclude_none=True)
        return data


class ConvertRequest(Record):
    text: str = Field(min_length=1)
    station: str = Field(default="", max_length=200)
    format: Literal["text", "json"] = "text"
    mode: Literal["local", "ai"] = "local"


class Worksheet(Record):
    segments: list[Segment] = Field(default_factory=list)
    inputs: list[Action]


class ExportRequest(Worksheet):
    format: Literal["json", "csv"]


class Provider(Record):
    protocol: Protocol = "chat"
    baseUrl: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=180)
    enabled: bool = False
