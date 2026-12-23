"""Validation at API, provider and rule-engine boundaries."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictFloat, StrictInt

Family = Literal["A", "P", "H", "B", "Z", "K", "VA", "PROC", ""]
Evidence = Literal["explicit", "uncertain", "inferred", "negated"]
Protocol = Literal["chat", "responses", "ollama", "llama"]
Number = StrictInt | StrictFloat


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_max_length=200000)


Completion = Literal["完成", "进行中", "计划", "否定", "条件", "不确定"]
Relation = Literal["独立", "合并前项", "拆分", "同时", "中断", "附带"]
InputMode = Literal["工序动作描述", "视频观察记录"]
