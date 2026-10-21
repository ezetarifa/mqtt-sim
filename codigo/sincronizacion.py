"""Reproduce entregas a escala 1:1 usando plazos absolutos de reloj monotónico."""
import math
import time

from domotica import OrdenLuz


def reproducir(entregas, receptor, tolerancia_s=0.1, reloj=time.perf_counter,
               dormir=time.sleep, registrar=None):
    if not math.isfinite(tolerancia_s) or tolerancia_s < 0:
        raise ValueError('La tolerancia debe ser finita y no negativa')
    anterior = 0
    ordenes = []
    for entrega in entregas:
        instante = entrega['recepcion_virtual_s']
        if not math.isfinite(instante) or instante < anterior:
            raise ValueError('Las entregas deben estar ordenadas por tiempo virtual no negativo')
        anterior = instante
        ordenes.append(OrdenLuz.decodificar(entrega['payload_utf8'].encode('utf-8')))
    origen = reloj()
    registros = []
    for entrega, orden in zip(entregas, ordenes):
        objetivo = origen + entrega['recepcion_virtual_s']
        restante = objetivo - reloj()
        while restante > 0:
            dormir(restante)
            restante = objetivo - reloj()
        inicio = reloj()
        fila = {**entrega, 'inicio_real_relativo_s': inicio - origen,
                'atraso_inicio_ms': 1000 * (inicio - objetivo),
                'duracion_llamada_real_ms': None, 'resultado': 'pendiente', 'error': ''}
        if inicio - objetivo > tolerancia_s:
            fila['resultado'] = 'abortado_por_atraso'
            registros.append(fila)
            if registrar:
                registrar(fila)
            raise RuntimeError('Atraso superior a la tolerancia; no se aplica esta orden ni las siguientes')
        try:
            receptor.aplicar(orden)
        except (Exception, KeyboardInterrupt) as error:
            fila['resultado'] = 'interrumpida' if isinstance(error, KeyboardInterrupt) else 'error_aplicacion'
            fila['error'] = str(error)
            raise
        else:
            fila['resultado'] = 'llamada_completada'
        finally:
            fila['duracion_llamada_real_ms'] = 1000 * (reloj() - inicio)
            registros.append(fila)
            if registrar:
                registrar(fila)
    return registros
