"""Port of the ZONOS3-Mini prefix decoder onto the installed HF port.

Stage 6: this code is now part of the product behind the Zonos ``prefix``
generation mode (``tools/zonos_prefix/__init__.py``); ``full`` remains the
verified fallback.

Provenance:
- The row-driven generation loop mirrors ``Zonos3MiniForTextToSpeech.generate_rows``
  of the installed HF remote code (snapshot ``e39d30df``, Apache-2.0).
- ``HFISTFTStream`` is the HF-codec twin of ``zonos3.codec.istft_head_a_20261002.stream.ISTFTStream``
  from Zyphra/ZONOS3-Mini upstream ``77a3baf`` (MIT, Copyright (c) 2026 Zyphra, Inc.).
- ``PrefixDecoder`` is used unmodified from the upstream package when it is
  importable (research venv); a numpy-only fallback copy is in ``prefix_fallback.py``.

The product imports this module only for the ``prefix`` TTS mode; all
switches are environment/default arguments, and ``full`` mode never touches it.
"""

from __future__ import annotations

import importlib
import math
import os
import time

import numpy as np
import torch
from torch.nn import functional as F

# Master switch: the whole experiment is disable-able without touching the
# product. AURALOOM_ZONOS_PREFIX_EXPERIMENT=0 makes proto_prefix.py exit
# immediately; nothing in the product imports this module.
EXPERIMENT_ENV = "AURALOOM_ZONOS_PREFIX_EXPERIMENT"


def experiment_enabled() -> bool:
    return os.environ.get(EXPERIMENT_ENV, "1") != "0"

try:  # upstream package is importable in the research venv only
    from zonos3.codec.stream_device import IstftHeadStream, ResamplerStream
    from zonos3.tts.stream import PrefixDecoder, StreamSettings, prefix_chunks
    UPSTREAM_AVAILABLE = True
except Exception:  # noqa: BLE001
    try:
        from .stream_fallback import (IstftHeadStream, PrefixDecoder, ResamplerStream,
                                      StreamSettings, prefix_chunks)
    except ImportError:
        from stream_fallback import (IstftHeadStream, PrefixDecoder, ResamplerStream,
                                     StreamSettings, prefix_chunks)
    UPSTREAM_AVAILABLE = False


def model_module(model):
    return importlib.import_module(type(model).__module__)


# --------------------------------------------------------------------------- LM rows

def make_sampling(model, params: dict | None = None):
    """``_Sampling`` with the checkpoint defaults, overridden by Auraloom params."""
    mod = model_module(model)
    g = model.config.generation
    p = dict(params or {})

    def pick(value, key):
        return g[key] if value is None else value

    topk = int(pick(p.get("top_k"), "topk"))
    codebooks = int(pick(p.get("repetition_codebooks"), "repetition_codebooks"))
    return mod._Sampling(
        temperature=max(float(pick(p.get("temperature"), "temperature")), 1e-6),
        topk=topk if topk >= 1 else int(model.config.lm["codebook_size"]),
        top_p=min(max(float(pick(p.get("top_p"), "top_p")), 0.0), 1.0),
        min_p=max(float(pick(p.get("min_p"), "min_p")), 0.0),
        repetition_window=max(int(pick(p.get("repetition_window"), "repetition_window")), 0),
        repetition_penalty=max(float(pick(p.get("repetition_penalty"), "repetition_penalty")), 1.0),
        repetition_codebooks=(model.config.lm["n_codebooks"] if codebooks < 0
                              else min(max(codebooks, 0), model.config.lm["n_codebooks"])),
    )


def generate_rows_iter(model, cond, twin=None, *, cfg_scale: float = 1.0,
                       sampling, seed: int, max_new_frames: int):
    """The HF ``generate_rows`` loop as a generator: yields (row, eos_frame, finished)."""
    mod = model_module(model)
    c = model.config.lm
    n, pad, eoa = c["n_codebooks"], c["audio_pad_id"], c["eoa_id"]
    device = model.lm.multi_output.weight.device
    generator = torch.Generator(device=device).manual_seed(int(seed))
    prompt = cond.rows.to(torch.int32)
    has_audio_prefix = bool((prompt[-1, :n] != pad).any())
    branches = [(cond, mod.Zonos3MiniCache())] + \
               ([] if twin is None else [(twin, mod.Zonos3MiniCache())])

    def step(ids):
        return [
            model.lm(
                branch.rows if ids is None else ids,
                cache,
                speaker_rows=branch.speaker_rows() if ids is None else None,
                condition_rows=branch.condition_rows() if ids is None else None,
                logits_to_keep=1,
            )[-1].float()
            for branch, cache in branches
        ]

    outs = step(None)
    rows: list = []
    history = prompt[:, :n].clone()
    eos_frame, countdown, remain = -1, -1, int(max_new_frames)
    while True:
        logits = outs[0]
        if twin is not None and cfg_scale != 1.0:
            logits = outs[1] if cfg_scale == 0.0 else outs[1] + cfg_scale * (outs[0] - outs[1])
        generated = len(rows)
        row = mod._sample_row(
            logits, sampling, history, generated,
            codebook_size=c["codebook_size"], pad=pad, stop=eoa,
            text_vocab=c["text_vocab"], generator=generator)
        if not has_audio_prefix and generated < n - 1:  # cold start: delay triangle stays padding
            row[generated + 1:n] = pad
        rows.append(row)
        history = torch.cat((history, row[None, :n]), dim=0)
        remain -= 1
        finished = remain <= 0
        if eos_frame < 0:
            cols = [i for i, tok in enumerate(row[:n].tolist()) if tok == eoa]
            if cols:
                eos_frame, countdown = max(0, generated - max(cols)), n + 1
        if countdown > 0:
            countdown -= 1
            finished = finished or countdown == 0
        yield row, (eos_frame if eos_frame >= 0 else None), finished
        if finished:
            return
        outs = step(row[None])


# --------------------------------------------------------------------------- codec stream

def _convnext(block, x, hist):
    """HF ``_ConvNeXt`` forward with the left zero padding replaced by history."""
    k = block.dwconv.kernel_size[0]
    if hist is None:
        hist = x.new_zeros(x.shape[0], x.shape[1], k - 1)
    xf = torch.cat((hist.to(x.dtype), x), -1)
    h = block.dwconv(xf).transpose(1, 2)
    h = block.pwconv2(F.gelu(block.pwconv1(block.norm(h))))
    return x + h.transpose(1, 2), xf[..., -(k - 1):]


def _moss_layer(layer, x, pos0, cache):
    """One HF ``_MossLayer`` on positions [pos0, pos0+t) attending to cached keys/values
    (the upstream ``zonos3.codec.istft_head_a_20261002.stream._moss_layer``; the HF
    layer has the same parameters)."""
    b, t, d = x.shape
    q, k, v = layer.qkv(layer.norm1(x)).reshape(b, t, 3, layer.heads, layer.head_dim).unbind(2)
    frequency = torch.exp(
        torch.arange(layer.head_dim // 2, device=x.device, dtype=torch.float32)
        * (-math.log(10000.0) * 2 / layer.head_dim))
    steps = torch.arange(t, device=x.device)
    phase = (pos0 + steps).to(torch.float32)[:, None] * frequency[None, :]
    cos, sin = phase.cos()[None, :, None, :], phase.sin()[None, :, None, :]

    def rope(z):
        zf = z.float().reshape(b, t, layer.heads, layer.head_dim // 2, 2)
        r, i = zf.unbind(-1)
        return torch.stack((r * cos - i * sin, r * sin + i * cos), -1).flatten(-2).to(z.dtype)

    q, k = rope(q), rope(k)
    q, k, v = (z.transpose(1, 2) for z in (q, k, v))
    if cache is not None:
        k = torch.cat((cache[0].to(k.dtype), k), 2)
        v = torch.cat((cache[1].to(v.dtype), v), 2)
    width = k.shape[2]
    delta = (steps + (width - t))[:, None] - torch.arange(width, device=x.device)[None, :]
    valid = (delta >= 0) & (delta < layer.context)
    bias = x.new_full((t, (width + 7) // 8 * 8), float("-inf"))
    bias[:, :width].masked_fill_(valid, 0)
    attn = F.scaled_dot_product_attention(q, k, v, attn_mask=bias[:, :width])
    keep = layer.context - 1
    cache = (k[:, :, -keep:], v[:, :, -keep:]) if keep > 0 else None
    x = x + layer.attention_scale * layer.attention_out(attn.transpose(1, 2).reshape(b, t, d))
    return x + layer.ffn_scale * layer.ffn(layer.norm2(x)), cache


class HFISTFTStream:
    """Stateful codec decode of the HF port (same contract as upstream ``ISTFTStream``:
    ``frames``, ``decode(codes [n, codebooks] int64)``, ``flush()``)."""

    def __init__(self, codec, max_chunk: int = 32):
        mod = model_module(codec)
        self.mod = mod
        self.codec = codec
        self.c = codec.c
        self.n_codebooks = 1 + int(self.c["residual_codebooks"])
        self.max_chunk = int(max_chunk)
        self.frames = 0
        self.sem_blocks = list(codec.semantic_head[:-1])
        self.sem_out = codec.semantic_head[-1]
        self.sem_hist = [None] * len(self.sem_blocks)
        head = codec.head
        self.head = head
        self.head_hist = [None] * len(head.blocks)
        self.kv = [[None] * len(s.layers) if isinstance(s, mod._MossStage) else None
                   for s in codec.stages]
        self.device = next(codec.parameters()).device
        windows = [torch.hann_window(int(n), periodic=True, device=self.device)
                   for n in head.n_ffts]
        self.head_stream = IstftHeadStream(
            head.n_ffts, head.hop, windows, head.mixer.weight[0].detach(),
            math.log(100.0), self.device)
        self.resampler = ResamplerStream(
            codec.to_external_kernel[:, 0].detach(),
            self.c["resample_orig"], self.c["resample_new"],
            self.c["resample_width"], self.device)

    def decode(self, codes: np.ndarray) -> np.ndarray:
        codes = np.asarray(codes)
        if codes.ndim != 2 or codes.shape[1] != self.n_codebooks:
            raise ValueError(f"codes must be [frames, {self.n_codebooks}]")
        parts = [self._chunk(codes[i:i + self.max_chunk])
                 for i in range(0, len(codes), self.max_chunk)]
        return np.concatenate(parts) if parts else np.zeros(0, np.float32)

    def flush(self) -> np.ndarray:
        with torch.inference_mode():
            out = torch.cat([self.resampler.push(self.head_stream.flush()),
                             self.resampler.flush()])
        return out.cpu().numpy()

    def _chunk(self, codes: np.ndarray) -> np.ndarray:
        n = len(codes)
        packed = torch.as_tensor(np.ascontiguousarray(codes.T[None]),
                                 dtype=torch.int64, device=self.device)
        state = (self.sem_hist, self.kv, self.head_hist)
        with torch.inference_mode():
            ys, state = self._trunk(packed, torch.full((), self.frames, dtype=torch.int64,
                                                      device=self.device), *state)
        self.sem_hist, self.kv, self.head_hist = state
        out = self.resampler.push(self.head_stream.push(*ys))
        self.frames += n
        return out.cpu().numpy()

    def _trunk(self, packed, frames, sem_hist, kv, head_hist):
        m, dev = self.codec, self.device.type
        sem_hist, head_hist = list(sem_hist), list(head_hist)
        kv = [None if layers is None else list(layers) for layers in kv]
        with torch.autocast(dev, enabled=False):
            x = m.quantizers[0](packed[:, 0])
            for i, block in enumerate(self.sem_blocks):
                x, sem_hist[i] = _convnext(block, x, sem_hist[i])
            z = self.sem_out(x.transpose(1, 2)).transpose(1, 2).float()
            for i, vq in enumerate(m.quantizers[1:]):
                code = packed[:, 1 + i]
                part = vq(code.clamp(min=0))
                z = z + torch.where(code[:, None, :] >= 0, part, 0.0)
        x = z
        cpf = 1
        with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
            for si, stage in enumerate(m.stages):
                if isinstance(stage, self.mod._Patch):
                    x = stage(x)
                    cpf *= 2
                elif isinstance(stage, self.mod._MossStage):
                    x = stage.input_proj(x.transpose(1, 2))
                    pos0 = frames * cpf
                    for li, layer in enumerate(stage.layers):
                        x, kv[si][li] = _moss_layer(layer, x, pos0, kv[si][li])
                    x = stage.output_proj(x) if stage.output_proj is not None else x
                    x = x.transpose(1, 2)
                else:
                    raise ValueError(f"unsupported stage {type(stage).__name__}")
        head = self.head
        with torch.autocast(dev, enabled=False):
            h = x
            for i, block in enumerate(head.blocks):
                h, head_hist[i] = _convnext(block, h, head_hist[i])
            h = head.norm(h.transpose(1, 2))
            ys = [lin(h)[0].float() for lin in head.outs]
        return ys, (sem_hist, kv, head_hist)


# --------------------------------------------------------------------------- session

class PrefixStreamSession:
    """One request: prompt -> row-driven LM -> prefix decoder -> PCM fragments.

    ``decoder_factory(hop, n_codebooks, prefill, context_codes, settings, codebooks, first_only)``
    lets tests inject a fake decoder; the default builds a ``PrefixDecoder``
    over ``HFISTFTStream``.
    """

    def __init__(self, model, cond, twin=None, *, cfg_scale: float = 1.0,
                 sampling=None, seed: int = 0, max_new_frames: int | None = None,
                 prefill_rows=None, context_codes=None,
                 settings: StreamSettings | None = None,
                 codebooks: int | None = None, first_only: bool = False,
                 decoder_factory=None, params: dict | None = None):
        self.model = model
        self.cond, self.twin, self.cfg_scale = cond, twin, cfg_scale
        self.sampling = sampling or make_sampling(model, params)
        self.seed = int(seed)
        c = model.config.lm
        prompt_len = len(cond.rows) + (0 if twin is None else len(twin.rows))
        self.max_new_frames = int(max_new_frames if max_new_frames is not None
                                  else min(c["max_seqlen"], c["max_seqlen"] - prompt_len))
        self.prefill_rows = prefill_rows
        self.context_codes = context_codes
        self.settings = settings or StreamSettings()
        self.codebooks = codebooks
        self.first_only = first_only
        self.decoder_factory = decoder_factory
        self._decoder = None
        self.rows_seen = 0
        self.fragments = 0
        self.finished = False
        self.fragment_times: list[dict] = []

    # -- decoder ------------------------------------------------------------
    def _make_decoder(self):
        if self.decoder_factory is not None:
            return self.decoder_factory()
        hop = int(self.model.config.codec["hop"])
        return PrefixDecoder(
            HFISTFTStream(self.model.codec),
            n_codebooks=int(self.model.config.lm["n_codebooks"]),
            audio_pad_id=int(self.model.config.lm["audio_pad_id"]),
            hop=hop,
            prefill=0 if self.prefill_rows is None else len(self.prefill_rows),
            context_codes=self.context_codes,
            settings=self.settings,
            codebooks=self.codebooks,
            first_only=self.first_only,
        )

    def run(self, rows_iter=None):
        """Generator of (pcm float32, meta) fragments; ``finished`` after the flush."""
        if self._decoder is None:
            self._decoder = self._make_decoder()
        dec = self._decoder
        buffer: list = []
        if self.prefill_rows is not None:
            for row in self.prefill_rows:
                buffer.append([int(v) for v in row[:self.model.config.lm["n_codebooks"]].tolist()])
        eos: int | None = None
        source = rows_iter if rows_iter is not None else generate_rows_iter(
            self.model, self.cond, self.twin, cfg_scale=self.cfg_scale,
            sampling=self.sampling, seed=self.seed,
            max_new_frames=self.max_new_frames)
        for row, eos_frame, finished in source:
            self.rows_seen += 1
            head = row[:self.model.config.lm["n_codebooks"]]
            codes = [int(v) for v in (head.tolist() if hasattr(head, "tolist") else head)]
            buffer.append(codes)
            candidates = []
            if eos_frame is not None:
                # eos_frame is aligned in generated rows; the buffer also
                # holds the silence prefill rows (as StreamDecoder does).
                candidates.append(max(0, int(eos_frame)) + (len(buffer) - self.rows_seen))
            cols = [i for i, tok in enumerate(codes)
                    if tok == int(self.model.config.lm["eoa_id"])]
            if cols:
                candidates.append(max(0, len(buffer) - 1 - max(cols)))
            if candidates:
                observed = min(candidates)
                eos = observed if eos is None else min(eos, observed)
            tgt = len(buffer) - (self.model.config.lm["n_codebooks"] - 1)
            target = tgt if eos is None else min(tgt, eos)
            t_row = time.perf_counter()
            if finished:
                pcm = dec.finish(buffer, target)
            else:
                pcm = dec.step(buffer, target, eos)
            if pcm.size:
                self.fragments += 1
                self.fragment_times.append({"t_row": t_row,
                                            "t_pcm": time.perf_counter(),
                                            "samples": int(len(pcm)),
                                            "row": self.rows_seen,
                                            "eos": eos})
                yield pcm, {"row": self.rows_seen, "finished": bool(finished),
                            "eos": eos, "frames": self.frames_emitted(dec)}
            if finished:
                self.finished = True
                return

    @staticmethod
    def frames_emitted(dec) -> int:
        return int(getattr(dec, "emitted", 0))

    def close(self) -> None:
        """Release the decoder state (the experiment can be fully torn down)."""
        dec, self._decoder = self._decoder, None
        self.decoder_factory = None
        if dec is not None and hasattr(dec, "close"):
            dec.close()


def stream_settings(chunk: int = 15, first_chunk: int = 1, hold_back: int = 0,
                    context: int = 450) -> StreamSettings:
    return StreamSettings(chunk=int(chunk), first_chunk=int(first_chunk),
                          hold_back=int(hold_back), context=int(context))
