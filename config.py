from fuentes.tioanime import buscar_videos_tioanime
from fuentes.jkanime import buscar_videos_jkanime
from fuentes.animeflv import buscar_videos_animeflv
from fuentes.monoschinos import buscar_videos_monoschinos
import os

# ============================================================
# CARPETAS
# ============================================================

DOWNLOAD_DIR = os.environ.get("DOWNLOAD_DIR", "/app/descargas")

DOWNLOAD_DIR_2 = r"C:\Users\jvargas\Phyton\Descargar_Animes\descargas"

#SERVIDOR = "https://inventarioncc.infinityfreeapp.com/"
SERVIDOR = "http://localhost/"

URL_ANIMES_VISTOS = f"{SERVIDOR}Anime/Emision/?faltantes=&accion=HOY"

# ============================================================
# FUENTES DE ANIME
# ============================================================

FUENTES_ANIME = [
    {
        "nombre": "TioAnime",
        "url": "https://tioanime.com/",
        "activa": True,
        "buscar": buscar_videos_tioanime
    },
    {
        "nombre": "AnimeFLV",
        "url": "https://www.animeflv.one",
        "activa": True,
        "buscar": buscar_videos_animeflv
    },
    {
        "nombre": "MonosChinos",
        "url": "https://monoschinos.st/",
        "activa": True,
        "buscar": buscar_videos_monoschinos
    },
    {
        "nombre": "Jkanime",
        "url": "https://jkanime.net/",
        "activa": True,
        "buscar": buscar_videos_jkanime
    }
]


# ============================================================
# DESCARGAS
# ============================================================

MAX_INTENTOS = 3

TIMEOUT_DESCARGA = 900
