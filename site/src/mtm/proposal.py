"""V1.4.1 provider contract. These are suggestions, never authoritative measurements or times."""

from typing import Literal
from .motion import Motion
from .models_base import Family, Record, Completion, Relation


class EvidenceSpan(Record):
    segmentId: str
    quote: str


class FactSpan(EvidenceSpan):
    # Different fragments of one continuous goal need their own original roles.
    verb: str
    object: str
    hand: str
    origin: str
    target: str
    tool: str


class Behavior(Record):
    actor: str
    hand: str
    verb: str
    object: str
    origin: str
    target: str
    tool: str
    intent: str
    startState: str
    endState: str
    completion: Completion
    physicalBehavior: str


class Relationship(Record):
    relation: Relation
    mergeWith: list[str]
    splitRequired: bool
    reason: str


class Vocabulary(Record):
    matched: bool
    method: str


class Candidate(Record):
    family: Family
    kind: str
    suggestedCode: str
    condition: str
    reason: str


class Recommendation(Candidate):
    confidence: Literal["HIGH", "MEDIUM", "LOW", "UNKNOWN"]
    ruleReferences: list[str]
    estimatedOnly: bool


class Parameter(Record):
    name: str
    value: str
    basis: str


class ProposedParameters(Record):
    explicit: list[Parameter]
    inferred: list[Parameter]
    defaulted: list[Parameter]
    unknown: list[str]


class Review(Record):
    status: Literal[
        "CONFIRMABLE",
        "DEFAULT_ASSUMPTION",
        "SEMANTIC_ASSUMPTION",
        "MULTIPLE_CANDIDATES",
        "CONDITIONAL_ONLY",
        "BLOCKED",
    ]
    requiresConfirmation: bool
    questions: list[str]


class Proposal(Record):
    actionId: str
    segmentIds: list[str]
    originalText: str
    evidence: list[EvidenceSpan]
    semanticAnalysis: Behavior
    actionRelationship: Relationship
    standardDescription: str
    vocabularyMatch: Vocabulary
    recommendedCandidate: Recommendation
    alternativeCandidates: list[Candidate]
    parameters: ProposedParameters
    review: Review

    def project(self):
        """One durable grounded unit per quote. Continuity is checked again during assembly."""
        s, c, p = self.semanticAnalysis, self.recommendedCandidate, self.parameters
        alt = next(iter(self.alternativeCandidates), None)

        def params(values):
            return "、".join(f"{v.name}={v.value}（{v.basis}）" for v in values)

        if not self.evidence or set(e.segmentId for e in self.evidence) != set(
            self.segmentIds
        ):
            raise ValueError("片段编号与引用不一致")
        if not self.actionId.strip() or any(not e.quote.strip() for e in self.evidence):
            raise ValueError("动作编号或证据为空")
        for i, evidence in enumerate(self.evidence):
            yield dict(
                segmentId=evidence.segmentId,
                quote=evidence.quote,
                verb=s.verb,
                object=s.object,
                actor=s.actor,
                hand=s.hand,
                origin=s.origin,
                target=s.target,
                tool=s.tool,
                completion=s.completion,
                startState=s.startState,
                endState=s.endState,
                goal=s.intent,
                relation=self.actionRelationship.relation if i == 0 else "合并前项",
                family=c.family,
                kind=c.kind,
                standard=self.standardDescription,
                known=params(p.explicit),
                inferred=params(p.inferred),
                missing="、".join(p.unknown),
                rules=" ".join(c.ruleReferences),
                alternative=alt.family if alt else "",
                condition=alt.condition if alt else "",
                uncertainty="；".join(self.review.questions),
                proposal=self.model_dump(),
            )


# Keep Proposal as the durable V1.2-compatible part. Order is also generation order.
class Staged(Record):
    actionId: str
    segmentIds: list[str]
    originalText: str
    evidence: list[FactSpan]
    semanticAnalysis: Behavior
    motion: Motion
    actionRelationship: Relationship
    standardDescription: str
    vocabularyMatch: Vocabulary
    recommendedCandidate: Recommendation | None
    alternativeCandidates: list[Candidate]
    parameters: ProposedParameters
    review: Review

    def project(self):
        base = Proposal.model_validate(
            self.model_dump(exclude={"motion", "evidence"})
            | {
                # Keep the legacy worksheet projection valid without inventing a class.
                "recommendedCandidate": self.recommendedCandidate
                or Recommendation(
                    family="",
                    kind="",
                    suggestedCode="",
                    condition="",
                    reason="",
                    confidence="UNKNOWN",
                    ruleReferences=[],
                    estimatedOnly=True,
                ),
                "evidence": [
                    {"segmentId": e.segmentId, "quote": e.quote} for e in self.evidence
                ],
            },
            strict=True,
        )
        for i, (u, span) in enumerate(zip(base.project(), self.evidence)):
            facts = span.model_dump()
            if len(self.evidence) == 1:
                facts = {k: v or u[k] for k, v in facts.items()}
            motion = self.motion.model_dump()
            if i:
                motion.update(independentGoal=False, newTarget=False, interrupted=False)
            yield {**u, **facts, "motion": motion}


class Extraction(Record):
    actions: list[Staged]
