"""Menú para ejecutar individualmente pruebas de escenarios y de límites."""
import sys
import unittest

import pruebas_escenarios
import pruebas_limite


SUITES = (
    ('Escenarios', pruebas_escenarios, (
        pruebas_escenarios.PruebaBase,
        pruebas_escenarios.MatrizDiapositivas,
        pruebas_escenarios.TamanioMaximo,
        pruebas_escenarios.VelocidadMaxima,
        pruebas_escenarios.VelocidadSegunTamanio,
        pruebas_escenarios.CasaDomotica,
    )),
    ('Límites', pruebas_limite, (
        pruebas_limite.ProtocoloLimite,
        pruebas_limite.CuelloDeBotella,
        pruebas_limite.SobrecargaExtrema,
    )),
)


def catalogo():
    pruebas = []
    for suite, _, clases in SUITES:
        for clase in clases:
            for metodo in unittest.defaultTestLoader.getTestCaseNames(clase):
                descripcion = metodo.removeprefix('test_').replace('_', ' ')
                pruebas.append((suite, clase, metodo, descripcion))
    return pruebas


def analizar_seleccion(texto, cantidad):
    texto = texto.strip().lower()
    if texto in ('todas', 'todos', 'all'):
        return list(range(1, cantidad + 1))
    if not texto:
        raise ValueError('Escribe un número, una lista separada por comas o "todas"')
    partes = texto.split(',')
    if any(not parte.strip().isdigit() for parte in partes):
        raise ValueError('Usa números separados por comas, por ejemplo: 3,1,7')
    numeros = [int(parte.strip()) for parte in partes]
    if any(numero < 1 or numero > cantidad for numero in numeros):
        raise ValueError(f'Cada número debe estar entre 1 y {cantidad}')
    return numeros


def mostrar_menu(pruebas):
    inicio = 1
    for nombre, _, clases in SUITES:
        fin = inicio + sum(len(unittest.defaultTestLoader.getTestCaseNames(c)) for c in clases)
        if nombre == 'Escenarios':
            contexto = 'base, matriz de diapositivas, tamaños, velocidades y casa domótica'
        else:
            contexto = 'fronteras MQTT, cuellos de botella y sobrecarga'
        print(f'\n{nombre} ({contexto})')
        for numero in range(inicio, fin):
            _, clase, metodo, descripcion = pruebas[numero - 1]
            print(f'  {numero:2}. {clase.__name__}: {descripcion}')
        inicio = fin


def main():
    pruebas = catalogo()
    mostrar_menu(pruebas)
    while True:
        try:
            respuesta = input(
                f'\nNúmero de prueba, lista en orden (ej. 3,1,7) o "todas" '
                f'(1-{len(pruebas)}): ')
        except (EOFError, KeyboardInterrupt):
            print()
            return 130
        if respuesta.strip().lower() in ('q', 'salir'):
            return 0
        try:
            seleccion = analizar_seleccion(respuesta, len(pruebas))
            break
        except ValueError as error:
            print(f'Selección inválida: {error}')

    correctas = 0
    fallidas = 0
    for numero in seleccion:
        suite, clase, metodo, descripcion = pruebas[numero - 1]
        print(f'\n[{numero}] {suite} / {clase.__name__}: {descripcion}')
        resultado = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(clase(metodo))
        if resultado.wasSuccessful():
            correctas += 1
        else:
            fallidas += 1

    print(f'\nResumen: {correctas} correctas, {fallidas} fallidas.')
    return 1 if fallidas else 0


if __name__ == '__main__':
    raise SystemExit(main())
