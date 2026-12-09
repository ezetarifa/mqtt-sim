"""Domótica completa (inciso 2.4): escena "llegué a casa", visible en Home I/O.
 
Al llegar a casa la escena activa toda la vivienda en el mismo instante: una
orden por actuador real de Home I/O (luces, persianas, calefactores, garaje y
portón de todas las zonas; ver configuraciones/casa_dispositivos.json). Todas
comparten subida, broker y bajada (jitter ±5 ms). Pasan cola + 1 órdenes
(1 en servicio + la cola en espera) y el resto se pierde: en la casa se ve
qué se activó y qué no. Al final se compara el estado pedido con el aplicado.
 
Uso:
    python codigo/casa.py --receptor homeio --sdk-config .local/homeio.json
    python codigo/casa.py --receptor prueba            # ensayo sin Home I/O
    python codigo/casa.py --dispositivos luz_A,luz_B1,persiana_D --cola 1
"""
import argparse
import csv
import json
import math
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
 
sys.path.insert(0, str(Path(__file__).resolve().parent))
 
from calculos import tamanio_publish  # noqa: E402
from domotica import OrdenLuz, ReceptorPrueba  # noqa: E402
from salidas import crear_destino, guardar_manifiesto  # noqa: E402
from simulacion import Configuracion, Mockup, guardar  # noqa: E402
from sincronizacion import reproducir  # noqa: E402
 
RAIZ = Path(__file__).resolve().parents[1]
CONFIG_DISPOSITIVOS = RAIZ / 'configuraciones' / 'casa_dispositivos.json'
FASES = ('escena',)
 
 
@dataclass(frozen=True)
class Flujo:
    """`cantidad` mensajes cada `intervalo_s` desde `inicio_s`.
 
    payload_bytes: tamaño declarado. Si hay `ordenes`, cada mensaje k lleva la
    orden ordenes[k % len(ordenes)] = (dispositivo, estado); si payload_bytes es
    None el tamaño es el del JSON real de la orden.
    """
    nombre: str
    tema: str
    cantidad: int
    intervalo_s: float
    payload_bytes: int | None = None
    inicio_s: float = 0.0
    ordenes: tuple = ()
 
    def contenido(self, k):
        if not self.ordenes:
            return None, self.payload_bytes
        dispositivo, estado = self.ordenes[k % len(self.ordenes)]
        payload = OrdenLuz(dispositivo, estado).codificar()
        return payload, self.payload_bytes if self.payload_bytes is not None else len(payload)
 
 
@dataclass(frozen=True)
class Rafaga:
    """Mensajes simultáneos en orden fijo: cada elemento es (nombre, tema, bytes, orden|None)."""
    nombre: str
    inicio_s: float
    mensajes: tuple
 
 
class CasaMixta(Mockup):
    """Varios flujos con tamaño y ritmo propios que comparten la red simulada."""
 
    def __init__(self, flujos, receptor=None, rafagas=(), **cfg):
        total = sum(f.cantidad for f in flujos) + sum(len(r.mensajes) for r in rafagas)
        super().__init__(Configuracion(payload_bytes=2, mensajes=total, **cfg), receptor)
        self.flujos, self.rafagas, self.contador = flujos, rafagas, 0
 
    def generar(self):
        for flujo in self.flujos:
            self.env.process(self.emitir(flujo))
        for rafaga in self.rafagas:
            self.env.process(self.disparar(rafaga))
        yield self.env.timeout(0)
 
    def siguiente_id(self):
        identificador, self.contador = self.contador, self.contador + 1
        return identificador
 
    def emitir(self, flujo):
        yield self.env.timeout(flujo.inicio_s)
        for k in range(flujo.cantidad):
            payload, n = flujo.contenido(k)
            self.env.process(self.recorrer(self.siguiente_id(), flujo.nombre, flujo.tema, payload, n))
            if k + 1 < flujo.cantidad:
                yield self.env.timeout(flujo.intervalo_s)
 
    def disparar(self, rafaga):
        yield self.env.timeout(rafaga.inicio_s)
        for nombre, tema, n, orden in rafaga.mensajes:
            payload = OrdenLuz(*orden).codificar() if orden else None
            self.env.process(self.recorrer(self.siguiente_id(), nombre, tema, payload,
                                           len(payload) if payload else n))
 
    def recorrer(self, identificador, flujo, tema, payload, n):
        c = self.config
        fila = {'id': identificador, 'flujo': flujo, 'payload_bytes': n,
                'paquete_mqtt_bytes': tamanio_publish(n, tema),
                'generacion_s': self.env.now, 'final_s': '', 'estado': 'en transito',
                'descarte_en': '', 'espera_subida_s': 0.0, 'espera_broker_s': 0.0,
                'espera_bajada_s': 0.0, 'latencia_ms': '', 'fuera_de_plazo': '',
                'orden': payload.decode('utf-8') if payload else ''}
        self.registros.append(fila)
        self.evento(fila, 'generado')
        bits = fila['paquete_mqtt_bytes'] * 8
        if not (yield self.env.process(self.atender(fila, 'subida', bits / c.subida_bps))):
            return
        yield self.env.timeout(self.propagaciones[identificador][0])
        if not (yield self.env.process(self.atender(fila, 'broker', c.broker_s))):
            return
        if not (yield self.env.process(self.atender(fila, 'bajada', bits / c.bajada_bps))):
            return
        yield self.env.timeout(self.propagaciones[identificador][1])
        fila['final_s'] = self.env.now
        fila['estado'] = 'recibido'
        fila['latencia_ms'] = 1000 * (self.env.now - fila['generacion_s'])
        fila['fuera_de_plazo'] = (self.env.now - fila['generacion_s']) > c.plazo_s
        self.evento(fila, 'recibido')
        self.receptor.recibir(fila, payload)
 
 
# ------------------------------------------------------------ la casa
def cargar_dispositivos(ruta=CONFIG_DISPOSITIVOS):
    """Lee los actuadores de la casa: salidas simples y pares (activar, desactivar)."""
    datos = json.loads(Path(ruta).read_text(encoding='utf-8'))
    simples, pares = datos.get('simples', {}), datos.get('pares', {})
    for alias, direccion in simples.items():
        if type(direccion) is not int or direccion < 0:
            raise ValueError(f'Dirección inválida para {alias}')
    for alias, par in pares.items():
        if (not isinstance(par, list) or len(par) != 2
                or any(type(d) is not int or d < 0 for d in par)):
            raise ValueError(f'{alias} debe ser [dirección activar, dirección desactivar]')
    if set(simples) & set(pares):
        raise ValueError('Un alias no puede estar en simples y en pares a la vez')
    return simples, {k: tuple(v) for k, v in pares.items()}
 
 
class AdaptadorCasa:
    """Aplica órdenes a cualquier actuador booleano de Home I/O por dirección.
 
    Simple: true enciende y false apaga. Par (persianas, garaje, portón):
    true activa la primera salida (subir/abrir) y false la segunda (bajar/cerrar).
    """
 
    def __init__(self, memoria, tipo_salida, simples, pares):
        self.memoria = memoria
        self.simples = {a: memoria.GetBit(d, tipo_salida) for a, d in simples.items()}
        self.pares = {a: (memoria.GetBit(on, tipo_salida), memoria.GetBit(off, tipo_salida))
                      for a, (on, off) in pares.items()}
 
    def nombres_sdk(self):
        self.memoria.Update()
        nombres = {a: [str(s.Name or '').strip()] for a, s in self.simples.items()}
        nombres.update({a: [str(on.Name or '').strip(), str(off.Name or '').strip()]
                        for a, (on, off) in self.pares.items()})
        return nombres
 
    def aplicar(self, orden):
        if orden.dispositivo in self.simples:
            self.simples[orden.dispositivo].Value = orden.estado
        elif orden.dispositivo in self.pares:
            activar, desactivar = self.pares[orden.dispositivo]
            activar.Value = orden.estado
            desactivar.Value = not orden.estado
        else:
            raise ValueError(f'Dispositivo no mapeado: {orden.dispositivo}')
        self.memoria.Update()
 
    def detener(self):
        for activar, desactivar in self.pares.values():
            activar.Value = False
            desactivar.Value = False
        self.memoria.Update()
 
 
def escena_llegada(dispositivos, semilla=14):
    """Una orden de encendido por actuador real de Home I/O, todas en el mismo instante.
 
    El orden de emisión se mezcla con la semilla para que las habitaciones que
    quedan sin encender estén repartidas por la casa.
    """
    orden = list(dispositivos)
    random.Random(semilla).shuffle(orden)
    mensajes = tuple(('escena_ordenes', 'hogar/orden', None, (d, True)) for d in orden)
    return [Rafaga('escena_llegada', 0.5, mensajes)]
 
 
def fase(nombre, dispositivos):
    if nombre == 'escena':
        return [], escena_llegada(dispositivos)
    raise ValueError(f'Fase desconocida: {nombre}')
 
 
def simular(nombre, dispositivos, semilla=14, cola=10):
    flujos, rafagas = fase(nombre, dispositivos)
    receptor = ReceptorPrueba()
    resultado = CasaMixta(flujos, receptor, rafagas, semilla=semilla, cola_maxima=cola).ejecutar()
    return resultado, receptor.entregas
 
 
def resumen_por_flujo(resultado):
    filas = []
    for nombre in dict.fromkeys(m['flujo'] for m in resultado['mensajes']):
        ms = [m for m in resultado['mensajes'] if m['flujo'] == nombre]
        lat = [m['latencia_ms'] for m in ms if m['latencia_ms'] != '']
        filas.append({'flujo': nombre, 'mensajes': len(ms), 'payload_bytes': ms[0]['payload_bytes'],
                      'recibidos': len(lat), 'descartados': sum(m['estado'] == 'descartado' for m in ms),
                      'latencia_media_ms': round(sum(lat) / len(lat), 2) if lat else None,
                      'latencia_maxima_ms': round(max(lat), 2) if lat else None,
                      'tardios_250ms': sum(m['fuera_de_plazo'] is True for m in ms)})
    return filas
 
 
def estados_esperados(resultado):
    """Última orden generada por dispositivo (lo que el usuario pidió)."""
    esperado = {}
    for m in resultado['mensajes']:
        if m['orden']:
            orden = json.loads(m['orden'])
            esperado[orden['dispositivo']] = orden['estado']
    return esperado
 
 
# ------------------------------------------------------- reproducción
class Registro:
    """Envuelve el adaptador y recuerda el último estado aplicado por dispositivo."""
 
    def __init__(self, adaptador):
        self.adaptador, self.aplicado = adaptador, {}
 
    def aplicar(self, orden):
        self.adaptador.aplicar(orden)
        self.aplicado[orden.dispositivo] = orden.estado
 
 
def ejecutar(fases, dispositivos, adaptador, destino, tolerancia_s=0.5, pausa_s=5,
             reloj=time.perf_counter, dormir=time.sleep, mostrar=print, cola=10):
    filas_flujos, filas_estados, filas_fases = [], [], []
    for numero, nombre in enumerate(fases, 1):
        resultado, entregas = simular(nombre, dispositivos, cola=cola)
        carpeta = destino / f'{numero}_{nombre}'
        guardar(resultado, carpeta / 'detalle')
        s = resultado['resumen']
        mostrar(f'\n=== Fase {numero}: {nombre} | {s["generados"]} mensajes, {len(entregas)} órdenes '
                f'a Home I/O, {s["duracion_total_s"]:.1f} s ===')
        registro = Registro(adaptador)
        for d in dispositivos:  # punto de partida conocido: todo apagado
            registro.aplicar(OrdenLuz(d, False))
        registro.aplicado.clear()
        dormir(pausa_s)
        aplicaciones, error = [], ''
        with (carpeta / 'aplicaciones_reales.jsonl').open('w', encoding='utf-8') as archivo:
            def registrar(fila):
                archivo.write(json.dumps(fila, ensure_ascii=False, allow_nan=False) + '\n')
                aplicaciones.append(fila)
            try:
                reproducir(entregas, registro, tolerancia_s, reloj=reloj, dormir=dormir, registrar=registrar)
            except RuntimeError as excepcion:
                error = str(excepcion)
        completadas = sum(a['resultado'] == 'llamada_completada' for a in aplicaciones)
        por_flujo = resumen_por_flujo(resultado)
        for f in por_flujo:
            filas_flujos.append({'fase': nombre, **f})
            mostrar(f'  {f["flujo"]:<22} {f["payload_bytes"] or "JSON":>7} B  recibidos {f["recibidos"]:>4}/'
                    f'{f["mensajes"]:<4} descartados {f["descartados"]:>4}  lat media '
                    f'{f["latencia_media_ms"] if f["latencia_media_ms"] is not None else "-":>9} ms  '
                    f'tardíos {f["tardios_250ms"]}')
        esperado = estados_esperados(resultado)
        coinciden = 0
        for d in dispositivos:
            pedido, aplicado = esperado.get(d), registro.aplicado.get(d, False)
            ok = pedido is None or pedido == aplicado
            coinciden += ok
            filas_estados.append({'fase': nombre, 'dispositivo': d,
                                  'pedido': '' if pedido is None else ('encendido' if pedido else 'apagado'),
                                  'aplicado': 'encendido' if aplicado else 'apagado', 'coincide': ok})
        ordenes = sum(1 for m in resultado['mensajes'] if m['orden'])
        filas_fases.append({'fase': nombre, 'mensajes': s['generados'], 'recibidos': s['recibidos'],
                            'descartados': s['descartados'], 'ordenes': ordenes,
                            'ordenes_aplicadas_homeio': completadas,
                            'tardios_pct': round(s['tardios_entre_recibidos_pct'] or 0, 1),
                            'latencia_maxima_ms': round(s['latencia_maxima_ms'] or 0, 1),
                            'dispositivos_en_estado_pedido': f'{coinciden}/{len(dispositivos)}',
                            'error': error})
        mostrar(f'  Órdenes aplicadas en Home I/O: {completadas}/{ordenes} | dispositivos en el estado '
                f'pedido: {coinciden}/{len(dispositivos)}' + (f' | ERROR: {error}' if error else ''))
        apagados = [e['dispositivo'] for e in filas_estados[-len(dispositivos):] if not e['coincide']]
        if apagados:
            mostrar('  No quedaron como se pidió: ' + ', '.join(apagados))
        if error:
            break
        dormir(pausa_s)  # tiempo para observar el estado final en Home I/O
    for nombre_archivo, filas in (('resumen_fases', filas_fases), ('resumen_flujos', filas_flujos),
                                  ('estados_dispositivos', filas_estados)):
        with (destino / f'{nombre_archivo}.csv').open('w', newline='', encoding='utf-8') as archivo:
            escritor = csv.DictWriter(archivo, fieldnames=filas[0].keys())
            escritor.writeheader()
            escritor.writerows(filas)
    (destino / 'resumen.json').write_text(json.dumps(
        {'fases': filas_fases, 'flujos': filas_flujos, 'estados': filas_estados},
        indent=2, ensure_ascii=False), encoding='utf-8')
    guardar_manifiesto(destino, 'casa_escena', [{'fases': list(fases), 'dispositivos': list(dispositivos),
                                                'cola_maxima': cola}])
    return filas_fases, filas_flujos, filas_estados
 
 
def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--receptor', choices=('prueba', 'homeio'), default='prueba')
    parser.add_argument('--sdk-config', help='JSON local con DLL y mapeo (.local/homeio.json)')
    parser.add_argument('--dispositivos', type=lambda t: tuple(x.strip() for x in t.split(',') if x.strip()),
                        default=None, help='Alias separados por comas (por defecto, toda la casa)')
    parser.add_argument('--config-dispositivos', type=Path, default=CONFIG_DISPOSITIVOS,
                        help='JSON con los actuadores de la casa')
    parser.add_argument('--fases', type=lambda t: tuple(x.strip() for x in t.split(',')), default=FASES)
    parser.add_argument('--cola', type=int, default=10, help='Buffer por recurso (base: 10)')
    parser.add_argument('--pausa-s', type=float, default=5, help='Pausa para observar antes y después de cada fase')
    parser.add_argument('--tolerancia-atraso-ms', type=float, default=500)
    parser.add_argument('--salida', type=Path)
    args = parser.parse_args()
    if args.receptor == 'homeio' and not args.sdk_config:
        parser.error('Home I/O requiere --sdk-config (por ejemplo .local/homeio.json)')
    if any(f not in FASES for f in args.fases):
        parser.error('Fases válidas: ' + ', '.join(FASES))
    if args.cola < 0:
        parser.error('La cola debe ser un entero no negativo')
    for nombre in ('pausa_s', 'tolerancia_atraso_ms'):
        if not math.isfinite(getattr(args, nombre)) or getattr(args, nombre) < 0:
            parser.error(f'{nombre} debe ser finito y no negativo')
    try:
        simples, pares = cargar_dispositivos(args.config_dispositivos)
    except (OSError, ValueError) as error:
        parser.error(f'Configuración de dispositivos: {error}')
    todos = tuple(simples) + tuple(pares)
    elegidos = args.dispositivos or todos
    desconocidos = [d for d in elegidos if d not in todos]
    if desconocidos:
        parser.error('No están en la configuración de la casa: ' + ', '.join(desconocidos))
    sdk = None
    if args.receptor == 'homeio':
        from homeio import cargar_homeio
        sdk, _ = cargar_homeio(args.sdk_config)
        adaptador = AdaptadorCasa(sdk.memoria, sdk.tipo_salida,
                                  {a: simples[a] for a in elegidos if a in simples},
                                  {a: pares[a] for a in elegidos if a in pares})
        nombres = adaptador.nombres_sdk()
        print('Salidas identificadas por el SDK (verificar que correspondan):')
        sin_nombre = []
        for alias in elegidos:
            print(f'  {alias:<16} -> {" / ".join(n or "(sin nombre)" for n in nombres[alias])}')
            if not all(nombres[alias]):
                sin_nombre.append(alias)
        if sin_nombre:
            print('AVISO: el SDK no identifica ' + ', '.join(sin_nombre) + '; se excluyen de la escena.')
        dispositivos = tuple(d for d in elegidos if d not in sin_nombre)
        if not dispositivos:
            sdk.cerrar()
            parser.error('El SDK no identifica ninguna salida. Abrir Home I/O con la casa cargada.')
    else:
        adaptador = ReceptorPrueba()
        dispositivos = elegidos
    try:
        destino = crear_destino(args.salida, 'casa-homeio')
    except OSError as error:
        if sdk is not None:
            sdk.cerrar()
        parser.error(str(error))
    print(f'Domótica completa, escena "llegué a casa" | dispositivos {", ".join(dispositivos)}')
    if len(dispositivos) <= args.cola + 1:
        print(f'AVISO: con {len(dispositivos)} dispositivos y cola {args.cola} no se supera la cola; '
              'mapear más actuadores para ver pérdidas.')
    print(f'Condiciones: cola {args.cola}, jitter ±5 ms, enlaces 10 Mbit/s, broker 1 ms, plazo 250 ms.')
    try:
        fases, _, _ = ejecutar(args.fases, dispositivos, adaptador, destino,
                               args.tolerancia_atraso_ms / 1000, args.pausa_s, cola=args.cola)
    finally:
        if sdk is not None:
            adaptador.detener()
            sdk.cerrar()
    print('\nResultados:', destino)
    return 1 if any(f['error'] for f in fases) else 0
 
 
if __name__ == '__main__':
    raise SystemExit(main())
 