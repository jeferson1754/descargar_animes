import logging
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from recorte.api_anime import load_cache, sincronizar_referencias_validadas

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    base = Path(os.environ["CARPETA_DESCARGAS"])
    cache = load_cache(base / "anime_x3_cache.json")
    sincronizar_referencias_validadas(base, cache)