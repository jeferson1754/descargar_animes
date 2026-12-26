# animes/buscador.py
import time
import re
import logging
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
from utilidades.navegador import configurar_navegador
from animes.comparador import tomar_captura_express
from animes.coincidencia import validar_coincidencia_anime
from notificaciones_telegram import enviar_mensaje_telegram

def extraer_nombres_anime(url, download_dir, max_reintentos=3, retornar_none_si_error=False):
    """Extrae únicamente los animes que tienen episodios pendientes

    detectando la clase 'episode-badge episode-pending'.

    Implementa hasta 'max_reintentos' en caso de fallos de red o del navegador.
    Si ``retornar_none_si_error`` es True, devuelve None cuando falla la carga
    de la página (distinguiéndolo de una tabla cargada con 0 pendientes).
    """
    for intento in range(1, max_reintentos + 1):
        driver = None
        try:
            logging.info(
                f"🔄 Intentando extraer animes (Intento {intento}/{max_reintentos})..."
            )
            driver = configurar_navegador(download_dir)

            if driver is None:
                logging.error(
                    f"❌ No se pudo iniciar el navegador en el intento {intento}."
                )
                if intento < max_reintentos:
                    time.sleep(3)
                continue

            driver.get(url)

            # 1. Esperar a que la tabla o el cuerpo cargue
            try:
                WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located(
                        (By.CSS_SELECTOR, "#animeTable tbody")
                    )
                )
            except TimeoutException:
                logging.warning(
                    f"⚠️ No se encontró la tabla o la página demoró en cargar (Intento {intento}/{max_reintentos})."
                )
                if intento < max_reintentos:
                    time.sleep(3)
                    continue
                else:
                    # CORRECCIÓN: En el último intento salimos del try para ejecutar el envío de Telegram
                    break

            tomar_captura_express(
                url=url,
                nombre_fuente="Servidor de Animes",
                nombre_anime="Todos",
                episodio="0",
            )

            # 2. BÚSQUEDA FILTRADA: Selecciona solo filas (tr) con etiqueta 'episode-pending'
            selector_pendientes = (
                "#animeTable tbody tr:has(.episode-badge.episode-pending)"
            )
            filas_pendientes = driver.find_elements(
                By.CSS_SELECTOR, selector_pendientes
            )

            # Respaldo: Si el navegador no soporta :has(), usamos filtro iterativo
            if not filas_pendientes:
                todas_las_filas = driver.find_elements(
                    By.CSS_SELECTOR, "#animeTable tbody tr"
                )
                filas_pendientes = [
                    f
                    for f in todas_las_filas
                    if len(
                        f.find_elements(
                            By.CSS_SELECTOR, ".episode-badge.episode-pending"
                        )
                    )
                    > 0
                ]

            animes = []

            for fila in filas_pendientes:
                try:
                    # NOMBRE DEL ANIME Y LINK (compatible con texto plano y con <a>)
                    elemento_nombre = fila.find_element(
                        By.CSS_SELECTOR, "td.fw-500"
                    )
                    enlaces = elemento_nombre.find_elements(By.TAG_NAME, "a")
                    if enlaces:
                        nombre = enlaces[0].text.strip()
                        link = enlaces[0].get_attribute("href") or ""
                    else:
                        nombre = driver.execute_script(
                            "return arguments[0].childNodes[0].textContent.trim();",
                            elemento_nombre,
                        )
                        link = ""

                    if not nombre:
                        continue

                    # PROGRESO (Ejemplo: 7/12)
                    progreso_elemento = fila.find_element(
                        By.CSS_SELECTOR, ".progress-cell span.small"
                    )
                    texto_progreso = progreso_elemento.text.strip()

                    match_progreso = re.search(
                        r"(\d+)\s*/\s*(\d+)", texto_progreso
                    )
                    if not match_progreso:
                        continue

                    episodio_actual = int(match_progreso.group(1))
                    episodios_totales = int(match_progreso.group(2))

                    # EPISODIOS PENDIENTES
                    estado_elemento = fila.find_element(
                        By.CSS_SELECTOR, ".episode-badge.episode-pending"
                    )
                    match_pendientes = re.search(
                        r"(\d+)", estado_elemento.text.strip()
                    )

                    pendientes = (
                        int(match_pendientes.group(1))
                        if match_pendientes
                        else 1
                    )
                    episodio_buscado = episodio_actual + 1

                    # ORIGEN / TIPO (Emision, Ciclo o Pelicula)
                    origen = (fila.get_attribute("data-origen") or "").strip() or "Emision"

                    # Respaldo: si el nombre o el link indican película, clasificar como Pelicula
                    if re.search(r"\b(movie|pelicula|película)\b", f"{nombre} {link}", re.IGNORECASE):
                        origen = "Pelicula"

                    anime = {
                        "nombre": nombre,
                        "link": link,
                        "origen": origen,
                        "episodio_actual": episodio_actual,
                        "episodios_totales": episodios_totales,
                        "pendientes": pendientes,
                        "episodio_buscado": episodio_buscado,
                    }

                    animes.append(anime)

                except Exception as e:
                    logging.error(
                        f"⚠️ Error procesando fila con pendiente: {e}"
                    )

            # Éxito: retornamos los animes encontrados
            return animes

        except Exception as e:
            logging.error(
                f"❌ Error inesperado durante la extracción (Intento {intento}): {e}"
            )
            if intento < max_reintentos:
                time.sleep(3)

        finally:
            if driver:
                try:
                    driver.quit()
                except Exception:
                    pass

    # ============================================================
    # NOTIFICACIÓN POR TELEGRAM TRAS FALLAR TODOS LOS REINTENTOS
    # ============================================================
    logging.error(
        f"❌ Se agotaron los {max_reintentos} intentos para extraer los animes."
    )

    mensaje_error = (
        "⚠️ <b>Alerta de Automatización: Extracción Fallida</b>\n\n"
        "<b>Origen:</b> Servidor de Animes\n"
        "<b>Causa:</b> La tabla de episodios (<code>#animeTable</code>) no cargó a tiempo o la página estuvo inaccesible.\n"
        f"<b>Reintentos ejecutados:</b> {max_reintentos}/{max_reintentos}\n\n"
    )

    try:
        enviar_mensaje_telegram(mensaje_error)
    except Exception as e:
        logging.error(
            f"❌ Error al enviar notificación de fallo a Telegram: {e}"
        )

    return None if retornar_none_si_error else []


def _driver_vivo(driver):
    """True si el navegador sigue respondiendo (una fuente pudo haberlo cerrado)."""
    if driver is None:
        return False
    try:
        _ = driver.current_url
        return True
    except Exception:
        return False


def buscar_en_fuentes(animes, fuentes, excluir_fuente=None, download_dir=None):
    """
    Busca cada anime en las fuentes disponibles.
    Prueba las fuentes en orden hasta encontrar el episodio solicitado.
    Permite omitir fuentes mediante el parámetro 'excluir_fuente'.
    """
    # Normalizar fuentes a excluir en una lista en minúsculas
    if excluir_fuente is None:
        fuentes_excluidas = []
    elif isinstance(excluir_fuente, str):
        fuentes_excluidas = [excluir_fuente.strip().lower()]
    elif isinstance(excluir_fuente, list):
        fuentes_excluidas = [str(f).strip().lower() for f in excluir_fuente]
    else:
        fuentes_excluidas = []

    resultados = []

    for anime in animes:
        driver_capitulos = configurar_navegador(download_dir)

        nombre = anime.get("nombre")
        episodio_buscado = anime.get("episodio_buscado")
        link_directo = str(anime.get("link", "")).strip()
        origen = str(anime.get("origen", "")).strip() or "Emision"

        logging.info("\n" + "=" * 60)
        logging.info(f"🔎 Buscando: {nombre} [{origen}]")
        logging.info(f"🎯 Episodio: {episodio_buscado}")
        logging.info("=" * 60)

        encontrado = False

        for fuente in fuentes:
            nombre_fuente = fuente["nombre"]

            # 1. Validar si la fuente está activa
            if not fuente.get("activa", True):
                continue

            # 2. Validar si la fuente debe ser excluida
            if nombre_fuente.strip().lower() in fuentes_excluidas:
                logging.info(f"⏭️ Omitiendo fuente excluida: {nombre_fuente}")
                continue

            url_fuente = fuente["url"]
            funcion_busqueda = fuente["buscar"]

            logging.info(f"🌐 Probando fuente: {nombre_fuente}")

            # Si una fuente anterior cerró/rompió el navegador, abrir uno nuevo
            if not _driver_vivo(driver_capitulos):
                logging.warning("⚠️ El navegador de búsqueda dejó de responder. Abriendo uno nuevo...")
                driver_capitulos = configurar_navegador(download_dir)

            try:
                videos = funcion_busqueda(
                    driver_capitulos,
                    url_fuente,
                    [anime]
                )

                # Validar si esta fuente se abrió usando el link directo del anime
                es_link_directo = (
                    bool(link_directo)
                    and link_directo.rstrip("/") == url_fuente.rstrip("/")
                )

                # Validar que cada resultado sea realmente el anime, la
                # temporada y el episodio buscados (evita "Ao no Hashi" por
                # "Ao no Hako", o el capítulo de otra temporada).
                videos_validos = []

                for video in videos or []:
                    video["fuente"] = nombre_fuente
                    video["origen"] = origen
                    video["es_link_directo"] = es_link_directo

                    # Si vino de un link directo configurado en la BD,
                    # no se descarta por diferencias en el slug de la URL
                    if es_link_directo:
                        logging.info(
                            f"🔗 {nombre_fuente}: resultado aceptado por link directo ({origen})."
                        )
                        videos_validos.append(video)
                        continue

                    coincide, motivo = validar_coincidencia_anime(
                        video, nombre, episodio_buscado
                    )

                    if coincide:
                        videos_validos.append(video)
                    else:
                        logging.error(
                            f"🚫 {nombre_fuente}: resultado descartado ({motivo})"
                        )

                if videos_validos:
                    logging.info(f"✅ Encontrado en {nombre_fuente} [{origen}]")
                    resultados.extend(videos_validos)
                    encontrado = True
                    break

                logging.error(
                    f"❌ {nombre_fuente}: episodio no encontrado o no coincide con lo buscado."
                )

            except Exception as e:
                logging.error(
                    f"⚠️ Error en {nombre_fuente}: {type(e).__name__}: {e}")

        try:
            if driver_capitulos is not None:
                driver_capitulos.quit()
        except Exception:
            pass

        if not encontrado:
            logging.error(
                f"❌ No se encontró {nombre} [{origen}] episodio {episodio_buscado}")

    return resultados