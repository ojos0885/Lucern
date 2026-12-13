"""Headless offline formula OCR engine backed by RapidLaTeXOCR ONNX Runtime.

Resource & 16 GB RAM governance:
- Zero FastAPI / Starlette / Electron dependencies and zero top-level imports of
  ``onnxruntime``, ``PIL``, ``numpy``, ``torch``, ``sympy``, ``mpmath``, ``pypdfium2``,
  or ``jsonschema``.
- Lazy singleton guarded by per-loop ``asyncio.Lock`` + thread-safe ``RLock``.
- Auto-unloads after 120s idle, on ``ResourceGuard`` pressure/critical transitions,
  on ``LocalHeavyEngineMutex`` eviction, and on ``register_pack_unload_hook``.
- Never raises ``FileNotFoundError`` when weights are absent; fails closed with
  ``{"ok": False, "reason": "pack_not_installed", ...}``.
"""

from __future__ import annotations

import asyncio
import gc
import importlib.util
import io
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any
from weakref import WeakKeyDictionary

from deeptutor.runtime.heavy_engine_mutex import get_heavy_engine_mutex
from deeptutor.runtime.resource_guard import NORMAL, get_resource_guard
from deeptutor.utils.latex.text_safe import (
    balance_math_delimiters as _balance_dollar_delimiters,
    compact_ocr_latex,
    has_broken_latex_env_or_braces,
)

logger = logging.getLogger(__name__)

PACK_ID = "ocr-umi-rapid-v1"
PACK_ID_ALIASES: tuple[str, ...] = ("ocr-umi-rapid-v1", "rapid-latex-ocr-onnx-v1")
ENGINE_NAME = "rapid_latex_onnx"
OCR_FORMULA_DIR_ENV = "LUCERN_OCR_FORMULA_DIR"
_IDLE_UNLOAD_SECONDS = 120.0
_MAX_IMAGE_BYTES = 20 * 1024 * 1024
_MAX_IMAGE_SIDE = 4096
_MAX_IMAGE_PIXELS = 16_000_000
_MIN_IMAGE_SIDE = 2
_MAX_DECODE_TOKENS = 512

_CTRL_OR_BAD_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd]")
_LATEX_BEGIN_RE = re.compile(r"\\begin\s*\{\s*([A-Za-z]+\*?)\s*\}")
_LATEX_END_RE = re.compile(r"\\end\s*\{\s*([A-Za-z]+\*?)\s*\}")


def is_onnxruntime_available() -> bool:
    return importlib.util.find_spec("onnxruntime") is not None


def balance_math_delimiters(text: str) -> str:
    """Clean and balance `$`/`$$` delimiters and `{}` braces in OCR LaTeX output."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    # Strip trailing/embedded illegal control chars
    raw = _CTRL_OR_BAD_RE.sub("", raw).strip()
    if not raw:
        return ""

    balanced = _balance_dollar_delimiters(raw)
    if not balanced:
        return ""

    # Balance `{` and `}` outside escaped `\{` / `\}`
    chars: list[str] = []
    depth = 0
    i = 0
    n = len(balanced)
    while i < n:
        ch = balanced[i]
        if ch == "\\" and i + 1 < n:
            chars.append(balanced[i : i + 2])
            i += 2
            continue
        if ch == "{":
            depth += 1
            chars.append(ch)
        elif ch == "}":
            if depth > 0:
                depth -= 1
                chars.append(ch)
            # Drop stray unmatched closing brace
        else:
            chars.append(ch)
        i += 1
    if depth > 0:
        chars.append("}" * depth)

    out = "".join(chars).strip()
    # Balance \left and \right only when a single trailing \right. is missing
    lefts = len(re.findall(r"\\left(?:\W|$)", out))
    rights = len(re.findall(r"\\right(?:\W|$)", out))
    if lefts > rights and (lefts - rights) <= 2:
        out = out + (" \\right." * (lefts - rights))
    elif rights > lefts:
        for _ in range(rights - lefts):
            idx = out.rfind("\\right")
            if idx != -1:
                after = out[idx + 6 :]
                # Strip delimiter token right after \right (e.g., '.', ')', ']', '\|', '\}')
                m = re.match(r"\s*(?:\\.|[()\[\]|.])?", after)
                drop_len = 6 + (m.end() if m else 0)
                out = (out[:idx] + out[idx + drop_len :]).strip()

    # Check \begin{...} / \end{...} parity
    begins = _LATEX_BEGIN_RE.findall(out)
    ends = _LATEX_END_RE.findall(out)
    if len(begins) > len(ends) and (len(begins) - len(ends)) <= 2:
        # Close unclosed environments in reverse order
        stack: list[str] = []
        for m in re.finditer(r"\\(begin|end)\s*\{\s*([A-Za-z]+\*?)\s*\}", out):
            kind, env = m.group(1), m.group(2)
            if kind == "begin":
                stack.append(env)
            elif stack and stack[-1] == env:
                stack.pop()
        for env in reversed(stack):
            out = f"{out} \\end{{{env}}}"

    return out.strip()


def _strip_outer_math_delimiters(tex: str) -> str:
    s = tex.strip()
    if len(s) >= 4 and s.startswith("$$") and s.endswith("$$"):
        return s[2:-2].strip()
    if len(s) >= 4 and s.startswith("\\[") and s.endswith("\\]"):
        return s[2:-2].strip()
    if len(s) >= 4 and s.startswith("\\(") and s.endswith("\\)"):
        return s[2:-2].strip()
    if len(s) >= 2 and s.startswith("$") and s.endswith("$") and s.count("$") == 2:
        return s[1:-1].strip()
    return s


def _candidate_pack_dirs() -> list[Path]:
    dirs: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path | None) -> None:
        if p is None:
            return
        try:
            rp = p.expanduser().resolve()
        except OSError:
            return
        if rp not in seen:
            seen.add(rp)
            dirs.append(rp)

    env_dir = os.environ.get(OCR_FORMULA_DIR_ENV, "").strip()
    if env_dir:
        _add(Path(env_dir))

    try:
        from deeptutor.services.voice import local_packs as lp_mod

        detect_fn = getattr(lp_mod, "detect_local_pack_artifacts", None)
        if callable(detect_fn):
            for pid in PACK_ID_ALIASES:
                try:
                    info = detect_fn(pid)
                    if isinstance(info, dict) and info.get("pack_dir"):
                        _add(Path(str(info["pack_dir"])))
                except Exception:
                    pass

        for pid in PACK_ID_ALIASES:
            try:
                _add(lp_mod.pack_install_dir(pid))
            except Exception:
                pass
    except Exception:
        pass

    try:
        from deeptutor.services.assets.pack_manager import resolve_pack_paths

        for pid in PACK_ID_ALIASES:
            try:
                resolved = resolve_pack_paths(pid)
                if resolved.get("install_dir"):
                    _add(Path(str(resolved["install_dir"])))
            except Exception:
                pass
    except Exception:
        pass

    try:
        from deeptutor.services.asset_path_resolver import (
            _candidate_model_cache_roots,
            resolve_asset_path,
        )

        for pid in PACK_ID_ALIASES:
            res = resolve_asset_path(pid, install_dir_rel=f"model_cache/ocr/{pid}")
            if res.get("resolved") and res.get("path") is not None:
                _add(Path(res["path"]))
        for root in _candidate_model_cache_roots():
            for pid in PACK_ID_ALIASES:
                _add(root / "ocr" / pid)
                _add(root / pid)
    except Exception:
        pass

    return dirs


def _locate_artifacts_in_dir(base: Path) -> dict[str, Path] | None:
    if not base.is_dir():
        return None
    for prefix in (base, base / "onnx"):
        if not prefix.is_dir():
            continue
        enc = prefix / "encoder.onnx"
        dec = prefix / "decoder.onnx"
        tok = prefix / "tokenizer.json"
        if not tok.is_file():
            tok = base / "tokenizer.json"
        if enc.is_file() and dec.is_file() and tok.is_file():
            artifacts: dict[str, Path] = {
                "pack_dir": base,
                "encoder": enc,
                "decoder": dec,
                "tokenizer": tok,
            }
            resizer = prefix / "image_resizer.onnx"
            if resizer.is_file():
                artifacts["image_resizer"] = resizer
            return artifacts
    return None


def resolve_formula_ocr_artifacts() -> dict[str, Path] | None:
    """Locate ``encoder.onnx``, ``decoder.onnx``, and ``tokenizer.json`` if installed."""
    for candidate in _candidate_pack_dirs():
        found = _locate_artifacts_in_dir(candidate)
        if found is not None:
            return found
    return None


def is_local_formula_ocr_available() -> bool:
    """Return True when ``onnxruntime`` and valid formula OCR ONNX artifacts exist on disk."""
    try:
        if not is_onnxruntime_available():
            return False
        return resolve_formula_ocr_artifacts() is not None
    except Exception:
        return False


class _FormulaOnnxRuntime:
    def __init__(self) -> None:
        self._thread_lock = threading.RLock()
        self._loop_locks: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
            WeakKeyDictionary()
        )
        self._encoder_sess: Any = None
        self._decoder_sess: Any = None
        self._resizer_sess: Any = None
        self._id_to_token: dict[int, str] = {}
        self._bos_id: int = 1
        self._eos_id: int = 2
        self._pad_id: int = 0
        self._pack_dir: Path | None = None
        self._last_used: float = 0.0
        self._idle_timer: threading.Timer | None = None
        self._guard_registered: bool = False
        self._pack_hook_registered: bool = False

    def _get_async_lock(self) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        with self._thread_lock:
            lock = self._loop_locks.get(loop)
            if lock is None:
                lock = asyncio.Lock()
                self._loop_locks[loop] = lock
            return lock

    def _ensure_callbacks(self) -> None:
        if not self._guard_registered:
            try:
                get_resource_guard().add_transition_callback(self._on_resource_level_change)
                self._guard_registered = True
            except Exception:
                pass
        if not self._pack_hook_registered:
            try:
                from deeptutor.services.assets.pack_manager import register_pack_unload_hook

                register_pack_unload_hook("ocr_formula", unload_formula_onnx_engine)
                self._pack_hook_registered = True
            except Exception:
                pass

    def _on_resource_level_change(self, level: str) -> None:
        if level != NORMAL:
            logger.info("ResourceGuard entered %s; unloading formula ONNX OCR engine.", level)
            self.unload()

    def _schedule_idle_unload(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
        timer = threading.Timer(_IDLE_UNLOAD_SECONDS, self._check_idle_unload)
        timer.daemon = True
        timer.start()
        self._idle_timer = timer

    def _check_idle_unload(self) -> None:
        with self._thread_lock:
            if self._encoder_sess is None and self._decoder_sess is None:
                return
            if (time.monotonic() - self._last_used) >= _IDLE_UNLOAD_SECONDS - 1.0:
                self.unload()

    @property
    def is_loaded(self) -> bool:
        with self._thread_lock:
            return self._encoder_sess is not None and self._decoder_sess is not None

    def unload(self) -> None:
        with self._thread_lock:
            if self._idle_timer is not None:
                self._idle_timer.cancel()
                self._idle_timer = None
            was_loaded = (
                self._encoder_sess is not None
                or self._decoder_sess is not None
                or self._resizer_sess is not None
            )
            self._encoder_sess = None
            self._decoder_sess = None
            self._resizer_sess = None
            self._id_to_token = {}
            self._pack_dir = None
        if was_loaded:
            gc.collect()

    def _load_tokenizer_sync(self, tok_path: Path) -> None:
        raw = json.loads(tok_path.read_text(encoding="utf-8"))
        vocab: dict[str, int] = {}
        if isinstance(raw, dict):
            model_vocab = (raw.get("model") or {}).get("vocab")
            if isinstance(model_vocab, dict):
                vocab = {str(k): int(v) for k, v in model_vocab.items() if isinstance(v, int)}
            elif isinstance(raw.get("vocab"), dict):
                vocab = {str(k): int(v) for k, v in raw["vocab"].items() if isinstance(v, int)}
            added = raw.get("added_tokens")
            if isinstance(added, list):
                for item in added:
                    if isinstance(item, dict) and isinstance(item.get("id"), int) and item.get("content"):
                        vocab[str(item["content"])] = int(item["id"])
        id_to_tok = {idx: tok for tok, idx in vocab.items()}
        self._id_to_token = id_to_tok
        self._pad_id = vocab.get("[PAD]", vocab.get("<pad>", 0))
        self._bos_id = vocab.get("[BOS]", vocab.get("<s>", vocab.get("<bos>", 1)))
        self._eos_id = vocab.get("[EOS]", vocab.get("</s>", vocab.get("<eos>", 2)))

    def _ensure_loaded_sync(self, artifacts: dict[str, Path]) -> None:
        self._ensure_callbacks()
        pack_dir = artifacts["pack_dir"]
        with self._thread_lock:
            if (
                self._encoder_sess is not None
                and self._decoder_sess is not None
                and self._pack_dir == pack_dir
            ):
                self._last_used = time.monotonic()
                return
            self.unload()
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = min(4, max(1, (os.cpu_count() or 4) // 2))
            opts.inter_op_num_threads = 1
            self._load_tokenizer_sync(artifacts["tokenizer"])
            self._encoder_sess = ort.InferenceSession(
                str(artifacts["encoder"]),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            self._decoder_sess = ort.InferenceSession(
                str(artifacts["decoder"]),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            if "image_resizer" in artifacts:
                self._resizer_sess = ort.InferenceSession(
                    str(artifacts["image_resizer"]),
                    sess_options=opts,
                    providers=["CPUExecutionProvider"],
                )
            self._pack_dir = pack_dir
            self._last_used = time.monotonic()
            self._schedule_idle_unload()

    def _decode_tokens(self, token_ids: list[int]) -> str:
        specials = {self._pad_id, self._bos_id, self._eos_id}
        pieces: list[str] = []
        for tid in token_ids:
            if tid in specials:
                continue
            tok = self._id_to_token.get(tid, "")
            if not tok or tok in {"[PAD]", "[BOS]", "[EOS]", "<pad>", "<s>", "</s>", "[UNK]"}:
                continue
            pieces.append(tok)
        text = "".join(pieces)
        text = text.replace("Ġ", " ").replace("▁", " ")
        return text.strip()

    def _validate_and_preprocess_image(self, png_bytes: bytes) -> tuple[Any | None, str | None]:
        if not png_bytes or len(png_bytes) > _MAX_IMAGE_BYTES:
            return None, "invalid_image"
        from PIL import Image
        import numpy as np

        try:
            with Image.open(io.BytesIO(png_bytes)) as img:
                img.load()
                w, h = img.size
                if (
                    w < _MIN_IMAGE_SIDE
                    or h < _MIN_IMAGE_SIDE
                    or w > _MAX_IMAGE_SIDE
                    or h > _MAX_IMAGE_SIDE
                    or (w * h) > _MAX_IMAGE_PIXELS
                ):
                    return None, "invalid_image"
                gray = img.convert("L")
                # Pad/resize to model-friendly multiples of 32 while bounding max side
                target_h = max(32, min(672, ((h + 31) // 32) * 32))
                target_w = max(32, min(896, ((w + 31) // 32) * 32))
                if gray.size != (target_w, target_h):
                    gray = gray.resize((target_w, target_h))
                arr = np.asarray(gray, dtype=np.float32) / 255.0
                arr = (arr - 0.7931) / 0.1938
                tensor = arr[None, None, :, :]
                return tensor, None
        except Exception:
            return None, "invalid_image"

    def _infer_sync(self, tensor: Any, deadline: float) -> str:
        import numpy as np

        with self._thread_lock:
            assert self._encoder_sess is not None and self._decoder_sess is not None
            enc_inputs = self._encoder_sess.get_inputs()
            enc_name = enc_inputs[0].name if enc_inputs else "x"
            enc_out = self._encoder_sess.run(None, {enc_name: tensor})
            memory = enc_out[0]

            dec_inputs = self._decoder_sess.get_inputs()
            dec_names = [inp.name for inp in dec_inputs]
            generated: list[int] = [self._bos_id]

            for _ in range(_MAX_DECODE_TOKENS):
                if time.monotonic() > deadline:
                    raise TimeoutError("formula_onnx_decode_timeout")
                seq = np.array([generated], dtype=np.int64)
                feed: dict[str, Any] = {}
                if len(dec_names) >= 2:
                    feed[dec_names[0]] = seq
                    feed[dec_names[1]] = memory
                    if len(dec_names) >= 3:
                        feed[dec_names[2]] = np.ones_like(seq, dtype=np.int64)
                elif len(dec_names) == 1:
                    feed[dec_names[0]] = seq
                logits = self._decoder_sess.run(None, feed)[0]
                next_logits = logits[0, -1] if logits.ndim == 3 else logits[0]
                next_id = int(np.argmax(next_logits))
                if next_id == self._eos_id:
                    break
                generated.append(next_id)
            self._last_used = time.monotonic()
            self._schedule_idle_unload()
        return self._decode_tokens(generated)

    def _recognize_sync(
        self,
        png_bytes: bytes,
        artifacts: dict[str, Path],
        timeout_sec: float,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        deadline = time.monotonic() + max(0.2, float(timeout_sec))

        tensor, img_err = self._validate_and_preprocess_image(png_bytes)
        if img_err is not None or tensor is None:
            return {
                "ok": False,
                "reason": img_err or "invalid_image",
                "latex": "",
                "markdown": "",
                "engine": ENGINE_NAME,
            }

        self._ensure_loaded_sync(artifacts)
        try:
            raw_tex = self._infer_sync(tensor, deadline)
        except TimeoutError:
            return {
                "ok": False,
                "reason": "timeout",
                "latex": "",
                "markdown": "",
                "engine": ENGINE_NAME,
            }
        except Exception as exc:
            logger.warning("Formula ONNX inference failed: %s", exc)
            return {
                "ok": False,
                "reason": f"inference_error:{type(exc).__name__}",
                "latex": "",
                "markdown": "",
                "engine": ENGINE_NAME,
            }

        cleaned = compact_ocr_latex(raw_tex)
        cleaned = balance_math_delimiters(cleaned)
        latex = _strip_outer_math_delimiters(cleaned)
        if not latex or _CTRL_OR_BAD_RE.search(latex):
            return {
                "ok": False,
                "reason": "empty_output" if not latex else "invalid_output",
                "latex": "",
                "markdown": "",
                "engine": ENGINE_NAME,
            }

        markdown = f"$${latex}$$"
        if has_broken_latex_env_or_braces(markdown):
            return {
                "ok": False,
                "reason": "unbalanced_latex",
                "latex": "",
                "markdown": "",
                "engine": ENGINE_NAME,
            }

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "ok": True,
            "latex": latex,
            "markdown": markdown,
            "engine": ENGINE_NAME,
            "elapsed_ms": elapsed_ms,
        }

    async def recognize(self, png_bytes: bytes, *, timeout_sec: float = 15.0) -> dict[str, Any]:
        self._ensure_callbacks()
        if not is_onnxruntime_available():
            return {
                "ok": False,
                "reason": "onnxruntime_not_installed",
                "latex": "",
                "markdown": "",
                "engine": ENGINE_NAME,
            }
        artifacts = resolve_formula_ocr_artifacts()
        if artifacts is None:
            return {
                "ok": False,
                "reason": "pack_not_installed",
                "latex": "",
                "markdown": "",
                "engine": ENGINE_NAME,
            }

        async with self._get_async_lock():
            try:
                return await asyncio.wait_for(
                    get_heavy_engine_mutex().run_in_thread(
                        "local_formula_ocr",
                        350,
                        unload_formula_onnx_engine,
                        lambda: self._recognize_sync(png_bytes, artifacts, timeout_sec),
                    ),
                    timeout=max(0.2, float(timeout_sec)),
                )
            except (asyncio.TimeoutError, TimeoutError):
                return {
                    "ok": False,
                    "reason": "timeout",
                    "latex": "",
                    "markdown": "",
                    "engine": ENGINE_NAME,
                }


_RUNTIME = _FormulaOnnxRuntime()

try:
    _RUNTIME._ensure_callbacks()
except Exception:
    pass


def unload_formula_onnx_engine(_pack_id: str | None = None) -> None:
    """Synchronously unload the cached formula ONNX sessions to free RAM."""
    _RUNTIME.unload()


def is_formula_onnx_session_loaded() -> bool:
    return _RUNTIME.is_loaded


async def recognize_formula_png(
    png_bytes: bytes,
    *,
    timeout_sec: float = 15.0,
) -> dict[str, Any]:
    """Recognize a cropped formula PNG via local RapidLaTeXOCR ONNX Runtime."""
    return await _RUNTIME.recognize(png_bytes, timeout_sec=timeout_sec)


__all__ = [
    "ENGINE_NAME",
    "OCR_FORMULA_DIR_ENV",
    "PACK_ID",
    "PACK_ID_ALIASES",
    "balance_math_delimiters",
    "is_formula_onnx_session_loaded",
    "is_local_formula_ocr_available",
    "recognize_formula_png",
    "resolve_formula_ocr_artifacts",
    "unload_formula_onnx_engine",
]
