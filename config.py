from fuentes.tioanime import buscar_videos_tioanime
from fuentes.jkanime import buscar_videos_jkanime
from fuentes.animeflv import buscar_videos_animeflv
from fuentes.monoschinos import buscar_videos_monoschinos
import os

# ============================================================
# CARPETAS
# ============================================================

DOWNLOAD_DIR = os.environ.get("DOWNLOAD_DIR", r"D:\Xampp\htdocs\descargar_animes\Descargas")

DOWNLOAD_DIR_2 = r"D:\Xampp\htdocs\descargar_animes\Descargas"

#SERVIDOR = "https://inventarioncc.infinityfreeapp.com/"
SERVIDOR = "http://localhost:8080/"

URL_ANIMES_VISTOS = f"{SERVIDOR}Anime/Emision/?faltantes=&accion=HOY"
URL_ANIMES_PENDIENTES = f"{SERVIDOR}Anime/Emision/pendientes.php"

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
