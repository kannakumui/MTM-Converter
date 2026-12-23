"""A common evidence contract for the full and economical decoders."""

from typing import Literal
from pydantic import Field
from .models_base import Record, Completion, Relation

Effect = Literal[
    "取得控制",
    "保持控制",
    "改变位置",
    "改变姿态",
    "改变形态",
    "连接或固定",
    "操纵控制件",
    "使用工具",
    "独立视觉判断",
    "身体动作",
    "设备过程",
    "释放",
    "交接",
    "不明",
]
Control = Literal["未控制", "已控制", "已释放", "不明"]
Phase = Literal[
    "取得",
    "持有",
    "移动",
    "临时定位",
    "最终放置",
    "装入工装",
    "释放",
    "交接",
    "执行",
    "不明",
]


class Motion(Record):
    effect: Effect
    controlBefore: Control
    controlAfter: Control
    phase: Phase
    reference: str
    antecedentId: str
    linkBasis: str
    independentGoal: bool
    newTarget: bool
    interrupted: bool
    result: str
    uncertainty: str
    impact: str
    comparison: str
    # Auxiliary, evidence-dependent physical observations. Never ZEN parameter defaults.
    changes: list[Effect] = Field(default_factory=list)
    quantity: str = ""
    direction: str = ""


# The provider selects a professional operation by meaning. This one-to-one
# serialization vocabulary is independent of input words and contains no codes.
OPERATION = {
    "取得控制及移放": "A",
    "已持物移放定位": "P",
    "辅助工具取用归还": "H",
    "操纵设备控制件": "B",
    "独立执行动作": "Z",
    "身体动作": "K",
    "独立视觉判断": "VA",
    "等待或设备过程": "PROC",
    "": "",
}
Operation = Literal[*OPERATION]
LABEL = {v: k for k, v in OPERATION.items()}


class Brief(Record):
    段: str
    证据: str
    手: str
    动作: str
    对象: str
    去向: str
    工具: str
    状态: Completion
    变化: Effect
    目的: str
    指代: str
    关系: Relation
    工序: Operation | None
    备选: Operation | None
    核实: str

    def project(self):
        phase = {
            "取得控制": "取得",
            "保持控制": "持有",
            "改变位置": "移动",
            "改变姿态": "临时定位",
            "释放": "释放",
            "交接": "交接",
            "不明": "不明",
        }.get(self.变化, "执行")
        motion = Motion(
            effect=self.变化,
            controlBefore="不明",
            controlAfter="不明",
            phase=phase,
            reference=self.指代,
            antecedentId="",
            linkBasis="",
            independentGoal=self.关系 in ("独立", "拆分", "中断"),
            newTarget=False,
            interrupted=self.关系 == "中断",
            result=self.目的,
            uncertainty=self.核实,
            impact="",
            comparison="",
        )
        return dict(
            segmentId=self.段,
            quote=self.证据,
            verb=self.动作,
            object=self.对象,
            actor="",
            hand=self.手,
            origin="",
            target=self.去向,
            tool=self.工具,
            completion=self.状态,
            startState="",
            endState=self.变化,
            goal=self.目的,
            relation=self.关系,
            family=OPERATION[self.工序 or ""],
            kind="",
            standard="",
            known="",
            inferred="",
            missing="",
            rules="",
            alternative=OPERATION[self.备选 or ""],
            condition=self.核实,
            uncertainty=self.核实,
            motion=motion.model_dump(),
        )


class BriefExtraction(Record):
    actions: list[Brief]
