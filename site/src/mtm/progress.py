"""Single serial worker. Progress is emitted only at actual stage boundaries."""

from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter
import json

_active = ContextVar("conversion", default=None)


class Run:
    def __init__(self):
        self.start = perf_counter()
        self.durations = defaultdict(float)
        self.done = set()
        self.total = self.pending = self.examined = 0
        self.unitCount = self.unitTotal = 0
        self.cancelled = False
        self.finished = []
        self.batchDone = self.batchTotal = 0
        self.actions = self.actionsTotal = 0
        self.phase = 1
        self.context = "local"
        self.modelState = "尚未请求"
        self.data = {}

    def activity(self, key):
        # The comparison run builds an independent reference. It is not the
        # final encoding stage. A model window may legitimately revisit 3–4.
        if self.context == "baseline":
            return 2
        if self.context == "analysis":
            if key in ("model", "retrieval"):
                return 3
            if key == "review":
                return 4
            return max(3, self.phase)
        if self.context == "fusion":
            return 5
        return {
            "read": 1,
            "terms": 1,
            "cases": 1,
            "events": 2,
            "objects": 2,
            "units": 6,
            "validation": 6,
            "rules": 7,
            "audit": 8,
            "details": 8,
            "timing": 8,
            "render": 8,
        }.get(key, self.phase)

    def send(self, stage, detail="", error=""):
        if self.context == "baseline" and stage not in (
            "events",
            "objects",
            "read",
            "terms",
        ):
            return
        if self.context == "analysis" and stage in ("events", "objects"):
            return
        if self.context == "fusion" and stage != "fusion":
            return
        self.phase = self.activity(stage)
        if error:
            self.modelState = error[:100]
        elif stage == "model":
            self.modelState = "等待模型首轮响应"
        elif stage == "review":
            self.modelState = "等待局部修正"
        elif stage == "validation" and self.context == "analysis":
            self.modelState = "正在验证模型响应"
        if self.cancelled:
            self.modelState = "已取消"
        try:
            from js import notifyProgress
        except ImportError:
            return
        notifyProgress(
            json.dumps(
                dict(
                    stage=stage,
                    phase=self.phase,
                    batchDone=self.batchDone,
                    batchTotal=self.batchTotal,
                    modelTotal=getattr(self, "modelTotal", 0),
                    modelState=self.modelState,
                    actions=self.actions,
                    actionsTotal=self.actionsTotal,
                    detail=detail,
                    error=error,
                    finished=self.finished,
                    processed=len(self.done),
                    total=self.total,
                    pending=self.pending,
                    reviewed=self.examined,
                    units=self.unitCount,
                    unitTotal=self.unitTotal,
                    elapsedMs=round(1000 * (perf_counter() - self.start)),
                ),
                ensure_ascii=False,
            )
        )

    def finish(self, stage):
        if self.context in ("baseline", "analysis", "fusion") and stage not in (
            "model",
            "review",
            "cases",
            "retrieval",
            "fusion",
            "events",
            "objects",
        ):
            return
        if stage not in self.finished:
            self.finished.append(stage)

    async def checkpoint(self):
        try:
            from js import yieldConversion
        except ImportError:
            return self.cancelled
        self.cancelled |= bool(await yieldConversion())
        return self.cancelled

    def timings(self):
        return {k: round(t * 1000, 2) for k, t in self.durations.items()}


@contextmanager
def conversion():
    run = Run()
    token = _active.set(run)
    try:
        yield run
    finally:
        _active.reset(token)


def current():
    return _active.get()


@contextmanager
def stage(key, detail="", announce=True):
    run = current()
    if not run:
        yield
        return
    if announce:
        run.send(key, detail)
    t = perf_counter()
    try:
        yield
        if announce:
            run.finish(key)
    finally:
        run.durations[key] += perf_counter() - t
