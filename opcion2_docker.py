import os
import logging
from config import DOWNLOAD_DIR, DOWNLOAD_DIR_2, SERVIDOR
from animes.buscador import extraer_nombres_anime
from utilidades.limpieza import ejecutar_rutina_limpieza
from utilidades.archivos import (
    guardar_archivos_descargados,
    guardar_animes_no_descargados,
    leer_nombres_animes_a_descargar,
    mover_videos_y_limpiar_carpetas,
    eliminar_txt,
    guardar_resultados_animes_json
)
from animes.comparador import obtener_archivos_descargados
from download.descargar import flujo_descarga_animes
from base_excel import (
    obtener_conexion_google_sheets,
    leer_animes_pendientes,
    verificar_animes_desaparecidos,
    guardar_logs_en_sheets
)

import time
from datetime import datetime

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(levelname)s - %(message)s')


def procesar_animes(download_dir, archivo_animes, archivo_resultado_descargados, archivo_resultado_no_descargados):
    mover_videos_y_limpiar_carpetas(download_dir, download_dir)

    animes_a_descargar = leer_nombres_animes_a_descargar(archivo_animes)

    if not animes_a_descargar:
        logging.info(
            "✅ No hay animes pendientes por descargar según la base de datos.")
        guardar_animes_no_descargados([], archivo_resultado_no_descargados)
        return False

    logging.info(
        f"\n📺 Animes pendientes por procesar ({len(animes_a_descargar)}):")
    for anime in animes_a_descargar:
        logging.info(f"   • {anime}")

    guardar_animes_no_descargados(
        animes_a_descargar, archivo_resultado_no_descargados)

    archivos_locales = obtener_archivos_descargados(download_dir)
    if archivos_locales:
        guardar_archivos_descargados(
            archivos_locales, archivo_resultado_descargados)

    return bool(animes_a_descargar)


def ejecutar_opcion_2():
    try:
        download_dir = DOWNLOAD_DIR if os.path.exists(
            DOWNLOAD_DIR) else DOWNLOAD_DIR_2
        print(f"📁 Usando directorio: {download_dir}")

        url = f"{SERVIDOR}Anime/Emision/descargar.php?faltantes=&accion=HOY"
        logging.info(
            "--- AUTOMÁTICO: BÚSQUEDA DE ANIMES PENDIENTES/FALTANTES (OPCIÓN 2) ---")

        nombres_anime = extraer_nombres_anime(url, download_dir)

        if not nombres_anime:
            logging.error("❌ No se encontraron animes para procesar.")
            eliminar_txt()
            return

        sheet_service = obtener_conexion_google_sheets()
        if sheet_service:
            animes_previos_sheets = leer_animes_pendientes(sheet_service)
            #verificar_animes_desaparecidos(sheet_service, animes_previos_sheets, nombres_anime)
            
            # AGREGAR ESTO: Inyectar animes de Sheets que requieran "Cambiar Fuente" si no venían en la web
            for item in animes_previos_sheets:
                if item.get("estado", "").upper() == "CAMBIAR FUENTE":
                    # Verificar si ya estaba en la lista extraída de la web
                    ya_en_lista = any(
                        n["nombre"].lower() == item["nombre"].lower() 
                        for n in nombres_anime
                    )
                    if not ya_en_lista:
                        nombres_anime.append({
                            "nombre": item["nombre"],
                            "episodio_actual": int(item["episodio"]) - 1 if item["episodio"].isdigit() else 0,
                            "pendientes": 1,
                            "episodio_buscado": int(item["episodio"]) if item["episodio"].isdigit() else 1
                        })

        archivo_animes = "resultados_anime.txt"
        archivo_resultado_descargados = "archivos_descargados.txt"
        archivo_resultado_no_descargados = "animes_no_descargados.txt"

        guardar_resultados_animes_json(nombres_anime, archivo_animes)

        logging.info(f"Cantidad de animes extraídos: {len(nombres_anime)}")
        for nombre in nombres_anime:
            logging.info(nombre)
        logging.info(f"Datos guardados en '{archivo_animes}'")

        procesar_animes(
            download_dir,
            archivo_animes,
            archivo_resultado_descargados,
            archivo_resultado_no_descargados
        )

        if not os.path.exists(archivo_resultado_no_descargados) or os.path.getsize(archivo_resultado_no_descargados) == 0:
            logging.info("No hay nuevos animes pendientes para buscar videos.")
        else:
            flujo_descarga_animes(archivo_resultado_no_descargados, download_dir)
            if sheet_service:
                guardar_logs_en_sheets(sheet_service)

        eliminar_txt()
        logging.info("✅ Proceso finalizado.")
    except Exception as e:
        logging.error(f"❌ Error crítico en ciclo automático: {e}")
        
    finally:
        # Ejecutar auto-limpieza al terminar el flujo (éxito o fallo)
        ejecutar_rutina_limpieza(
            directorio_capturas="debug_screenshots",
            dias_retencion_capturas=3,  # Mantiene capturas de los últimos 3 días
        )


if __name__ == "__main__":
    # Horarios programados para el buscador: de 8:00 a 18:00 cada 2 horas
    horarios_objetivo = [(8, 0), (10, 0), (12, 0), (14, 0), (16, 0), (18, 0)]
    
    print('Script iniciado. Esperando horarios programados (08:00, 10:00, 12:00, 14:00, 16:00, 18:00)...')
    
    ultimo_ejecutado = None

    while True:
        ahora = datetime.now()
        hora_actual = (ahora.hour, ahora.minute)
        
        # Si coincide con uno de los horarios y no se ha ejecutado en este mismo minuto
        if hora_actual in horarios_objetivo and ultimo_ejecutado != hora_actual:
            print(f"[{ahora.strftime('%Y-%m-%d %H:%M:%S')}] ¡Hora programada alcanzada! Ejecutando ejecutar_opcion_2()...")
            try:
                # Llamamos a tu función principal que ya contiene todo el flujo
                ejecutar_opcion_2() 
            except Exception as e:
                print(f"Error durante la ejecución: {e}")
            
            # Marcar este horario como ejecutado para evitar bucles en el mismo minuto
            ultimo_ejecutado = hora_actual
            
        # Si cambió el minuto, reiniciamos el registro para permitir la próxima ejecución
        if ultimo_ejecutado and ultimo_ejecutado != hora_actual:
            ultimo_ejecutado = None
            
        # Pausar 30 segundos antes de volver a revisar la hora
        time.sleep(30)
        
'''
if __name__ == "__main__":
    ejecutar_opcion_2()
'''