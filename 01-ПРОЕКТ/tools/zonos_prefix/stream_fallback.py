"""Self-contained fallbacks for the upstream streaming helpers.

Stage 6: used by the product's Zonos ``prefix`` mode when the upstream
``zonos3`` package is not importable (the installed HF port).

Adapted from Zyphra/ZONOS3-Mini upstream ``77a3baf``, MIT License,
Copyright (c) 2026 Zyphra, Inc.:
- ``StreamSettings`` / ``prefix_need`` / ``prefix_chunks`` / ``PrefixDecoder``
  from ``model/src/zonos3/tts/stream.py``;
- ``IstftHeadStream`` / ``ResamplerStream`` from ``model/src/zonos3/codec/stream_device.py``.

Used only when the upstream ``zonos3`` package is not importable; the
experiments prefer the upstream originals.
"""

from __future__ import annotations

import numpy as np
import torch
from dataclasses import dataclass
from torch.nn import functional as F


# ------------------------------------------------------------------ prefix decode

@dataclass(frozen=True)
class StreamSettings:
    chunk: int = 15
    first_chunk: int = 1
    hold_back: int = 0
    context: int = 450

    def __post_init__(self):
        if self.chunk < 1 or self.first_chunk < 1 or self.hold_back < 0 or self.context < self.chunk:
            raise ValueError("invalid prefix stream settings")


def prefix_need(emitted: int, prefill: int, s: StreamSettings) -> int:
    return min(s.chunk, s.first_chunk + emitted - prefill)


def prefix_chunks(prefill: int, s: StreamSettings, frames: int) -> list[int]:
    chunks, start = [prefill] if prefill else [], prefill
    while start < frames:
        chunks.append(prefix_need(start, prefill, s))
        start += chunks[-1]
    return chunks


def _undelay_window(buffer, start: int, end: int, n_codebooks: int, pad_id: int) -> torch.Tensor:
    raw_end = min(end + n_codebooks - 1, len(buffer))
    rows = torch.as_tensor(buffer[start:raw_end], dtype=torch.int64)
    out = torch.full_like(rows, pad_id)
    for j in range(n_codebooks):
        if len(rows) > j:
            out[: len(rows) - j, j] = rows[j:, j]
    return out[: end - start]


_EMPTY = np.zeros(0, dtype=np.float32)


class PrefixDecoder:
    def __init__(self, stream, *, n_codebooks, audio_pad_id, hop, prefill,
                 context_codes=None, settings=StreamSettings(), primed_samples=0,
                 codebooks=None, first_only=False):
        self.stream = stream
        self.n_codebooks, self.pad, self.hop = n_codebooks, audio_pad_id, hop
        self.codebooks = n_codebooks if codebooks is None else int(codebooks)
        if not 1 <= self.codebooks <= n_codebooks:
            raise ValueError(f"stream_codebooks must be 1..{n_codebooks}")
        self.first_only = first_only
        self.prefill = int(prefill)
        self.settings = settings
        self.context = None
        if context_codes is not None and len(context_codes):
            self.context = torch.as_tensor(np.asarray(context_codes)).to(torch.int64).reshape(-1, n_codebooks)
        ctx = 0 if self.context is None else len(self.context)
        self.ctx = ctx
        self.emitted = self.prefill
        if stream.frames and (stream.frames != self.prefill or ctx):
            raise ValueError("a primed codec stream must have decoded exactly the prefill frames, without context")
        self.produced = int(primed_samples) if stream.frames else 0
        self.skip = (ctx + self.prefill) * hop - self.produced
        self.done = False

    def ready(self, buffer, complete: int, eos: int | None = None) -> int:
        if self.codebooks >= self.n_codebooks or (self.first_only and self.emitted > self.prefill):
            return complete
        ready = len(buffer) - (self.codebooks - 1)
        if eos is not None:
            ready = min(ready, eos)
        while ready > max(complete, self.emitted) and int(buffer[ready - 1][0]) >= self.pad - 1:
            ready -= 1
        return ready

    def step(self, buffer, complete: int, eos: int | None = None) -> np.ndarray:
        decodable = self.ready(buffer, complete, eos) - self.settings.hold_back
        if decodable - self.emitted < prefix_need(self.emitted, self.prefill, self.settings):
            return _EMPTY
        return self._decode(buffer, decodable)

    def finish(self, buffer, target: int) -> np.ndarray:
        if self.done:
            raise RuntimeError("stream already finished")
        self.done = True
        parts = [self._decode(buffer, target)] if target > self.emitted else []
        tail = self.stream.flush()
        cap = max(0, (self.ctx + max(target, self.emitted)) * self.hop - self.produced)
        parts.append(self._out(tail[:cap]))
        return np.concatenate(parts).astype(np.float32, copy=False)

    def _decode(self, buffer, end: int) -> np.ndarray:
        start = 0 if self.stream.frames == 0 else self.emitted
        codes = _undelay_window(buffer, start, end, self.n_codebooks, self.pad).numpy()
        if self.codebooks < self.n_codebooks:
            codes[:, 1:][codes[:, 1:] == self.pad] = -1
        if start == 0 and self.context is not None:
            codes = np.concatenate([self.context, codes], axis=0)
        self.emitted = end
        return self._out(self.stream.decode(codes))

    def _out(self, raw) -> np.ndarray:
        raw = np.asarray(raw, dtype=np.float32)
        self.produced += len(raw)
        drop = min(len(raw), self.skip)
        self.skip -= drop
        return raw[drop:]


# ------------------------------------------------------------------ head + resampler

class IstftHeadStream:
    """Two-branch centered iSTFT (shared hop) followed by the linear FIR mixer."""

    def __init__(self, n_ffts, hop, windows, mixer, max_log_mag, device):
        self.n_ffts = [int(n) for n in n_ffts]
        self.hop = int(hop)
        self.device = torch.device(device)
        f64 = dict(dtype=torch.float64, device=self.device)
        self.windows = [torch.as_tensor(w).to(**f64) for w in windows]
        self.mixer = torch.as_tensor(mixer).to(**f64)
        if self.mixer.ndim != 2 or self.mixer.shape[0] != 2 or self.mixer.shape[1] % 2 != 1:
            raise ValueError("istft: mixer kernel must be odd")
        self.max_log_mag = float(max_log_mag)
        self.K = self.mixer.shape[1]
        self.h = (self.K - 1) // 2
        self._f64 = f64
        self.ola = [torch.zeros(0, **f64), torch.zeros(0, **f64)]
        self.env = [torch.zeros(0, **f64), torch.zeros(0, **f64)]
        self.ola_base = [0, 0]
        self.mix_in = [torch.zeros(self.h, **f64), torch.zeros(self.h, **f64)]
        self.mix_base = self.mix_next = 0
        self.frames = 0
        self.done = False
        self._env: dict = {}

    def _overlap_add(self, frames: torch.Tensor, n: int) -> torch.Tensor:
        cols = frames.shape[0]
        span = (cols - 1) * self.hop + n
        return F.fold(frames.T.unsqueeze(0), output_size=(1, span),
                      kernel_size=(1, n), stride=(1, self.hop)).reshape(span)

    def push(self, y0: torch.Tensor, y1: torch.Tensor) -> torch.Tensor:
        if self.done:
            raise RuntimeError("istft: push after flush")
        cols = None
        for i, y in enumerate((y0, y1)):
            n = self.n_ffts[i]
            bins = n // 2 + 1
            y = y.to(**self._f64)
            if y.ndim != 2 or y.shape[1] != n + 2 or (cols is not None and y.shape[0] != cols):
                raise ValueError(f"istft: branch {i} has shape {tuple(y.shape)}, expected [cols, {n + 2}]")
            cols = y.shape[0]
            if cols == 0:
                return torch.zeros(0, dtype=torch.float32, device=self.device)
            mag = torch.exp(torch.clamp(y[:, :bins], max=self.max_log_mag))
            ph = y[:, bins:]
            imag = mag * torch.sin(ph)
            imag[:, 0] = 0.0
            imag[:, -1] = 0.0
            win = self.windows[i]
            frames = torch.fft.irfft(torch.complex(mag * torch.cos(ph), imag), n, dim=-1) * win
            add = self._overlap_add(frames, n)
            env = self._env.get((i, cols))
            if env is None:
                env = self._env[(i, cols)] = self._overlap_add((win * win).expand(cols, n), n)
            span = add.shape[0]
            o = self.frames * self.hop - self.ola_base[i]
            need = o + span
            if self.ola[i].shape[0] < need:
                grow = torch.zeros(need - self.ola[i].shape[0], **self._f64)
                self.ola[i] = torch.cat([self.ola[i], grow])
                self.env[i] = torch.cat([self.env[i], grow])
            self.ola[i][o:need] += add
            self.env[i][o:need] += env
        self.frames += cols
        for i in range(2):
            self._finalize(i, self.frames * self.hop)
        return self._mix_emit()

    def flush(self) -> torch.Tensor:
        if self.done or self.frames == 0:
            return torch.zeros(0, dtype=torch.float32, device=self.device)
        self.done = True
        L = self.frames * self.hop
        for i in range(2):
            self._finalize(i, self.ola_base[i] + self.ola[i].shape[0])
            keep = self.h + L - self.mix_base
            m = self.mix_in[i]
            m = m[:keep] if m.shape[0] >= keep else torch.cat([m, torch.zeros(keep - m.shape[0], **self._f64)])
            self.mix_in[i] = torch.cat([m, torch.zeros(self.h, **self._f64)])
        return self._mix_emit()

    def _finalize(self, i, pf):
        n = pf - self.ola_base[i]
        if n <= 0:
            return
        skip = min(n, max(0, self.n_ffts[i] // 2 - self.ola_base[i]))
        self.mix_in[i] = torch.cat([self.mix_in[i], self.ola[i][skip:n] / self.env[i][skip:n]])
        self.ola[i] = self.ola[i][n:]
        self.env[i] = self.env[i][n:]
        self.ola_base[i] = pf

    def _mix_emit(self) -> torch.Tensor:
        K = self.K
        m1 = min(m.shape[0] for m in self.mix_in) + self.mix_base - K + 1
        if m1 <= self.mix_next:
            return torch.zeros(0, dtype=torch.float32, device=self.device)
        take = m1 - self.mix_base + K - 1
        x = torch.stack([m[:take] for m in self.mix_in]).unsqueeze(0)
        y = F.conv1d(x, self.mixer.unsqueeze(0)).reshape(-1)
        drop = m1 - self.mix_base
        self.mix_in = [m[drop:] for m in self.mix_in]
        self.mix_base = self.mix_next = m1
        return y.to(torch.float32)


class ResamplerStream:
    """Streaming torchaudio sinc resampler."""

    def __init__(self, kernel, orig, new, width, device):
        self.orig, self.new, self.width = int(orig), int(new), int(width)
        self.kl = 2 * self.width + self.orig
        self.device = torch.device(device)
        self._f64 = dict(dtype=torch.float64, device=self.device)
        self.kernel = torch.as_tensor(kernel).to(**self._f64)
        if tuple(self.kernel.shape) != (self.new, self.kl):
            raise ValueError(f"resampler: kernel shape {tuple(self.kernel.shape)}, expected {(self.new, self.kl)}")
        self._weight = self.kernel.unsqueeze(1)
        self.buf = torch.zeros(0, **self._f64)
        self.base = 0
        self.n_in = 0
        self.next_block = 0

    def push(self, x: torch.Tensor) -> torch.Tensor:
        x = x.to(**self._f64).reshape(-1)
        self.buf = torch.cat([self.buf, x])
        self.n_in += x.shape[0]
        return self._run(False)

    def flush(self) -> torch.Tensor:
        return self._run(True)

    def _run(self, flush):
        O, N, W, KL = self.orig, self.new, self.width, self.kl
        if flush:
            total = -(-N * self.n_in // O)
            end = -(-total // N)
        else:
            reach = self.n_in + W - KL
            end = reach // O + 1 if reach >= 0 else 0
        out = torch.zeros(0, dtype=torch.float32, device=self.device)
        if end > self.next_block:
            lo = self.next_block * O - W
            hi = (end - 1) * O - W + KL
            a, b = max(lo, 0), min(hi, self.n_in)
            if b > a:
                seg = F.pad(self.buf[a - self.base:b - self.base], (a - lo, hi - b))
            else:
                seg = torch.zeros(hi - lo, **self._f64)
            y = F.conv1d(seg.view(1, 1, -1), self._weight, stride=O)[0].T.reshape(-1)
            if flush:
                y = y[: total - self.next_block * N]
            out = y.to(torch.float32)
            self.next_block = end
        keep_from = min(self.n_in, max(0, self.next_block * O - W))
        if keep_from > self.base:
            self.buf = self.buf[keep_from - self.base:]
            self.base = keep_from
        return out
