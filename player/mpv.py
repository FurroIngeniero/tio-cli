import os
import shutil
import subprocess
import sys
import time


def obtener_ruta_mpv():
    """Busca y valida la ruta de MPV según el sistema operativo actual."""
    raiz_proyecto = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

    # --- 1. ENTORNO WINDOWS ---
    if sys.platform.startswith("win"):
        ruta_bin_local = os.path.join(raiz_proyecto, "bin", "mpv.exe")
        if os.path.exists(ruta_bin_local):
            directorio = os.path.dirname(ruta_bin_local)
            os.environ["PATH"] += os.path.pathsep + directorio
            return ruta_bin_local

        return shutil.which("mpv")

    # --- 2. ENTORNO LINUX / WSL / TERMUX ---
    ruta_linux = shutil.which("mpv")
    if ruta_linux:
        return ruta_linux

    ruta_bin_nativa = os.path.join(raiz_proyecto, "bin", "mpv")
    if os.path.exists(ruta_bin_nativa) and os.access(ruta_bin_nativa, os.X_OK):
        return ruta_bin_nativa

    return None


def play(url, referer="https://jkanime.net/", max_retries=3):
    if not referer:
        referer = "https://jkanime.net/"

    mpv_path = obtener_ruta_mpv()

    if not mpv_path:
        return False

    user_agent = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )

    cmd = [
        mpv_path,
        "--force-window=immediate",
        # 1. ANTI-STALL CON REUTILIZACIÓN DE CONEXIONES HLS (Clave para Desu / m3u8)
        "--demuxer-lavf-o=http_persistent=1",
        "--demuxer-lavf-o=reconnect=1",
        "--demuxer-lavf-o=reconnect_streamed=1",
        "--demuxer-lavf-o=reconnect_delay_max=3",
        "--demuxer-lavf-o=rw_timeout=10000000",
        "--demuxer-lavf-o=err_detect=ignore_err",
        "--demuxer-lavf-o=fflags=+discardcorrupt",
        # 2. CACHÉ AMPLIA Y PRECARGA AGRESIVA
        "--cache=yes",
        "--cache-secs=120",
        "--demuxer-max-bytes=150M",
        "--demuxer-max-back-bytes=50M",
        "--demuxer-readahead-secs=60",
        "--hls-bitrate=max",
        "--framedrop=decoder",
        # 3. CABECERAS HTTP COMPLETAS (Desu / Nika / PlayMudos)
        f"--http-header-fields=Referer: {referer},Origin: https://jkanime.net",
        f"--user-agent={user_agent}",
        url,
    ]

    intentos = 0
    while intentos < max_retries:
        intentos += 1
        try:
            proceso = subprocess.run(cmd)

            if proceso.returncode == 0:
                return True
        except Exception:
            return False

        if intentos < max_retries:
            time.sleep(2)

    return False