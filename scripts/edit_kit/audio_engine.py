"""Edit-Kit frame-synced SFX synthesis, license-free music bed, and -14 LUFS sidechain audio mixer."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from agency_core import write_json_atomic
from flow_only_policy import assert_flow_only_operation
from video_editor.precision_edit import find_ffmpeg_binary

SR = 48000

CHORD_BANKS: dict[str, list[list[int]]] = {
    "warm": [[48, 55, 59, 64], [45, 52, 55, 60], [41, 48, 52, 57], [43, 50, 55, 59]],
    "tech": [[45, 52, 55, 60], [41, 48, 52, 57], [43, 50, 55, 59], [40, 47, 52, 55]],
    "calm": [[50, 57, 61, 66], [47, 54, 57, 62], [43, 50, 54, 59], [45, 52, 57, 61]],
}


def _env_exp(n: int, tau: float) -> np.ndarray:
    return np.exp(-np.arange(n) / (tau * SR))


def _bandnoise(n: int, lo: float, hi: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    spec = np.fft.rfft(rng.standard_normal(n))
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    spec[(freqs < lo) | (freqs > hi)] = 0
    x = np.fft.irfft(spec, n)
    return x / (np.max(np.abs(x)) + 1e-9)


def _sweep_noise(n: int, f0: float, f1: float, seed: int) -> np.ndarray:
    out = np.zeros(n)
    bands = np.geomspace(f0, f1, 12)
    seg = np.linspace(0.0, 1.0, n)
    for idx, fc in enumerate(bands):
        b = _bandnoise(n, fc * 0.7, fc * 1.4, seed + idx)
        w = np.exp(-((seg - idx / 11.0) ** 2) / 0.02)
        out += b * w
    return out


def _sfx_pop(v: int) -> np.ndarray:
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    f = (520 + 60 * v) * np.exp(-t * 30) + 180
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env_exp(n, 0.035)
    s[:200] += _bandnoise(200, 2000, 8000, v) * 0.3
    return s


def _sfx_click(v: int) -> np.ndarray:
    n = int(0.06 * SR)
    t = np.arange(n) / SR
    s = _bandnoise(n, 2500 + 300 * v, 7000, 10 + v) * _env_exp(n, 0.006)
    s += 0.5 * np.sin(2 * np.pi * (1700 + 120 * v) * t) * _env_exp(n, 0.012)
    return s


def _sfx_whoosh(v: int, length: float = 0.42, peak: float = 0.32) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    s = _sweep_noise(n, 300 + 50 * v, 4000, 20 + v)
    e = np.where(t < peak, (t / peak) ** 2.2, np.exp(-(t - peak) / 0.04))
    return s * e


def _sfx_swipe(v: int) -> np.ndarray:
    return _sfx_whoosh(v, length=0.24, peak=0.16)


def _sfx_hit(v: int) -> np.ndarray:
    n = int(0.5 * SR)
    t = np.arange(n) / SR
    f = 95 * np.exp(-t * 6) + 45
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env_exp(n, 0.16)
    s += _bandnoise(n, 1500, 9000, 30 + v) * _env_exp(n, 0.02) * 0.35
    return s


def _sfx_shimmer(v: int) -> np.ndarray:
    n = int(0.7 * SR)
    t = np.arange(n) / SR
    s = np.zeros(n)
    for k, f in enumerate([2093, 2637, 3136, 4186]):
        s += np.sin(2 * np.pi * (f + 7 * v) * t + k) * _env_exp(n, 0.25) * (1 + 0.4 * np.sin(2 * np.pi * (9 + k) * t))
    ramp = int(0.004 * SR)
    s[:ramp] *= np.linspace(0.0, 1.0, ramp)
    return s


SFX_GENERATORS = {
    "pop": _sfx_pop,
    "click": _sfx_click,
    "whoosh": _sfx_whoosh,
    "swipe": _sfx_swipe,
    "hit": _sfx_hit,
    "shimmer": _sfx_shimmer,
}


def _transient_index(x: np.ndarray) -> int:
    k = max(1, int(0.002 * SR))
    env = np.convolve(np.abs(x), np.ones(k) / k, mode="same")
    return int(np.argmax(env))


def _norm_peak(x: np.ndarray, dbfs: float) -> np.ndarray:
    return x / (np.max(np.abs(x)) + 1e-9) * (10.0 ** (dbfs / 20.0))


def _write_wav_mono(path: Path, samples: np.ndarray) -> None:
    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def generate_sfx_and_music(
    cues: list[dict[str, Any]],
    duration_sec: float,
    out_dir: str | Path,
    *,
    bpm: float = 96.0,
    mood: str = "warm",
    sfx_db: float = -17.0,
) -> dict[str, Any]:
    """Legacy local audio synthesis is disabled; generate music/SFX inside Google Flow."""
    assert_flow_only_operation("generate_sfx", destination="local_harness", tool="numpy_audio_synth")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    n_total = max(SR, int(round(duration_sec * SR)))
    sfx = np.zeros(n_total)
    counts: dict[str, int] = {}
    placed_cues: list[dict[str, Any]] = []

    for c in cues:
        kind = str(c.get("cue", "pop")).lower()
        if kind not in SFX_GENERATORS:
            kind = "pop"
        t_target = float(c.get("t", 0.0))
        v = counts.get(kind, 0) % 3
        counts[kind] = counts.get(kind, 0) + 1
        sig = _norm_peak(SFX_GENERATORS[kind](v), sfx_db)
        off = _transient_index(sig)
        start = int(round(t_target * SR)) - off
        a, b = max(start, 0), min(start + len(sig), n_total)
        if b > a:
            sfx[a:b] += sig[a - start : b - start]
        placed_cues.append({
            "t_target": t_target,
            "cue": kind,
            "t_transient": round((start + off) / SR, 4),
            "offset_ms": round((((start + off) / SR) - t_target) * 1000.0, 2),
        })

    # License-free soft chord pad + subtle pluck music bed
    chords = CHORD_BANKS.get(mood, CHORD_BANKS["warm"])
    mus = np.zeros(n_total)
    beat = 60.0 / max(40.0, bpm)
    bar = 4.0 * beat
    for i in range(int(duration_sec / bar) + 2):
        ch = chords[i % 4]
        a = int(i * bar * SR)
        b = min(int((i + 1) * bar * SR) + int(0.4 * SR), n_total)
        if a >= n_total:
            break
        lt = np.arange(b - a) / SR
        pad = np.zeros(b - a)
        for m in ch:
            f = 440.0 * (2.0 ** ((m - 69) / 12.0))
            pad += np.sin(2 * np.pi * f * lt) + 0.15 * np.sin(2 * np.pi * 2 * f * lt)
        env = np.minimum(lt / 0.35, 1.0) * np.exp(-np.maximum(lt - (bar - 0.3), 0.0) / 0.25)
        mus[a:b] += (pad / max(1, len(ch))) * env * 0.28
        for k in range(4):
            pa = a + int((k * beat) * SR)
            pb = min(pa + int(0.45 * SR), n_total)
            if pa >= n_total:
                break
            plt = np.arange(pb - pa) / SR
            mf = 440.0 * (2.0 ** ((ch[(i + k) % len(ch)] + 12 - 69) / 12.0))
            mus[pa:pb] += np.sin(2 * np.pi * mf * plt) * np.exp(-plt / 0.12) * 0.10

    fade_n = min(int(0.5 * SR), n_total // 4)
    if fade_n > 0:
        mus[:fade_n] *= np.linspace(0.0, 1.0, fade_n)
        mus[-fade_n:] *= np.linspace(1.0, 0.0, fade_n)
    mus = _norm_peak(mus, -20.0)

    sfx_path = out / "sfx.wav"
    music_path = out / "music_raw.wav"
    _write_wav_mono(sfx_path, sfx)
    _write_wav_mono(music_path, mus)
    cues_report = write_json_atomic(out / "cues-sync-report.json", {"cues": placed_cues, "sfx_db": sfx_db, "bpm": bpm, "mood": mood})

    return {
        "sfx_path": str(sfx_path.resolve()),
        "music_path": str(music_path.resolve()),
        "cues_report_path": str(cues_report.resolve()),
        "cue_count": len(placed_cues),
        "duration_sec": duration_sec,
        "license": "Code-generated (CC0 / zero licensing risk)",
    }


def mix_audio_tracks(
    out_wav: str | Path,
    duration_sec: float,
    *,
    voice_path: str | Path | None = None,
    sfx_path: str | Path | None = None,
    music_path: str | Path | None = None,
    voice_lufs: float = -14.0,
    music_under_db: float = 24.0,
    clean_voice: bool = True,
    voice_start_sec: float = 0.0,
) -> dict[str, Any]:
    """Legacy FFmpeg mixing is disabled; mix/master the soundtrack inside Google Flow."""
    assert_flow_only_operation("mix_audio", destination="local_harness", tool="ffmpeg")
    out = Path(out_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = find_ffmpeg_binary("ffmpeg")

    plan = {
        "out_wav": str(out.resolve()),
        "duration_sec": duration_sec,
        "voice_lufs": voice_lufs,
        "music_under_db": music_under_db,
        "clean_voice": clean_voice,
        "voice_path": str(voice_path) if voice_path else None,
        "sfx_path": str(sfx_path) if sfx_path else None,
        "music_path": str(music_path) if music_path else None,
    }

    if not ffmpeg_bin:
        plan_path = write_json_atomic(out.with_suffix(".mix-plan.json"), {**plan, "executed": False, "reason": "ffmpeg not found"})
        return {"executed": False, "ffmpeg_available": False, "mix_plan_path": str(plan_path.resolve())}

    def _run_ff(args: list[str]) -> str:
        return subprocess.run(
            [ffmpeg_bin, "-hide_banner", *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        ).stderr

    def _loudnorm(src: Path, dst: Path, target_i: float, tp: float) -> None:
        raw = _run_ff(["-i", str(src), "-af", f"loudnorm=I={target_i}:TP={tp}:LRA=11:print_format=json", "-f", "null", "-"])
        if "{" in raw and "}" in raw:
            d = json.loads(raw[raw.rindex("{") : raw.rindex("}") + 1])
            af = (
                f"loudnorm=I={target_i}:TP={tp}:LRA=11:measured_I={d['input_i']}:measured_TP={d['input_tp']}:"
                f"measured_LRA={d['input_lra']}:measured_thresh={d['input_thresh']}:offset={d['target_offset']}:linear=true"
            )
        else:
            af = f"loudnorm=I={target_i}:TP={tp}:LRA=11"
        _run_ff(["-loglevel", "error", "-y", "-i", str(src), "-af", af, "-ar", "48000", "-ac", "1", str(dst)])

    tmp = Path(tempfile.mkdtemp(prefix="ek_mix_"))
    inputs: list[Path] = []
    fade = f"afade=t=out:st={max(duration_sec - 0.25, 0.0)}:d=0.25"

    if voice_path and Path(voice_path).exists():
        chain = "highpass=f=80,afftdn=nf=-28,deesser=i=0.3,acompressor=threshold=-20dB:ratio=3:attack=8:release=120:makeup=2," if clean_voice else ""
        v0 = tmp / "v0.wav"
        v_norm = tmp / "voice.wav"
        _run_ff([
            "-loglevel", "error", "-y", "-ss", str(voice_start_sec), "-i", str(voice_path),
            "-t", str(duration_sec), "-vn", "-ac", "1", "-ar", "48000",
            "-af", f"{chain}apad=whole_dur={duration_sec},atrim=0:{duration_sec},{fade}",
            str(v0),
        ])
        _loudnorm(v0, v_norm, voice_lufs, -1.5)
        inputs.append(v_norm)

    if music_path and Path(music_path).exists():
        m_target = voice_lufs - music_under_db if (voice_path and Path(voice_path).exists()) else -20.0
        m_norm = tmp / "music.wav"
        _loudnorm(Path(music_path), m_norm, m_target, -9.0)
        inputs.append(m_norm)

    if sfx_path and Path(sfx_path).exists():
        inputs.append(Path(sfx_path))

    if not inputs:
        raise ValueError("mix_audio_tracks requires at least one existing audio input (voice, music, or sfx).")

    cmd: list[str] = ["-loglevel", "error", "-y"]
    for p in inputs:
        cmd.extend(["-i", str(p)])

    graph: list[str] = []
    has_v = bool(voice_path and Path(voice_path).exists())
    has_m = bool(music_path and Path(music_path).exists())
    if has_v and has_m:
        graph.append("[0:a]asplit=2[v][vsc]")
        graph.append("[1:a][vsc]sidechaincompress=threshold=0.03:ratio=3:attack=40:release=400[m]")
        labels = ["[v]", "[m]"]
        if len(inputs) == 3:
            labels.append("[2:a]")
    else:
        labels = [f"[{i}:a]" for i in range(len(inputs))]
    graph.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,atrim=0:{duration_sec},alimiter=limit=0.89:level=false[out]")
    _run_ff([*cmd, "-filter_complex", ";".join(graph), "-map", "[out]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out)])

    lufs_meas = None
    peak_meas = None
    if out.exists():
        ebur = _run_ff(["-i", str(out), "-af", "ebur128=peak=true", "-f", "null", "-"])
        if "Summary" in ebur:
            summary = ebur[ebur.rindex("Summary") :]
            mi = re.search(r"I:\s+(-?[\d.]+)\s+LUFS", summary)
            mp = re.search(r"Peak:\s+(-?[\d.]+)", summary)
            lufs_meas = float(mi.group(1)) if mi else None
            peak_meas = float(mp.group(1)) if mp else None

    return {
        "executed": out.exists(),
        "ffmpeg_available": True,
        "out_wav": str(out.resolve()),
        "measured_lufs": lufs_meas,
        "measured_peak_dbfs": peak_meas,
        **plan,
    }
