"""Adaptador EngineIO; combinación local comprobada en docs/HOME_IO.md."""
import hashlib
import json
import sys
from importlib.metadata import version
from pathlib import Path


class AdaptadorHomeIO:
    def __init__(self, memoria, tipo_salida, direcciones):
        if not isinstance(direcciones, dict) or not direcciones:
            raise ValueError('Se necesita un mapeo de dispositivos a salidas booleanas')
        for dispositivo, direccion in direcciones.items():
            if not isinstance(dispositivo, str) or not dispositivo.strip():
                raise ValueError('Identificador de dispositivo inválido')
            if type(direccion) is not int or direccion < 0:
                raise ValueError('Cada dirección debe ser un entero no negativo')
        self.memoria = memoria
        self.tipo_salida = tipo_salida
        self.salidas = {nombre: memoria.GetBit(direccion, tipo_salida)
                        for nombre, direccion in direcciones.items()}
        self._persianas = None

    def _resolver_persianas(self, prefijo='A - '):
        if self._persianas is None:
            subir, bajar = [], []
            for nombre, salida in self.salidas_zona(prefijo).items():
                n = nombre.lower()
                if any(k in n for k in ('shade', 'blind', 'shutter', 'persiana', 'cortina')):
                    if 'up' in n or 'subir' in n:
                        subir.append(salida)
                    elif 'down' in n or 'bajar' in n:
                        bajar.append(salida)
            if not subir and not bajar:
                raise ValueError(f'El SDK no identifica persianas en zona {prefijo.strip()}')
            self._persianas = (subir, bajar)
        return self._persianas

    def detener_persianas(self):
        if self._persianas is not None:
            subir, bajar = self._persianas
            for s in subir + bajar:
                s.Value = False
            self.memoria.Update()

    def aplicar(self, orden):
        if orden.dispositivo == 'persianas_zona_A':
            subir, bajar = self._resolver_persianas('A - ')
            for s in subir:
                s.Value = (orden.estado is True)
            for s in bajar:
                s.Value = (orden.estado is False)
            self.memoria.Update()
            return
        if orden.dispositivo not in self.salidas:
            raise ValueError(f'Dispositivo no mapeado: {orden.dispositivo}')
        self.salidas[orden.dispositivo].Value = orden.estado
        self.memoria.Update()

    def verificar_salidas(self):
        self.memoria.Update()
        identificadas = {nombre: {'direccion': salida.Address, 'nombre_sdk': str(salida.Name or '')}
                         for nombre, salida in self.salidas.items()}
        if any(not salida['nombre_sdk'].strip() for salida in identificadas.values()):
            raise ValueError('El SDK no identifica las salidas. Abrir Home I/O y ejecutar en la misma sesión de Windows')
        return identificadas

    def salidas_zona(self, prefijo='A - '):
        encontradas = {}
        for direccion in range(4096):
            try:
                salida = self.memoria.GetBit(direccion, self.tipo_salida)
                nombre = str(salida.Name or '').strip()
                if nombre.startswith(prefijo):
                    encontradas[nombre] = salida
            except Exception:
                continue
        if not encontradas:
            raise ValueError(f"El SDK no identifica salidas de la zona {prefijo.strip()}. Cargar la casa y abrirla en la misma sesión de Windows")
        return encontradas

    def aplicar_zona(self, estado, prefijo='A - '):
        if type(estado) is not bool:
            raise ValueError('El estado debe ser booleano')
        salidas = self.salidas_zona(prefijo)
        for salida in salidas.values():
            salida.Value = estado
        self.memoria.Update()
        return list(salidas)

    def aplicar_luces_zona(self, estado, prefijo='A - '):
        if type(estado) is not bool:
            raise ValueError('El estado debe ser booleano')
        salidas = {nombre: salida for nombre, salida in self.salidas_zona(prefijo).items()
                   if 'light' in nombre.lower()}
        if not salidas:
            raise ValueError(f"El SDK no identifica luces de zona {prefijo.strip()}")
        for salida in salidas.values():
            salida.Value = estado
        self.memoria.Update()
        return list(salidas)

    def cerrar(self):
        self.memoria.Dispose()


def cargar_homeio(archivo):
    if sys.platform != 'win32':
        raise ValueError('Este adaptador Home I/O se preparó para Windows')
    archivo = Path(archivo).resolve()
    datos = json.loads(archivo.read_text(encoding='utf-8'))
    if not isinstance(datos, dict) or set(datos) != {'dll', 'version_homeio_declarada', 'salidas'}:
        raise ValueError('El archivo SDK requiere dll, version_homeio_declarada y salidas')
    if not isinstance(datos['version_homeio_declarada'], str) or not datos['version_homeio_declarada'].strip():
        raise ValueError('Falta indicar la versión instalada de Home I/O')
    if not isinstance(datos['dll'], str):
        raise ValueError('dll debe indicar la ruta de EngineIO.dll')
    dll = (archivo.parent / datos['dll']).resolve()
    if not dll.is_file():
        raise ValueError(f'No se encontró EngineIO.dll en {dll}')
    try:
        import clr
    except ImportError as error:
        raise ValueError('Falta pythonnet en este entorno; ver docs/HOME_IO.md') from error
    clr.AddReference(str(dll))
    from EngineIO import MemoryMap, MemoryType
    from pythonnet import get_runtime_info
    evidencia = {**datos, 'dll': str(dll), 'dll_sha256': hashlib.sha256(dll.read_bytes()).hexdigest(),
                 'pythonnet': version('pythonnet'),
                 'runtime_dotnet': str(get_runtime_info()), 'python_bits': 64 if sys.maxsize > 2**32 else 32,
                 'validacion_visual_homeio': 'pendiente; una escritura SDK no demuestra cambio visible'}
    memoria = MemoryMap.Instance
    try:
        adaptador = AdaptadorHomeIO(memoria, MemoryType.Output, datos['salidas'])
        evidencia['salidas_identificadas'] = adaptador.verificar_salidas()
    except Exception:
        memoria.Dispose()
        raise
    return adaptador, evidencia