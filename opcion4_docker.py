import os
import logging
from config import DOWNLOAD_DIR, DOWNLOAD_DIR_2, URL_ANIMES_VISTOS
from animes.buscador import extraer_nombres_anime
from download.descargar import proceso_local_descargar_archivos
from utilidades.limpieza import (
    ejecutar_rutina_limpieza,
    limpiar_videos_vistos,
    limpiar_videos_antiguos,
    limpiar_carpetas_fechas_vacias,
)
import sys
import subprocess
from base_excel import (
    obtener_conexion_google_sheets,
    leer_animes_pendientes,
    verificar_animes_desaparecidos,
    guardar_logs_en_sheets,
    leer_comandos_pendientes,
    actualizar_estado_comando,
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
    """Marca como 'Visto' en Sheets lo que ya no está en la web y limpia videos."""
    if not sheet_service:
        logging.warning("⚠️ Sin conexión a Google Sheets: se omite limpieza de videos.")
        return

    registros_sheets = leer_animes_pendientes(sheet_service)
    animes_web = extraer_nombres_anime(
        URL_ANIMES_VISTOS, download_dir, retornar_none_si_error=True
    )

    if animes_web is not None:
        actualizados = verificar_animes_desaparecidos(
            sheet_service,
            registros_sheets,
            animes_web,
            estados_objetivo=("pendiente", "completado", "descargado"),
        )
        if actualizados > 0:
            registros_sheets = leer_animes_pendientes(sheet_service)

    # 0. Antes de borrar videos marcados como 'Visto', extrae las referencias .wav
    # de cualquier episodio que hayas aprobado en Google Sheets ('OP bien' / 'ED bien')
    try:
        base_path = Path(download_dir)
        cache_recorte = load_cache(base_path / "anime_x3_cache.json")
        sincronizar_referencias_validadas(base_path, cache_recorte)
    except Exception as e:
        logging.warning(f"⚠️ No se pudieron sincronizar referencias antes de limpiar vistos: {e}")

    # 1. Elimina los episodios marcados como 'Visto'
    limpiar_videos_vistos(download_dir, registros_sheets, sheet_service=sheet_service)

    # 2. Elimina videos con más de 7 días que NO estén Pendientes/Completados ni Vistos
    limpiar_videos_antiguos(
        download_dir,
        registros_sheets,
        dias_retencion_videos=7,
        sheet_service=sheet_service,
    )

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

def revisar_comandos_descargador():
    """Revisa la hoja 'Comandos' y ejecuta /descargar o /recortar."""
    service = obtener_conexion_google_sheets()
    if not service:
        return

    pendientes = leer_comandos_pendientes(
        service, comandos_permitidos=["descargar", "recortar"]
    )
    for item in pendientes:
        fila = item["fila"]
        cmd = item["comando"]
        ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        logging.info(f"📩 Comando remoto recibido: /{cmd} (fila {fila})")
        actualizar_estado_comando(service, fila, "EN_PROCESO", f"Iniciado {ahora}")

        try:
            if cmd == "descargar":
                enviar_mensaje_telegram("▶️ Ejecutando <b>/descargar</b> (Opción 4)...")
                ejecutar_opcion_4()
            elif cmd == "recortar":
                enviar_mensaje_telegram("▶️ Ejecutando <b>/recortar</b> (--forzar)...")
                subprocess.run(
                    [sys.executable, "-m", "recorte.api_anime", "--forzar"],
                    check=True,
                )

            fin = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            actualizar_estado_comando(service, fila, "OK", f"Finalizado {fin}")
            enviar_mensaje_telegram(f"✅ Comando <b>/{cmd}</b> finalizado.")
        except Exception as e:
            logging.error(f"❌ Error ejecutando /{cmd}: {e}")
            actualizar_estado_comando(service, fila, "ERROR", str(e))
            enviar_mensaje_telegram(
                f"❌ Error ejecutando <b>/{cmd}</b>:\n{str(e)[:300]}"
            )

if __name__ == "__main__":
    # Horarios programados para descargador + recortador
    horarios_objetivo = [(15, 0), (19, 0), (21, 0)]

    print('Script iniciado. Esperando horarios programados (15:00, 19:00, 21:00)...')

    ultimo_ejecutado = None
    ultimo_check_cmd = 0

    while True:
        ahora = datetime.now()
        hora_actual = (ahora.hour, ahora.minute)

        # Si coincide con uno de los horarios y no se ha ejecutado en este mismo minuto
        if hora_actual in horarios_objetivo and ultimo_ejecutado != hora_actual:
            print(f"[{ahora.strftime('%Y-%m-%d %H:%M:%S')}] ¡Hora programada alcanzada! Ejecutando ejecutar_opcion_4()...")
            try:
                ejecutar_opcion_4()
            except Exception as e:
                print(f"Error durante la ejecución: {e}")

            ultimo_ejecutado = hora_actual

        # Si cambió el minuto, reiniciamos el registro para permitir la próxima ejecución
        if ultimo_ejecutado and ultimo_ejecutado != hora_actual:
            ultimo_ejecutado = None

        # Revisar comandos remotos de Telegram (/descargar, /recortar) cada 60 segundos
        if time.time() - ultimo_check_cmd >= 60:
            ultimo_check_cmd = time.time()
            try:
                revisar_comandos_descargador()
            except Exception as e:
                logging.error(f"Error revisando comandos remotos: {e}")

        # Pausar 30 segundos antes de volver a revisar la hora
        time.sleep(30)

'''
if __name__ == "__main__":
    ejecutar_opcion_4()
'''