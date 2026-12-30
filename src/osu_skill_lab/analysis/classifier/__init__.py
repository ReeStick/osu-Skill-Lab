"""Whole-difficulty classifier. One immutable ensemble per CPU process."""

import hashlib
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from osu_skill_lab.analysis.models import ParsedBeatmap, Slider
from osu_skill_lab.analysis.parser import PARSER_VERSION

HERE = Path(__file__).parent
CONFIG = json.loads((HERE / "model_config.json").read_bytes())
TAGS: tuple[str, ...] = tuple(CONFIG["tags"])
MODELS = tuple(HERE / f"ensemble_model_{i}.onnx" for i in range(1, 6))
FAMILIES = {
    "jumps": (
        "large jumps",
        "short jumps",
        "cross screen jumps",
        "slider jumps",
        "vertical jumps",
        "square jumps",
        "fast jumps",
    ),
    "streams": ("spaced streams", "cut streams", "deathstream", "variable streams"),
    "bursts": ("spaced bursts", "speed bursts"),
}
# Ignore checkout line endings when identifying the feature code and JSON.
MODEL_ID = hashlib.sha256(
    f"osu-beatmap-classifier/1:{PARSER_VERSION}".encode()
    + (HERE / "v2.py").read_text(encoding="utf-8").encode()
    + json.dumps(CONFIG, sort_keys=True).encode()
    + b"".join(hashlib.sha256(path.read_bytes()).digest() for path in MODELS)
).hexdigest()


@dataclass(frozen=True, slots=True)
class Prediction:
    source_sha256: str
    model_id: str
    scores: tuple[tuple[str, float], ...]


@cache
def _ensemble() -> tuple[Any, ...]:
    import onnxruntime as ort  # type: ignore[import-untyped]

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    return tuple(
        ort.InferenceSession(str(p), options, providers=["CPUExecutionProvider"]) for p in MODELS
    )


def predict(beatmap: ParsedBeatmap) -> Prediction | None:
    import numpy as np

    from .v2 import extract_features_v2

    objects: list[tuple[object, ...]] = []
    for obj in beatmap.hit_objects:
        head = (obj.position.x, obj.position.y, obj.start_time_ms, obj.type_flags)
        if isinstance(obj, Slider):
            points = [[p.x, p.y] for p in obj.control_points[1:]]
            objects.append((*head, obj.curve_type, points, obj.spans, obj.pixel_length))
        else:
            objects.append((*head, None, [], 1, 0.0))
    d = beatmap.difficulty
    settings = dict(
        CircleSize=d.circle_size,
        ApproachRate=d.approach_rate,
        OverallDifficulty=d.overall_difficulty,
        SliderMultiplier=d.slider_multiplier,
    )
    timing = [(p.time_ms, p.beat_length, p.uninherited) for p in beatmap.timing_points]
    try:
        with np.errstate(over="raise", invalid="raise"):
            vector = extract_features_v2(objects, settings, timing)  # type: ignore[no-untyped-call]
    except (ArithmeticError, ValueError):
        return None
    if not vector.any() or not np.isfinite(vector).all():
        return None
    x = (np.float32([vector]) - np.float32(CONFIG["scaler_mean"])) / np.float32(
        CONFIG["scaler_scale"]
    )
    scores = np.zeros(len(TAGS), dtype=np.float32)
    for model in _ensemble():
        scores += model.run(None, {model.get_inputs()[0].name: x})[0][0]
    scores /= len(MODELS)
    if not np.isfinite(scores).all():
        return None
    cutoff = np.float32(CONFIG["threshold"] - 0.5 * 10 ** -CONFIG["display_decimals"])
    return Prediction(
        beatmap.source_sha256,
        MODEL_ID,
        tuple(
            (tag, float(score)) for tag, score in zip(TAGS, scores, strict=True) if score >= cutoff
        ),
    )
