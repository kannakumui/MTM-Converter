"""Adapt validated question cells to the existing worksheet reader."""

import json

from .inputs import read_segments


def question_text(rows, station):
    if not rows or not isinstance(rows, list):
        raise ValueError("请导入题号、题目两列")
    result = []
    for index, (case_id, raw) in enumerate(rows, 1):
        try:
            segments, _ = read_segments(raw, station, "text")
        except ValueError as error:
            raise ValueError(f"题号 {case_id} 的原文不可用，{error}") from error
        for n, segment in enumerate(segments, 1):
            # Keep the ordinary segmenter and explicit step groups, with a
            # separate context per question even across embedded newlines.
            segment["groupId"] = f"q{index}.{segment['groupId']}"
            segment["stepId"] = case_id if len(segments) == 1 else f"{case_id} · {n}"
            segment["id"] = f"s{len(result) + 1}"
            result.append({key: value for key, value in segment.items() if value})
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))
