import logging
import re
import subprocess
import unicodedata
from pathlib import Path
import numpy as np

log = logging.getLogger("anime_x3")

SAMPLE_RATE = 8000          # 8 kHz mono: suficiente para música y ultrarrápido
UMBRAL_CORRELACION = 0.33   # Coincidencia mínima (0.0 a 1.0) para dar por válido el match
VENTANA_BUSQUEDA_OP = 480   # Busca el OP dentro de los primeros 8 minutos (480 s)
VENTANA_BUSQUEDA_ED = 480   # Busca el ED dentro de los últimos 8 minutos (480 s)


def _slug_anime(nombre: str) -> str:
    """Normaliza el nombre del anime para usarlo como nombre de carpeta."""
    t = unicodedata.normalize("NFKD", str(nombre))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_") or "desconocido"


def _extraer_pcm(
    ffmpeg_bin: str,
    src: Path,
    start: float | None = None,
    duration: float | None = None,
) -> np.ndarray | None:
    """Extrae audio mono a 8 kHz como array float32 normalizado."""
    cmd = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if start is not None and start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(src)]
    if duration is not None and duration > 0:
        cmd += ["-t", f"{duration:.3f}"]
    cmd += [
        "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
        "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1",
    ]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not r.stdout:
        return None
    arr = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32)
    if arr.size == 0:
        return None
    std = float(np.std(arr))
    return (arr - float(np.mean(arr))) / std if std > 1e-6 else None


def _buscar_segmento_fft(
    audio_largo: np.ndarray,
    audio_ref: np.ndarray,
    offset_inicio_seg: float = 0.0,
    pad_inicio_seg: float = 0.0,
) -> tuple[float | None, float | None, float]:
    """
    Busca `audio_ref` dentro de `audio_largo` mediante correlación cruzada en frecuencia (FFT).
    `pad_inicio_seg` permite detectar OPs que arrancan en 0.0 s incluso si el archivo
    tiene 1-3 s recortados al inicio respecto a la referencia.
    Devuelve (inicio_seg, fin_seg, best_score). Si `best_score < UMBRAL_CORRELACION`,
    inicio_seg y fin_seg son None pero se conserva el puntaje real obtenido.
    """
    n_largo = audio_largo.size
    n_ref = audio_ref.size
    if n_largo < n_ref or n_ref < SAMPLE_RATE * 10:
        return None, None, 0.0

    # Downsampling x4 adicional (2 kHz) para búsqueda ultrarrápida (~0.2 s)
    factor = 4
    sr_eff = SAMPLE_RATE // factor
    pad_samples = int(round(pad_inicio_seg * sr_eff))

    x = audio_largo[::factor]
    if pad_samples > 0:
        x = np.concatenate((np.zeros(pad_samples, dtype=np.float32), x))
    y = audio_ref[::factor]

    nx, ny = x.size, y.size
    if nx < ny:
        return None, None, 0.0

    n_fft = 1 << int(np.ceil(np.log2(nx + ny - 1)))
    corr = np.fft.irfft(np.fft.rfft(x, n_fft) * np.conj(np.fft.rfft(y, n_fft)), n_fft)
    valid_len = nx - ny + 1
    corr_valid = corr[:valid_len]

    # Energía móvil de x para normalizar la correlación entre -1 y 1
    cumsum_sq = np.concatenate(([0.0], np.cumsum(x * x, dtype=np.float64)))
    win_energy = cumsum_sq[ny : ny + valid_len] - cumsum_sq[:valid_len]
    ref_energy = float(np.sum(y * y, dtype=np.float64))
    denom = np.sqrt(np.maximum(win_energy * ref_energy, 1e-12))

    scores = corr_valid / denom
    best_idx = int(np.argmax(scores))
    best_score = round(float(scores[best_idx]), 3)

    if best_score < UMBRAL_CORRELACION:
        return None, None, best_score

    desplazamiento = (best_idx - pad_samples) / sr_eff
    duracion_ref = n_ref / SAMPLE_RATE
    inicio = max(0.0, offset_inicio_seg + desplazamiento)
    fin = max(inicio, offset_inicio_seg + desplazamiento + duracion_ref)
    return (round(inicio, 2), round(fin, 2), best_score)


def guardar_referencia_aped(
    ffmpeg_bin: str,
    video_original: Path,
    refs_dir: Path,
    nombre_anime: str,
    op: tuple[float, float] | list[float] | None,
    ed: tuple[float, float] | list[float] | None,
) -> bool:
    """
    Guarda en `refs_dir/<anime>/` los archivos `op_ref.wav` y `ed_ref.wav`
    a partir del video original cuando el corte ha sido validado.
    """
    carpeta = refs_dir / _slug_anime(nombre_anime)
    carpeta.mkdir(parents=True, exist_ok=True)
    guardado = False

    for tipo, rango in (("op", op), ("ed", ed)):
        if not rango or len(rango) < 2:
            continue
        s, e = float(rango[0]), float(rango[1])
        dur = e - s
        if dur <= 10:
            continue
        destino = carpeta / f"{tipo}_ref.wav"
        cmd = [
            ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-ss", f"{s:.3f}", "-i", str(video_original), "-t", f"{dur:.3f}",
            "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
            "-acodec", "pcm_s16le", str(destino),
        ]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode == 0 and destino.is_file():
            guardado = True
            log.info("  💾 Referencia %s guardada para '%s' (%.1f s).", tipo.upper(), nombre_anime, dur)

    return guardado


def detectar_por_referencia_audio(
    ffmpeg_bin: str,
    src: Path,
    duration: float,
    refs_dir: Path,
    nombre_anime: str,
) -> tuple[dict, dict]:
    """
    Intenta localizar OP y ED en `src` usando las referencias guardadas de `nombre_anime`.
    Devuelve (marks, scores) donde marks = {"op": [s, e]|None, "ed": [s, e]|None}.
    """
    marks = {"op": None, "ed": None}
    scores = {"op": 0.0, "ed": 0.0}
    carpeta = refs_dir / _slug_anime(nombre_anime)
    if not carpeta.is_dir():
        return marks, scores

    # 1. Buscar Opening (en los primeros 8 minutos, tolerando hasta 3 s recortados en 0.0)
    op_ref_path = carpeta / "op_ref.wav"
    if op_ref_path.is_file():
        ref_op = _extraer_pcm(ffmpeg_bin, op_ref_path)
        win_op = min(duration, VENTANA_BUSQUEDA_OP)
        seg_inicio = _extraer_pcm(ffmpeg_bin, src, start=0.0, duration=win_op)
        if ref_op is not None and seg_inicio is not None:
            s_op, e_op, sc_op = _buscar_segmento_fft(
                seg_inicio, ref_op, offset_inicio_seg=0.0, pad_inicio_seg=5.0
            )
            scores["op"] = sc_op
            if s_op is not None and e_op is not None:
                marks["op"] = [s_op, e_op]

    # 2. Buscar Ending (en los últimos 8 minutos)
    ed_ref_path = carpeta / "ed_ref.wav"
    if ed_ref_path.is_file():
        ref_ed = _extraer_pcm(ffmpeg_bin, ed_ref_path)
        offset_ed = max(0.0, duration - VENTANA_BUSQUEDA_ED)
        seg_fin = _extraer_pcm(ffmpeg_bin, src, start=offset_ed, duration=duration - offset_ed)
        if ref_ed is not None and seg_fin is not None:
            s_ed, e_ed, sc_ed = _buscar_segmento_fft(
                seg_fin, ref_ed, offset_inicio_seg=offset_ed
            )
            scores["ed"] = sc_ed
            if s_ed is not None and e_ed is not None:
                marks["ed"] = [s_ed, e_ed]

    return marks, scores