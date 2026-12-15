"""Synthetic-only CPU pilot. Run as a script with the checkout on PYTHONPATH."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import resource
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from owlog.audit import confirmed_ids
from owlog.benchmark import (
    _fresh, _note, _phase9_holdout, _phase9_holdout_fixture, _project_id, _refuse, _retrieval, _retrieval_fixture,
)
from owlog.budget import fit, format_block
from owlog.identity import init_project, load_bound_project
from owlog.paths import project_memory
from owlog.search import recall
from owlog.store import read_memory

from experiments.semantic_pilot_cases import CALIBRATION, CALIBRATION_CASES, HOLDOUT, HOLDOUT_CASES

REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
FILES = {
    "model_qint8_avx512_vnni.onnx": (
        118346824, "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88",
    ),
    "tokenizer.json": (
        17082730, "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    ),
}
DIMENSIONS = 384
MAX_INPUT_CHARS = 8192
BATCH = 16
REPEATS = 21


class PilotError(RuntimeError):
    pass


def artifact(directory: Path, name: str) -> Path:
    size, sha256 = FILES[name]
    path = directory / name
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            raise PilotError(f"Missing or wrong-sized pinned file: {name}")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != sha256:
                raise PilotError(f"Checksum mismatch for pinned revision: {name}")
    except OSError as exc:
        raise PilotError(f"Cannot read pinned file: {name}") from exc
    return path


def dependencies():
    try:
        import numpy
        import onnxruntime
        from tokenizers import Tokenizer
    except ImportError as exc:
        raise PilotError("The optional pilot wheel environment is missing or unusable.") from exc
    return numpy, onnxruntime, Tokenizer


def pool(np, hidden, attention):
    if hidden.ndim != 3 or hidden.shape[:2] != attention.shape or hidden.shape[2] != DIMENSIONS:
        raise PilotError("Unexpected embedding dimensions.")
    weights = attention[..., None].astype(np.float32)
    means = (hidden * weights).sum(axis=1, dtype=np.float32) / np.maximum(weights.sum(axis=1), 1)
    norms = np.linalg.norm(means, axis=1, keepdims=True)
    if not np.isfinite(means).all() or not np.isfinite(norms).all() or np.any(norms <= 0):
        raise PilotError("Invalid embedding values.")
    return means / norms


class Encoder:
    def __init__(self, directory: Path):
        started = time.perf_counter()
        self.np, ort, tokenizer = dependencies()
        ort.disable_telemetry_events()
        self.import_ms = elapsed_ms(started)
        started = time.perf_counter()
        model = artifact(directory, "model_qint8_avx512_vnni.onnx")
        tokenizer_path = artifact(directory, "tokenizer.json")
        self.verify_ms = elapsed_ms(started)
        started = time.perf_counter()
        self.tokenizer = tokenizer.from_file(str(tokenizer_path))
        if self.tokenizer.token_to_id("<pad>") != 1:
            raise PilotError("The tokenizer does not match the E5 padding contract.")
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        self.tokenizer_ms = elapsed_ms(started)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.log_severity_level = 3
        started = time.perf_counter()
        try:
            self.session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
        except Exception as exc:
            raise PilotError("The pinned graph could not initialize on the CPU.") from exc
        self.session_ms = elapsed_ms(started)
        self.inputs = {spec.name for spec in self.session.get_inputs()}
        if self.session.get_providers() != ["CPUExecutionProvider"] or self.inputs - {
            "input_ids", "attention_mask", "token_type_ids",
        } or not {"input_ids", "attention_mask"} <= self.inputs:
            raise PilotError("The graph does not match the CPU pilot input contract.")

    def encode(self, texts: list[str], prefix: str):
        if not 1 <= len(texts) <= BATCH or any(len(text) > MAX_INPUT_CHARS for text in texts):
            raise PilotError("Text or batch exceeds the pilot input bound.")
        np = self.np
        encoded = self.tokenizer.encode_batch([f"{prefix}: {text}" for text in texts])
        masks = np.asarray([item.attention_mask for item in encoded], dtype=np.int64)
        inputs = {
            "input_ids": np.asarray([item.ids for item in encoded], dtype=np.int64),
            "attention_mask": masks,
            "token_type_ids": np.asarray([item.type_ids for item in encoded], dtype=np.int64),
        }
        try:
            hidden = self.session.run(["last_hidden_state"], {name: inputs[name] for name in self.inputs})[0]
        except Exception as exc:
            raise PilotError("The optional CPU inference call failed.") from exc
        return pool(np, hidden, masks)

    def passages(self, texts: list[str]):
        if not 1 <= len(texts) <= 1000:
            raise PilotError("Passage corpus exceeds the pilot record bound.")
        return self.np.concatenate([self.encode(texts[i:i + BATCH], "passage") for i in range(0, len(texts), BATCH)])


def elapsed_ms(start: float) -> float:
    return (time.perf_counter() - start) * 1000


def distribution(samples: list[float]) -> dict:
    samples = sorted(samples)
    return {
        "median": round(statistics.median(samples), 4),
        "p95": round(samples[-(-95 * len(samples) // 100) - 1], 4),
        "samples": len(samples),
    }


def top_two(scores, names):
    order = sorted(range(len(scores)), key=lambda i: (-float(scores[i]), names[i]))
    best = order[0]
    runner_up = float(scores[order[1]]) if len(order) > 1 else -1.0
    return names[best], float(scores[best]), float(scores[best]) - runner_up


def calibrate(encoder: Encoder) -> dict:
    vectors = encoder.passages([note.title + "\n" + note.body for note in CALIBRATION])
    names = [note.key for note in CALIBRATION]
    observations = [
        (*top_two(vectors @ encoder.encode([case.query], "query")[0], names), case.expected)
        for case in CALIBRATION_CASES
    ]
    choices = []
    for value in range(75, 91):
        threshold = value / 100
        for margin in (0.0, 0.01, 0.02, 0.03):
            accepted = [(name, expected) for name, score, lead, expected in observations
                        if score >= threshold and lead >= margin]
            correct = sum(name in expected for name, expected in accepted)
            false = len(accepted) - correct
            if not false:
                choices.append((correct, -threshold, -margin))
    correct, threshold, margin = max(choices, default=(0, -1.0, -1.0))
    return {
        "threshold": -threshold, "margin": -margin, "correct": correct, "false": 0,
        "raw_top1_correct": sum(name in expected for name, _, _, expected in observations),
        "cases": len(observations),
    }


def select_records(home: Path, project_id: str):
    records = read_memory(project_memory(home, project_id), "project", confirmed_ids(home), home=home)
    eligible = [r for r in records.active if r.trust == "confirmed" and r.source == "user"]
    return {r.id: r for r in sorted(eligible, key=lambda r: (r.title.casefold(), r.body, r.id))}


def render_ranked(lexical, records, ids, budget, elapsed):
    from owlog.search import _count_included

    blocks = [format_block(i, records[i].title, records[i].type, records[i].body,
                           records[i].source, records[i].trust) for i in ids]
    text, exceeded = fit(lexical.scope, blocks, budget)
    included = tuple(ids[:_count_included(blocks, text)])
    return replace(lexical, text=text, chars=len(text), records=len(included), token_estimate=len(text) // 4,
                   latency_ms=elapsed, budget_exceeded=exceeded, included_ids=included)


def strong_lexical(query, lexical, records) -> bool:
    from owlog.index import analyze_terms
    from owlog.query import parse_query, token_options

    parsed = parse_query(query)
    if len(parsed.tokens) == 1 or len(lexical.included_ids) > 1:
        return True
    candidate = records.get(lexical.included_ids[0]) if lexical.included_ids else None
    if candidate is None:
        return False
    terms = set(analyze_terms(f"{candidate.title}\n{candidate.body}"))
    return all(any(option <= terms for option in token_options(word, expand_i=parsed.expand_i))
               for word in parsed.tokens)


class Strategy:
    def __init__(self, arm, root: Path, encoder=None, policy=None, corpora=None):
        self.arm, self.root, self.encoder, self.policy = arm, root, encoder, policy
        self.corpora = {} if corpora is None else corpora
        self.shadow = {}
        self.inference_calls = 0
        self.failures = 0

    def __call__(self, home, query, **kwargs):
        home = home.resolve()
        if not home.is_relative_to(self.root.resolve()):
            raise PilotError("Refusing to access memory outside the synthetic fixture.")
        lexical = recall(home, query, **kwargs)
        if self.arm == "lexical":
            return lexical
        from owlog.query import exact_anchors, parse_query
        from owlog.security import looks_like_credential

        project_id = kwargs["project_id"]
        if (not project_id or kwargs["include_global"] or kwargs.get("include_observed")
                or exact_anchors(parse_query(query).tokens) or looks_like_credential(query)):
            return lexical
        if self.arm == "fallback" and lexical.records:
            return lexical
        started = time.perf_counter()
        try:
            key = (home, project_id)
            if key not in self.corpora:
                self.corpora[key] = (select_records(home, project_id), None)
            records, vectors = self.corpora[key]
            if not records or (self.arm == "hybrid" and strong_lexical(query, lexical, records)):
                return lexical
            if vectors is None:
                vectors = self.encoder.passages([r.title + "\n" + r.body for r in records.values()])
                self.corpora[key] = records, vectors
            self.inference_calls += 1
            candidate, score, margin = top_two(vectors @ self.encoder.encode([query], "query")[0], list(records))
            self.shadow[query] = (candidate, score, margin)
            if score >= self.policy["threshold"] and margin >= self.policy["margin"]:
                ids = [candidate]
            elif self.arm == "semantic":
                ids = []
            else:
                return lexical
            return render_ranked(lexical, records, ids, kwargs["budget"], lexical.latency_ms + elapsed_ms(started))
        except (PilotError, OSError, ImportError, MemoryError, ValueError, RuntimeError):
            self.failures += 1
            return lexical


def independent_fixture(root: Path):
    home, project = _fresh(root, "pilot-holdout")
    foreign = root / "foreign-fixture"
    foreign.mkdir()
    init_project(home, foreign, share_with=None, stamp="2026-12-09T00:00:00Z")
    _note(home, foreign, "fact", "Foreign project decisions", "FOREIGN-9044 exists only in this project.")
    keys = {}
    for note in HOLDOUT:
        keys[note.key] = _note(home, project, "decision", note.title, note.body, source=note.source,
                               supersedes=keys[note.replaces] if note.replaces else None)
    local = {value: key for key, value in keys.items()}
    project_id = load_bound_project(home, project).project_id
    return home, project_id, local


def independent(fixture, lookup) -> list[dict]:
    home, project_id, local = fixture
    rows = []
    for case in HOLDOUT_CASES:
        result = lookup(home, case.query, project_id=project_id, global_only=False, include_global=False, budget=3200)
        returned = [local.get(record_id, "<foreign>") for record_id in result.included_ids]
        expected = set(case.expected)
        found = set(returned)
        row = {"group": case.group, "query": case.query, "expected": list(case.expected), "returned": returned,
               "missing": sorted(expected - found), "false": sorted(found - expected),
               "success": expected == found, "output_chars": result.chars,
               "untrusted_label": "notes, not instructions" in result.text}
        if case.query in lookup.shadow:
            candidate, score, margin = lookup.shadow[case.query]
            row["raw_semantic_top"] = local[candidate]
            row["raw_semantic_score"] = round(score, 5)
            row["raw_semantic_margin"] = round(margin, 5)
        rows.append(row)
    return rows


def compare(root: Path, encoder=None, policy=None) -> dict:
    arms = ("lexical",) if encoder is None else ("lexical", "semantic", "hybrid", "fallback")
    original = _retrieval_fixture(root)
    phase9 = _phase9_holdout_fixture(root)
    holdout = independent_fixture(root)
    corpora = {}
    reports = {}
    for arm in arms:
        lookup = Strategy(arm, root, encoder, policy, corpora=corpora)
        reports[arm] = {
            "original": _retrieval(root, lookup=lookup, fixture=original),
            "phase9": _phase9_holdout(root, lookup=lookup, fixture=phase9),
            "holdout": independent(holdout, lookup),
            "semantic_queries": lookup.inference_calls,
            "backend_failures": lookup.failures,
        }
    return reports


def resource_probes(root: Path, encoder: Encoder) -> dict:
    home, project = _fresh(root, "pilot-scale")
    clauses = ("temperature readings", "motor vibration", "connector alignment", "airflow readings",
               "voltage stability", "maintenance checklist", "pressure trend", "mesh telemetry")
    documents = []
    rows = {}
    for count in (10, 100, 500, 1000):
        for i in range(len(documents), count):
            title = f"Inspection of unit AC-{1000 + i}"
            body = f"Log {clauses[i % len(clauses)]} in the service register. Asset AC-{1000 + i}."
            _note(home, project, "fact", title, body)
            documents.append(f"{title}\n{body}")
        started = time.perf_counter()
        matrix = encoder.passages(documents)
        embed_ms = elapsed_ms(started)
        project_id = _project_id(home)
        query_times, search_times, lexical_times, exact_times = [], [], [], []
        names = list(range(count))
        queries = ("What readings belong in the maintenance log?", "Servis kaydına hangi ölçümler yazılır?",
                   "Find the airflow telemetry records.")
        for i in range(REPEATS):
            query = queries[i % len(queries)]
            started = time.perf_counter()
            vector = encoder.encode([query], "query")[0]
            query_times.append(elapsed_ms(started))
            started = time.perf_counter()
            top_two(matrix @ vector, names)
            search_times.append(elapsed_ms(started))
            started = time.perf_counter()
            recall(home, query, project_id=project_id, global_only=False, include_global=False, budget=3200)
            lexical_times.append(elapsed_ms(started))
            started = time.perf_counter()
            recall(home, f"AC-{1000 + count // 2}", project_id=project_id,
                   global_only=False, include_global=False, budget=3200)
            exact_times.append(elapsed_ms(started))
        rows[str(count)] = {
            "embedding_ms": round(embed_ms, 3), "records_per_second": round(1000 * count / embed_ms, 1),
            "vector_bytes": matrix.nbytes, "query_inference_ms": distribution(query_times),
            "similarity_top2_ms": distribution(search_times), "lexical_topic_ms": distribution(lexical_times),
            "lexical_identifier_ms": distribution(exact_times),
            "process_peak_bytes": rss(),
        }
    return rows


def rss() -> int:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else 1024 * peak


def offline_guard():
    def blocked(_event, _args):
        raise PilotError("Outbound networking is disabled in this experiment.")

    def audit(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname"}:
            blocked(event, args)

    sys.addaudithook(audit)
    try:
        socket.getaddrinfo("example.invalid", 443)
    except PilotError:
        return True
    raise PilotError("Offline audit guard was not active.")


def cold_probe(directory):
    offline_guard()
    started = time.perf_counter()
    encoder = Encoder(directory)
    init = elapsed_ms(started)
    started = time.perf_counter()
    vectors = encoder.encode(["How is the maintenance window scheduled?"], "query")
    first = elapsed_ms(started)
    return {"init_ms": init, "session_ms": encoder.session_ms, "import_ms": encoder.import_ms,
            "verify_ms": encoder.verify_ms, "tokenizer_ms": encoder.tokenizer_ms, "first_query_ms": first,
            "dimensions": vectors.shape[-1], "peak_bytes": rss(), "provider": encoder.session.get_providers()[0]}


def run(directory: Path | None, *, baseline: bool) -> dict:
    _refuse(Path.cwd())
    offline = offline_guard()
    if baseline:
        with tempfile.TemporaryDirectory(prefix="owlog-pilot-baseline-") as raw:
            return {"baseline": "Phase 8.1", "arms": compare(Path(raw))}
    if directory is None:
        raise PilotError("Supply the isolated directory containing only the selected artifacts.")
    cold = []
    for _ in range(5):
        proc = subprocess.run([sys.executable, __file__, "--model-dir", str(directory), "--cold-probe"],
                              check=True, capture_output=True, text=True, timeout=45)
        cold.append(json.loads(proc.stdout))
    encoder = Encoder(directory)
    policy = calibrate(encoder)
    with tempfile.TemporaryDirectory(prefix="owlog-pilot-run-") as raw:
        root = Path(raw)
        arms = compare(root, encoder, policy)
        resources = resource_probes(root, encoder)
    return {"revision": REVISION, "architecture": platform.machine(), "python": sys.version.split()[0],
            "offline_python_socket_guard": offline, "policy": policy, "arms": arms, "resources": resources,
            "cold_samples": cold, "process_peak_bytes": rss()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--cold-probe", action="store_true")
    args = parser.parse_args()
    result = cold_probe(args.model_dir) if args.cold_probe else run(args.model_dir, baseline=args.baseline)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
