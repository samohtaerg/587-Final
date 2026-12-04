"""LLM generation backends and the resumable, budget-capped collection loop.

Both models get identical decode settings. Stop handling is made explicit: the same
stop-token *strings* are resolved to ids with each tokenizer and must map to the same
ids; each tokenizer's EOS must be in that set; HF generation_config defaults are
ignored (vLLM: generation_config="vllm"; Transformers: a fresh GenerationConfig).
"""
from __future__ import annotations

import os
import platform
import time
from dataclasses import dataclass
from typing import Callable

from .cache import BudgetExhausted, CostLedger, GenerationStore, cache_key
from .common import ConfigError, decode_config, decode_config_hash, experiment_id, stable_int, utc_now
from .prompting import add_special_tokens, bos_problem, input_hash, input_ids_problem, serialize_input


@dataclass
class GenRequest:
    request_id: str
    pool: str
    record_id: str
    question_hash: str
    prompt_hash: str
    model_role: str
    rollout_index: int
    seed: int
    model_input: str
    input_hash: str


@dataclass
class GenResult:
    request_id: str
    text: str
    input_tokens: int
    output_tokens: int
    finish_reason: str
    stop_reason: str | None
    latency_s: float


def request_id(cfg: dict, pool: str, record_id: str, role: str, k: int) -> str:
    return f"{experiment_id(cfg)}:{pool}:{record_id}:{role}:{k:03d}"


def request_seed(cfg: dict, pool: str, record_id: str, model_revision: str, k: int) -> int:
    return stable_int(cfg["experiment"]["master_seed"], pool, record_id, model_revision, k)


def build_requests(cfg: dict, pool: str, role: str, questions: list[dict], model_spec: dict,
                   depth: int) -> list[GenRequest]:
    """Canonical (pre-specified) order: question index, then rollout index."""
    fmt = cfg["prompt"]["format"]
    out = []
    for q in sorted(questions, key=lambda r: r["index"]):
        model_input = serialize_input(q["prompt_text"], fmt)
        ih = input_hash(model_input)
        for k in range(depth):
            out.append(GenRequest(
                request_id=request_id(cfg, pool, q["record_id"], role, k), pool=pool, record_id=q["record_id"],
                question_hash=q["question_hash"], prompt_hash=q["prompt_hash"], model_role=role, rollout_index=k,
                seed=request_seed(cfg, pool, q["record_id"], model_spec["revision"], k),
                model_input=model_input, input_hash=ih))
    return out


# ----------------------------------------------------------------------------- backends
class Backend:
    name = "abstract"

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.decode = decode_config(cfg)
        self.stop_token_ids: list[int] = []
        self.eos_token_id: int | None = None
        self.bos_token_id: int | None = None
        self.adds_bos_token: bool | None = None

    def load(self, model_spec: dict) -> None:
        raise NotImplementedError

    def generate(self, requests: list[GenRequest]) -> list[GenResult]:
        raise NotImplementedError

    def effective_params(self, seed: int) -> dict:
        raise NotImplementedError

    def fingerprint(self) -> dict:
        raise NotImplementedError

    def unload(self) -> None:
        pass

    def _resolve_stop_ids(self, tokenizer) -> None:
        ids = []
        for s in self.decode["stop_token_strings"]:
            tid = tokenizer.convert_tokens_to_ids(s)
            if tid is None or (getattr(tokenizer, "unk_token_id", None) is not None and tid == tokenizer.unk_token_id):
                raise ConfigError(f"stop token {s!r} is not a single token for this tokenizer")
            ids.append(int(tid))
        self.stop_token_ids = ids
        self.eos_token_id = getattr(tokenizer, "eos_token_id", None)
        if self.eos_token_id is not None and int(self.eos_token_id) not in ids:
            raise ConfigError(f"tokenizer EOS id {self.eos_token_id} is not among the shared stop ids {ids}; "
                              "the two models would stop under different rules")

    def _check_bos(self, tokenizer, adds_special_tokens: bool) -> None:
        """Record whether a BOS id starts the encoded input, and refuse a prompt format that would end
        up without BOS or with two (e.g. deepseek_r1_shared needs the tokenizer to add it)."""
        self.bos_token_id = getattr(tokenizer, "bos_token_id", None)
        fmt = self.cfg["prompt"]["format"]
        ids = list(tokenizer.encode("probe", add_special_tokens=adds_special_tokens))
        self.adds_bos_token = bool(ids) and self.bos_token_id is not None and ids[0] == self.bos_token_id
        sample = list(tokenizer.encode(serialize_input("probe", fmt), add_special_tokens=adds_special_tokens))
        problem = bos_problem(fmt, self.adds_bos_token) or input_ids_problem(fmt, sample, self.bos_token_id)
        if problem:
            raise ConfigError(problem)


def _gpu_info() -> dict:
    try:
        import torch
        if torch.cuda.is_available():
            return {"cuda": torch.version.cuda, "gpu_count": torch.cuda.device_count(),
                    "gpu_names": [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())],
                    "torch": torch.__version__}
        return {"cuda": None, "gpu_count": 0, "torch": torch.__version__}
    except Exception as exc:  # noqa: BLE001
        return {"error": repr(exc)}


class VLLMBackend(Backend):
    name = "vllm"

    def load(self, model_spec: dict) -> None:
        import vllm
        from vllm import LLM, SamplingParams
        from vllm.engine.arg_utils import EngineArgs
        e = self.cfg["engine"]
        kwargs = dict(model=model_spec["model_id"], revision=model_spec["revision"],
                      tokenizer=model_spec["model_id"], tokenizer_revision=model_spec["tokenizer_revision"],
                      dtype=e["dtype"], seed=int(self.cfg["experiment"]["master_seed"]),
                      gpu_memory_utilization=e["gpu_memory_utilization"],
                      tensor_parallel_size=e["tensor_parallel_size"], max_num_seqs=e["max_num_seqs"],
                      enable_prefix_caching=e["enable_prefix_caching"],
                      max_model_len=int(e["max_prompt_tokens"]) + int(self.decode["max_new_tokens"]),
                      generation_config="vllm")
        known = set(getattr(EngineArgs, "__dataclass_fields__", {}))
        self.dropped_engine_kwargs = sorted(k for k in kwargs if known and k not in known)
        if "generation_config" in self.dropped_engine_kwargs:
            # older vLLM: HF generation_config may add EOS ids; our explicit stop ids cover them (checked below)
            pass
        self.engine_kwargs = {k: v for k, v in kwargs.items() if not known or k in known}
        self.llm = LLM(**self.engine_kwargs)
        self._SamplingParams = SamplingParams
        self.vllm_version = vllm.__version__
        tok = self.llm.get_tokenizer()
        self.tok = tok
        self._resolve_stop_ids(tok)
        # true: vLLM encodes the text prompt itself (with special tokens, experiment 1);
        # false: we encode it without special tokens and pass the token ids (experiment 2)
        self.add_special = add_special_tokens(self.cfg)
        self._check_bos(tok, adds_special_tokens=self.add_special)
        self.topk_disabled = SamplingParams().top_k  # this version's "disabled" sentinel (-1 or 0)
        self.model_spec = model_spec

    def _sampling_params(self, seed: int):
        d = self.decode
        top_k = self.topk_disabled if int(d["top_k"]) == -1 else int(d["top_k"])
        return self._SamplingParams(
            n=int(d["samples_per_request"]), temperature=float(d["temperature"]), top_p=float(d["top_p"]),
            top_k=top_k, min_p=float(d["min_p"]), repetition_penalty=float(d["repetition_penalty"]),
            frequency_penalty=float(d["frequency_penalty"]), presence_penalty=float(d["presence_penalty"]),
            max_tokens=int(d["max_new_tokens"]), seed=int(seed), stop=list(d["stop_strings"]) or None,
            stop_token_ids=list(self.stop_token_ids), ignore_eos=False,
            skip_special_tokens=bool(d["skip_special_tokens"]), include_stop_str_in_output=False)

    def effective_params(self, seed: int) -> dict:
        sp = self._sampling_params(seed)
        keys = ["n", "temperature", "top_p", "top_k", "min_p", "repetition_penalty", "frequency_penalty",
                "presence_penalty", "max_tokens", "seed", "stop", "stop_token_ids", "ignore_eos",
                "skip_special_tokens", "include_stop_str_in_output"]
        return {k: getattr(sp, k, None) for k in keys} | {"repr": repr(sp)}

    def generate(self, requests: list[GenRequest]) -> list[GenResult]:
        params = [self._sampling_params(r.seed) for r in requests]
        t0 = time.time()
        if self.add_special:
            prompts = [r.model_input for r in requests]
        else:
            prompts = [{"prompt_token_ids": list(self.tok.encode(r.model_input, add_special_tokens=False))}
                       for r in requests]
        outs = self.llm.generate(prompts, params, use_tqdm=False)
        dt = (time.time() - t0) / max(1, len(requests))
        res = []
        for r, o in zip(requests, outs):
            c = o.outputs[0]
            res.append(GenResult(r.request_id, c.text, len(o.prompt_token_ids), len(c.token_ids),
                                 str(c.finish_reason), None if c.stop_reason is None else str(c.stop_reason), dt))
        return res

    def fingerprint(self) -> dict:
        return {"backend": "vllm", "engine_version": self.vllm_version, "dtype": self.cfg["engine"]["dtype"],
                "engine_kwargs": self.engine_kwargs, "dropped_engine_kwargs": self.dropped_engine_kwargs,
                "stop_token_ids": self.stop_token_ids, "eos_token_id": self.eos_token_id,
                "bos_token_id": self.bos_token_id, "adds_bos_token": self.adds_bos_token,
                "add_special_tokens": self.add_special, "latency_scope": "batch_amortized", "python": platform.python_version(), **_gpu_info()}

    def unload(self) -> None:
        try:
            import gc
            import torch
            del self.llm
            gc.collect()
            torch.cuda.empty_cache()
        except Exception:  # noqa: BLE001
            pass


class TransformersBackend(Backend):
    """Fallback: one request at a time so that each request's seed is honoured."""
    name = "transformers"

    def load(self, model_spec: dict) -> None:
        import torch
        import transformers
        from transformers import AutoModelForCausalLM, AutoTokenizer, GenerationConfig
        if float(self.decode["frequency_penalty"]) or float(self.decode["presence_penalty"]):
            raise ConfigError("frequency/presence penalties have no equivalent in transformers.generate")
        self.torch, self.GenerationConfig = torch, GenerationConfig
        self.tok = AutoTokenizer.from_pretrained(model_spec["model_id"], revision=model_spec["tokenizer_revision"])
        self.model = AutoModelForCausalLM.from_pretrained(model_spec["model_id"], revision=model_spec["revision"],
                                                          torch_dtype=getattr(torch, self.cfg["engine"]["dtype"]),
                                                          device_map="auto")
        self.model.generation_config = GenerationConfig()  # discard model-specific sampling defaults
        self._resolve_stop_ids(self.tok)
        self._check_bos(self.tok, adds_special_tokens=False)  # generate() encodes without special tokens
        self.tf_version = transformers.__version__

    def _gen_config(self):
        d = self.decode
        return self.GenerationConfig(
            do_sample=True, temperature=float(d["temperature"]), top_p=float(d["top_p"]),
            top_k=0 if int(d["top_k"]) == -1 else int(d["top_k"]),   # 0 disables top-k in HF
            min_p=None if float(d["min_p"]) == 0 else float(d["min_p"]),
            repetition_penalty=float(d["repetition_penalty"]), max_new_tokens=int(d["max_new_tokens"]),
            stop_strings=list(d["stop_strings"]) or None,
            eos_token_id=list(self.stop_token_ids),
            pad_token_id=self.tok.pad_token_id if self.tok.pad_token_id is not None else self.stop_token_ids[0])

    def effective_params(self, seed: int) -> dict:
        return {**self._gen_config().to_dict(), "seed": seed, "seeding": "torch.manual_seed per request"}

    def generate(self, requests: list[GenRequest]) -> list[GenResult]:
        torch = self.torch
        res = []
        gc = self._gen_config()
        for r in requests:
            torch.manual_seed(r.seed)
            enc = self.tok(r.model_input, return_tensors="pt", add_special_tokens=False).to(self.model.device)
            t0 = time.time()
            with torch.no_grad():
                out = self.model.generate(**enc, generation_config=gc, tokenizer=self.tok)
            dt = time.time() - t0
            gen = out[0, enc["input_ids"].shape[1]:].tolist()
            stopped = bool(gen) and gen[-1] in self.stop_token_ids
            stop_reason = str(gen[-1]) if stopped else None
            text = self.tok.decode(gen, skip_special_tokens=bool(self.decode["skip_special_tokens"]))
            # match vLLM: a stop string ends the output and is not included in it
            hits = [(text.find(sx), sx) for sx in self.decode["stop_strings"] if sx in text]
            if hits:
                pos, sx = min(hits)
                text, stopped, stop_reason = text[:pos], True, sx
            finish = "stop" if stopped or len(gen) < int(self.decode["max_new_tokens"]) else "length"
            res.append(GenResult(r.request_id, text, int(enc["input_ids"].shape[1]), len(gen), finish,
                                 stop_reason, dt))
        return res

    def fingerprint(self) -> dict:
        return {"backend": "transformers", "engine_version": self.tf_version, "dtype": self.cfg["engine"]["dtype"],
                "stop_token_ids": self.stop_token_ids, "eos_token_id": self.eos_token_id,
                "bos_token_id": self.bos_token_id, "adds_bos_token": self.adds_bos_token,
                "latency_scope": "per_request", "python": platform.python_version(), **_gpu_info()}


class MockBackend(Backend):
    """TEST-ONLY plumbing backend. Produces fake outputs from a hash; every record it makes is
    stamped backend='mock' and reports refuse to present such data as LLM results."""
    name = "mock"

    def __init__(self, cfg: dict, witness_by_input: dict[str, str] | None = None):
        if os.environ.get("RLVR_AUDIT_ALLOW_MOCK") != "1":
            raise ConfigError("the mock backend is for tests only (set RLVR_AUDIT_ALLOW_MOCK=1)")
        super().__init__(cfg)
        self.witness_by_input = witness_by_input or {}

    def load(self, model_spec: dict) -> None:
        self.model_spec = model_spec
        self.stop_token_ids = [0, 1]

    def effective_params(self, seed: int) -> dict:
        return {"mock": True, "seed": seed, **self.decode}

    def generate(self, requests: list[GenRequest]) -> list[GenResult]:
        delay = float(os.environ.get("RLVR_AUDIT_MOCK_DELAY", "0"))  # lets tests exercise time budgets
        if delay:
            time.sleep(delay)
        out = []
        role = self.model_spec["role"]
        for r in requests:
            p = 0.15 + 0.7 * (stable_int(r.record_id, "mock_p", bits=20) / (1 << 20))
            if role == "rlvr":
                p = min(1.0, p + 0.25 * (stable_int(r.record_id, "mock_gain", bits=20) / (1 << 20)))
            u = stable_int(r.seed, r.request_id, bits=24) / (1 << 24)
            witness = self.witness_by_input.get(r.input_hash, "1 + 1")
            kind = stable_int(r.seed, "kind", bits=8) % 4
            if u < p:
                text, finish = f"Some reasoning.\nFINAL: {witness}", "stop"
            elif kind == 0:
                text, finish = "I am not sure.", "stop"
            elif kind == 1:
                text, finish = "FINAL: 1 + 1", "stop"
            elif kind == 2:
                text, finish = "long " * 50, "length"
            else:
                text, finish = f"FINAL: {witness} + 0", "stop"
            n_out = 20 + stable_int(r.request_id, "len", bits=8)
            out.append(GenResult(r.request_id, text, 120, n_out, finish, None, 0.0))
        return out

    def fingerprint(self) -> dict:
        return {"backend": "mock", "engine_version": "mock-0", "dtype": "none", "stop_token_ids": [0, 1],
                "latency_scope": "none"}


def make_backend(cfg: dict, witness_by_input: dict | None = None) -> Backend:
    name = cfg["engine"]["backend"]
    if name == "vllm":
        return VLLMBackend(cfg)
    if name == "transformers":
        return TransformersBackend(cfg)
    if name == "mock":
        return MockBackend(cfg, witness_by_input)
    raise ConfigError(f"unknown backend {name!r}")


def engine_core(fp: dict) -> dict:
    return {"backend": fp.get("backend"), "engine_version": fp.get("engine_version"), "dtype": fp.get("dtype")}


# ----------------------------------------------------------------------------- collection loop
def _record(cfg: dict, req: GenRequest, spec: dict, fp: dict, dhash: str, res: GenResult | None,
            status: str, retry_count: int, error: str | None) -> dict:
    ckey = cache_key(spec["model_id"], spec["revision"], spec["tokenizer_revision"], req.input_hash, dhash,
                     engine_core(fp), req.seed)
    return {
        "experiment_id": experiment_id(cfg), "pool": req.pool, "record_id": req.record_id,
        "question_hash": req.question_hash, "prompt_hash": req.prompt_hash, "input_hash": req.input_hash,
        "model_role": req.model_role, "model_id": spec["model_id"], "model_revision": spec["revision"],
        "tokenizer_revision": spec["tokenizer_revision"], "decode_config_hash": dhash,
        "request_id": req.request_id, "seed": req.seed, "rollout_index": req.rollout_index,
        "raw_output": res.text if res else None,
        "input_tokens": res.input_tokens if res else None,
        "output_tokens": res.output_tokens if res else None,
        "finish_reason": res.finish_reason if res else None,
        "stop_reason": res.stop_reason if res else None,
        "truncated": (res.finish_reason == "length") if res else None,
        "latency_s": res.latency_s if res else None,
        "backend": fp.get("backend"), "engine_version": fp.get("engine_version"),
        "cache_key": ckey, "status": status, "retry_count": retry_count, "error": error,
        "timestamp": utc_now(),
    }


def collect(cfg: dict, store: GenerationStore, ledger: CostLedger, run_key: str, pool: str, role: str,
            questions: list[dict], depth: int, model_spec: dict, backend_factory: Callable[[], Backend],
            log: Callable[[str], None] = print, deadline: float | None = None) -> dict:
    """Generate every missing request for (pool, role). Returns a status dict; never
    re-generates a request that already has a successful record. With `deadline` (epoch
    seconds) no new chunk starts after that time (status 'time_budget')."""
    dhash = decode_config_hash(cfg)
    max_new = int(decode_config(cfg)["max_new_tokens"])
    reqs = build_requests(cfg, pool, role, questions, model_spec, depth)
    latest = store.latest()
    done = {rid for rid, rec in latest.items() if rec.get("status") == "ok"}
    for rid in done:
        rec = latest[rid]
        if rec["model_revision"] != model_spec["revision"] or rec["decode_config_hash"] != dhash:
            raise ConfigError(f"existing record {rid} was made with a different model revision or decode "
                              "config; refusing to mix them in one pool")
    pending = [r for r in reqs if r.request_id not in done]
    status = {"pool": pool, "role": role, "planned": len(reqs), "already_done": len(reqs) - len(pending),
              "generated": 0, "failed": 0, "status": "complete"}
    if not pending:
        log(f"[{run_key}] nothing to do ({len(reqs)} requests already complete)")
        return status

    if ledger.allowance(len(pending), max_new) == 0:
        ledger.mark_stop(run_key, "budget cap reached before start")
        status["status"] = "budget_exhausted"
        return status
    if deadline is not None and time.time() > deadline:
        status["status"] = "time_budget"
        return status

    backend = backend_factory()
    backend.load(model_spec)
    fp = backend.fingerprint()
    prev_engines = {rec.get("engine_version") for rec in latest.values() if rec.get("status") == "ok"}
    if prev_engines and prev_engines != {fp.get("engine_version")}:
        raise ConfigError(f"pool {pool}/{role} was started with engine {prev_engines}, now {fp.get('engine_version')}")
    status["engine_fingerprint"] = fp
    status["effective_params_example"] = backend.effective_params(pending[0].seed)
    chunk_size = int(cfg["engine"]["chunk_size"])
    max_retries = int(cfg["engine"]["max_retries"])
    i = 0
    try:
        while i < len(pending):
            if deadline is not None and time.time() > deadline:
                status["status"] = "time_budget"
                log(f"[{run_key}] time budget of this job used up; the next job continues from here")
                break
            allow = ledger.allowance(min(chunk_size, len(pending) - i), max_new)
            if allow == 0:
                ledger.mark_stop(run_key, "physical budget cap reached")
                status["status"] = "budget_exhausted"
                break
            chunk = pending[i:i + allow]
            ledger.begin_chunk(run_key, len(chunk), max_new)  # charged at the upper bound if the job dies now
            t0 = time.time()
            records, calls, fails = [], 0, 0
            try:
                results = backend.generate(chunk)
                calls += len(chunk)
                for req, res in zip(chunk, results):
                    records.append(_record(cfg, req, model_spec, fp, dhash, res, "ok", 0, None))
            except Exception as exc:  # noqa: BLE001 - service error / OOM: retry each request with the same seed
                calls += len(chunk)
                log(f"[{run_key}] chunk failed ({type(exc).__name__}: {exc}); retrying requests individually")
                for req in chunk:
                    res, err, tries = None, repr(exc), 0
                    while tries < max_retries and res is None:
                        if ledger.remaining_generations() - calls < 1 or \
                                ledger.remaining_output_tokens() < max_new:
                            break
                        tries += 1
                        calls += 1
                        try:
                            res = backend.generate([req])[0]
                        except Exception as exc2:  # noqa: BLE001
                            err = repr(exc2)
                    if res is None:
                        fails += 1
                        records.append(_record(cfg, req, model_spec, fp, dhash, None, "failed", tries, err))
                    else:
                        records.append(_record(cfg, req, model_spec, fp, dhash, res, "ok", tries, None))
            store.append(records)  # durable before the ledger moves on
            ok = [r for r in records if r["status"] == "ok"]
            ledger.record(run_key, calls, len(ok), fails, sum(r["output_tokens"] for r in ok),
                          sum(r["input_tokens"] for r in ok), time.time() - t0)
            status["generated"] += len(ok)
            status["failed"] += fails
            i += len(chunk)
            log(f"[{run_key}] {status['already_done'] + i}/{len(reqs)} requests handled; "
                f"ledger calls={ledger.totals['physical_calls']} out_tokens={ledger.totals['output_tokens']}")
    finally:
        backend.unload()
    if status["status"] == "complete" and status["failed"]:
        status["status"] = "complete_with_failures"
    return status


def resolve_model_specs(cfg: dict, offline_ok: bool = False) -> dict[str, dict]:
    """Pin model and tokenizer revisions to commit SHAs (queried from the Hub when unset)."""
    specs = {}
    for role in ("base", "rlvr"):
        m = cfg["models"][role]
        rev = m.get("revision")
        if not rev and cfg["engine"]["backend"] == "mock":
            rev = f"mock-{role}-rev"
        if not rev:
            try:
                from huggingface_hub import HfApi
                rev = HfApi().model_info(m["model_id"]).sha
            except Exception as exc:  # noqa: BLE001
                if offline_ok:
                    rev = None
                else:
                    raise ConfigError(f"cannot resolve the revision of {m['model_id']}: {exc!r}") from exc
        specs[role] = {"role": role, "model_id": m["model_id"], "revision": rev,
                       "tokenizer_revision": m.get("tokenizer_revision") or rev}
    return specs


__all__ = ["BudgetExhausted", "GenRequest", "GenResult", "build_requests", "collect", "make_backend",
           "resolve_model_specs", "request_id", "request_seed"]
