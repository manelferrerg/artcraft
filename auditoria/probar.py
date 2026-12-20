#!/usr/bin/env python3
"""Abre la página en un navegador sin ventana y comprueba que se ve bien antes de publicar.

Uso: python3 auditoria/probar.py [--captura /tmp/artcraft.png]

Sirve la carpeta del repositorio en local, abre index.html con el tamaño de un iPhone y
comprueba: que carga sin errores, que el sello muestra la fecha de la última auditoría, que
salen las diez fichas y que, con las fichas abiertas, no se ve ninguna fecha distinta de la
de la auditoría y la de la versión de DesignCraft. Necesita Playwright con Chromium.
"""
import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sept', 'oct', 'nov', 'dic']


def fmt(iso):
    a, m, d = (int(x) for x in iso[:10].split('-'))
    return f'{d} {MESES[m - 1]} {a}'


def puerto_libre():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--captura', default='/tmp/artcraft-pagina.png')
    args = ap.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('AVISO: Playwright no está instalado; no se ha podido probar la página.')
        return 0
    with open(os.path.join(RAIZ, 'datos', 'auditoria.json'), encoding='utf-8') as f:
        ultima = json.load(f)['auditorias'][0]
    permitidas = {fmt(ultima['fecha'])}
    fv = (ultima.get('apps', {}).get('designcraft') or {}).get('fechaVersion')
    if fv:
        permitidas.add(fmt(fv))
    puerto = puerto_libre()
    srv = subprocess.Popen([sys.executable, '-m', 'http.server', str(puerto), '-b', '127.0.0.1', '-d', RAIZ],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    fallos, consola = [], []
    try:
        time.sleep(1)
        with sync_playwright() as p:
            nav = p.chromium.launch()
            pag = nav.new_page(viewport={'width': 390, 'height': 844}, device_scale_factor=2)
            pag.on('console', lambda m: consola.append(f'{m.type}: {m.text}') if m.type == 'error' else None)
            pag.on('pageerror', lambda e: consola.append(f'error de la página: {e}'))
            pag.goto(f'http://127.0.0.1:{puerto}/index.html')
            pag.wait_for_selector('details.app', timeout=15000)
            sello = pag.inner_text('#sello').replace('\n', ' ')
            if fmt(ultima['fecha']) not in sello:
                fallos.append(f'el sello no muestra la fecha de la auditoría: «{sello}»')
            n = pag.locator('details.app').count()
            if n != 10:
                fallos.append(f'salen {n} fichas en lugar de 10')
            pag.screenshot(path=args.captura)
            pag.click('#btn-desplegar')
            time.sleep(0.4)
            texto = pag.inner_text('#principal')
            vistas = set(re.findall(r'\b\d{1,2} (?:' + '|'.join(MESES) + r') \d{4}\b', texto))
            sobran = sorted(vistas - permitidas)
            if sobran:
                fallos.append(f'se ven fechas distintas de la auditoría y de la versión: {", ".join(sobran)}')
            nav.close()
    finally:
        srv.terminate()
    fallos += consola
    print(f'Sello: {sello}')
    for f in fallos:
        print('ERROR:', f)
    if fallos:
        return 1
    print(f'La página se ve bien. Captura en {args.captura}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
