"""Orden de luz JSON UTF-8 y receptor de prueba sin dependencias de Home I/O."""
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class OrdenLuz:
    dispositivo: str
    estado: bool

    def __post_init__(self):
        if not isinstance(self.dispositivo, str) or not self.dispositivo.strip():
            raise ValueError('El dispositivo debe ser texto no vacío')
        self.dispositivo.encode('utf-8')
        if type(self.estado) is not bool:
            raise ValueError('El estado deseado debe ser true o false')

    def codificar(self):
        return json.dumps(asdict(self), ensure_ascii=False, separators=(',', ':')).encode('utf-8')

    @classmethod
    def decodificar(cls, payload):
        if not isinstance(payload, bytes):
            raise ValueError('La orden debe recibirse como bytes UTF-8')
        valores = json.loads(payload.decode('utf-8'))
        if not isinstance(valores, dict) or set(valores) != {'dispositivo', 'estado'}:
            raise ValueError('La orden debe contener exactamente dispositivo y estado')
        return cls(**valores)


class ReceptorPrueba:
    def __init__(self):
        self.estados = {}
        self.entregas = []

    def recibir(self, mensaje, payload):
        if payload is None:
            return
        orden = OrdenLuz.decodificar(payload)
        self.estados[orden.dispositivo] = orden.estado
        self.entregas.append({'id': mensaje['id'], 'generacion_virtual_s': mensaje['generacion_s'],
                              'recepcion_virtual_s': mensaje['final_s'],
                              'payload_utf8': payload.decode('utf-8'), **asdict(orden)})

    def aplicar(self, orden):
        self.estados[orden.dispositivo] = orden.estado

    def cerrar(self):
        pass
