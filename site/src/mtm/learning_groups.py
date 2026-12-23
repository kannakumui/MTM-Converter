"""Question-only lineage features. No model, answers or retrieval context."""
import re
import unicodedata

from .document import prepare
from .inputs import read_segments
from .learning_knowledge import family
from .review import fingerprint
from .roles import predicates
from .scope import state
from .semantic import _clauses, _META


def lineage(question):
    segments = question.get("segments") or read_segments(
        question["sourceText"],question.get("station",""),"text")[0]
    children = prepare(segments).segments
    literal = "".join(re.sub(r"[\W_]+","",unicodedata.normalize("NFKC",s["text"]).casefold())
                      for s in segments)
    keys = {"Q-"+fingerprint(literal)[:24], family({"segments":children})}
    # Physical skeleton removes actor, object names, location, measures and fillers.
    # Unfamiliar predicates retain their productive stem via family(), so two
    # otherwise unrelated instructions are not grouped merely because both are new.
    path = []
    for seg in children:
        for part in _clauses(seg["text"]):
            if _META.match(part):
                continue
            actions = [values[0] for i,j,values in predicates(part,[]) if values]
            if not actions:
                path.append(family({"sourceText":part}))
            else:
                path.extend((state(part),k) for k in actions)
    if path:
        keys.add("P-"+fingerprint(path)[:24])
        # A filler or a repeated observation can split a longer operation.
        # Keep order. Do not use shortened instruction keys for short jobs.
        compact = [p for i,p in enumerate(path) if i==0 or path[i-1]!=p]
        if len(compact)>=3:
            keys.add("R-"+fingerprint(compact)[:24])
    scene = question.get("scenarioGroup","").strip().casefold()
    if scene:
        keys.add("S-"+fingerprint(scene)[:24])
    return sorted(keys)


def identities(questions):
    return dict(families=[family(q) for q in questions],groupKeys=[lineage(q) for q in questions])
