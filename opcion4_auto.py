import os
import logging
from config import DOWNLOAD_DIR, DOWNLOAD_DIR_2, URL_ANIMES_VISTOS, URL_ANIMES_PENDIENTES
from animes.buscador import extraer_nombres_anime
from download.descargar import proceso_local_descargar_archivos
from utilidades.limpieza import (
    ejecutar_rutina_limpieza,
    limpiar_videos_vistos,
    limpiar_videos_antiguos,
    limpiar_carpetas_fechas_vacias,
    limpiar_referencias_oped_antiguas,
)
from base_excel import (
    obtener_conexion_google_sheets,
    leer_animes_pendientes,
    verificar_animes_desaparecidos,
    guardar_logs_en_sheets,
)

import time
from datetime import datetime
from pathlib import Path
from recorte.api_anime import (
    ejecucion_recortador,
    sincronizar_referencias_validadas,
    load_cache,
)
from notificaciones_telegram import enviar_mensaje_telegram

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(levelname)s - %(message)s')


def _sincronizar_y_limpiar_vistos(download_dir, sheet_service):
    """Marca como 'Visto' en Sheets lo que ya no está en la web (emisión y pendientes) y limpia videos."""
    if not sheet_service:
        logging.warning("⚠️ Sin conexión a Google Sheets: se omite limpieza de videos.")
        return

    registros_sheets = leer_animes_pendientes(sheet_service)
    estados_obj = ("pendiente", "completado", "descargado")
    hubo_cambios = 0

    # Separar registros de Ciclo/Pendientes vs normales (emisión)
    registros_ciclo = [
        r for r in registros_sheets
        if str(r.get("origen", "")).strip().lower() == "ciclo"
    ]
    registros_normales = [
        r for r in registros_sheets
        if str(r.get("origen", "")).strip().lower() != "ciclo"
    ]

    # 1. Verificar animes normales contra URL_ANIMES_VISTOS
    animes_web_vistos = extraer_nombres_anime(
        URL_ANIMES_VISTOS, download_dir, retornar_none_si_error=True
    )
    
    logging.info(
        f"📋 Registros normales: {len(registros_normales)} | Registros ciclo (pendientes): {len(registros_ciclo)}"
    )

    if animes_web_vistos is not None and registros_normales:
        hubo_cambios += verificar_animes_desaparecidos(
            sheet_service,
            registros_normales,
            animes_web_vistos,
            estados_objetivo=estados_obj,
        )

    # 2. Verificar capítulos pendientes (Ciclo) contra URL_ANIMES_PENDIENTES
    animes_web_pendientes = extraer_nombres_anime(
        URL_ANIMES_PENDIENTES, download_dir, retornar_none_si_error=True
    )
    
    logging.info(
        f"🌐 Animes detectados en URL pendientes ({len(animes_web_pendientes or [])}): {list(animes_web_pendientes or [])[:5]}"
    )
    
    if animes_web_pendientes is not None and registros_ciclo:
        hubo_cambios += verificar_animes_desaparecidos(
            sheet_service,
            registros_ciclo,
            animes_web_pendientes,
            estados_objetivo=estados_obj,
            permitir_lista_vacia=True,
            ignorar_origenes=("pelicula",),
        )

    if hubo_cambios > 0:
        registros_sheets = leer_animes_pendientes(sheet_service)

    # 3. Antes de borrar videos marcados como 'Visto', extrae las referencias .wav
    try:
        base_path = Path(download_dir)
        cache_recorte = load_cache(base_path / "anime_x3_cache.json")
        sincronizar_referencias_validadas(base_path, cache_recorte)
    except Exception as e:
        logging.warning(f"⚠️ No se pudieron sincronizar referencias antes de limpiar vistos: {e}")

    # 4. Elimina los episodios marcados como 'Visto' (incluye los de Pendientes)
    limpiar_videos_vistos(download_dir, registros_sheets, sheet_service=sheet_service)

    # 5. Elimina videos con más de 7 días que NO estén Pendientes/Completados ni Vistos
    limpiar_videos_antiguos(
        download_dir,
        registros_sheets,
        dias_retencion_videos=7,
        sheet_service=sheet_service,
    )

    # 6. Elimina carpetas de referencias_oped/ con más de 30 días (1 mes) sin uso
    limpiar_referencias_oped_antiguas(download_dir, dias_retencion=30)

def ejecutar_opcion_4():
    download_dir = DOWNLOAD_DIR if os.path.exists(
        DOWNLOAD_DIR) else DOWNLOAD_DIR_2
    sheet_service = None
    se_descargaron_archivos = False

    try:
        print(f"📁 Usando directorio: {download_dir}")

        # Obtener conexión con Google Sheets para el registro de logs y vistos
        sheet_service = obtener_conexion_google_sheets()

        logging.info(
            "\n--- AUTOMÁTICO: INICIANDO DESCARGA LOCAL DESDE GOOGLE SHEETS (OPCIÓN 4) ---")

        # Ejecutar proceso de descarga local
        se_descargaron_archivos = proceso_local_descargar_archivos(
            download_dir
        )

        logging.info("✅ Proceso de descarga local finalizado.")
    except Exception as e:
        logging.error(f"❌ Error crítico en ciclo automático: {e}")
        enviar_mensaje_telegram(
            f"⚠️ <b>Alerta de Error:</b> Ocurrió un fallo en el ciclo automático:\n<code>{e}</code>"
        )

    finally:
        # Ejecutar auto-limpieza al terminar el flujo (éxito o fallo)
        ejecutar_rutina_limpieza(
            directorio_capturas="debug_screenshots",
            dias_retencion_capturas=3,  # Mantiene capturas de los últimos 3 días
        )

        ejecucion_recortador()

            
        _sincronizar_y_limpiar_vistos(download_dir, sheet_service)
        limpiar_carpetas_fechas_vacias(download_dir)
        
        if sheet_service:
            guardar_logs_en_sheets(sheet_service)

        # Un único mensaje de cierre según el resultado
        if se_descargaron_archivos:
            mensaje_final = (
                "🏁 <b>Proceso Finalizado</b>\n\n"
                "✅ Se completó la descarga de los episodios pendientes."
            )
        else:
            mensaje_final = (
                "🏁 <b>Proceso Finalizado</b>\n\n"
                "🎉 <b>¡Todo al día!</b> No había animes pendientes por descargar."
            )

        enviar_mensaje_telegram(mensaje_final)

if __name__ == "__main__":
    ejecutar_opcion_4()
