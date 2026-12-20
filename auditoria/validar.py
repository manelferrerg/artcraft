#!/usr/bin/env python3
"""Comprueba datos/auditoria.json antes de publicarlo.

Uso: python3 auditoria/validar.py        (sale con código 1 si hay errores)

Comprueba la forma de los datos, que la auditoría más reciente esté completa y que sus
textos no traigan fechas sueltas: la página solo debe mostrar la fecha de la auditoría y la
fecha de publicación de la versión de DesignCraft.
"""
import json
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVO = os.path.join(RAIZ, 'datos', 'auditoria.json')

APPS = ['designcraft', 'vectorcraft', 'photocraft', 'pdfcraft', 'lightcraft',
        'filmcraft', 'effectcraft', 'anicraft', 'texturecraft', 'materialcraft']
REQUISITOS = {
    'designcraft': ['pdfx', 'fogra', 'cmyk', 'sobre', 'sangrado', 'pantone', 'graficos', 'idiomas',
                    'composicion', 'imprenta', 'mac'],
    'vectorcraft': ['ai_abrir', 'ai_guardar', 'pdfx', 'pantone', 'psd', 'mac', 'cmyk', 'sobre', 'idiomas'],
    'photocraft': ['psd_guardar', 'rendimiento', 'pantone', 'mac', 'psd_abrir', 'cmyk', 'prueba', 'tiff'],
    'pdfcraft': ['preflight', 'pdfx', 'produccion', 'texto', 'fidelidad', 'mac', 'organizar', 'comentarios'],
}
SENALES = {
    'designcraft': ['beta', 'pdfx', 'fogra', 'idml', 'graficos', 'catalan', 'prueba15'],
    'vectorcraft': ['beta', 'ai', 'pdfx', 'tuyos'], 'photocraft': ['beta', 'psd', 'rend'],
    'pdfcraft': ['preflight', 'produccion', 'beta'], 'lightcraft': ['beta', 'color'],
    'filmcraft': ['prproj', 'beta'], 'effectcraft': ['clientes', 'beta'], 'anicraft': ['pct', 'beta'],
    'texturecraft': ['spp', 'beta'], 'materialcraft': ['pct', 'sbs'],
}
FASES = {'pre-alfa', 'alfa', 'beta', 'estable', None}
ESTADOS = {'si', 'parcial', 'no', 'nd'}
FECHA = re.compile(r'^\d{4}-\d{2}-\d{2}$')
HORA = re.compile(r'^\d{2}:\d{2}$')
MESES = r'(?:ene|enero|feb|febrero|mar|marzo|abr|abril|may|mayo|jun|junio|jul|julio|ago|agosto|sept?|septiembre|oct|octubre|nov|noviembre|dic|diciembre)'
FECHA_EN_TEXTO = re.compile(r'\b\d{1,2}\s+(?:de\s+)?' + MESES + r'\b|\b\d{4}-\d{2}-\d{2}\b', re.I)

errores, avisos = [], []


def error(t):
    errores.append(t)


def textos(x, ruta=''):
    """Todos los textos de un objeto, con su ruta."""
    if isinstance(x, str):
        yield ruta, x
    elif isinstance(x, list):
        for i, y in enumerate(x):
            yield from textos(y, f'{ruta}[{i}]')
    elif isinstance(x, dict):
        for k, y in x.items():
            if k in ('fecha', 'hora', 'fechaVersion'):
                continue
            yield from textos(y, f'{ruta}.{k}' if ruta else k)


def lista_de_textos(v, ruta):
    if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
        error(f'{ruta}: debe ser una lista de textos')


def bloques(v, ruta):
    if not isinstance(v, list):
        return error(f'{ruta}: debe ser una lista de bloques')
    for i, b in enumerate(v):
        r = f'{ruta}[{i}]'
        if not isinstance(b, dict):
            error(f'{r}: cada bloque es un objeto')
        elif 'p' in b or 'tenue' in b:
            if not isinstance(b.get('p', b.get('tenue')), str):
                error(f'{r}: texto no válido')
        elif 'lista' in b:
            lista_de_textos(b['lista'], f'{r}.lista')
        elif 'tabla' in b:
            t = b['tabla']
            if not (isinstance(t, dict) and isinstance(t.get('cabecera'), list) and isinstance(t.get('filas'), list)):
                error(f'{r}: la tabla necesita «cabecera» y «filas»')
            elif any(len(f) != len(t['cabecera']) for f in t['filas']):
                error(f'{r}: cada fila debe tener tantas celdas como la cabecera')
        elif 'aviso' in b:
            if not isinstance(b['aviso'], dict) or not b['aviso'].get('texto'):
                error(f'{r}: el aviso necesita «texto»')
        else:
            error(f'{r}: tipo de bloque desconocido ({", ".join(b)})')


def app(a, d, ruta, completa):
    if not isinstance(d, dict):
        return error(f'{ruta}: falta la ficha')
    if completa and not d.get('version'):
        error(f'{ruta}.version: falta')
    if d.get('fase') not in FASES:
        error(f'{ruta}.fase: «{d.get("fase")}» no es pre-alfa, alfa, beta, estable ni null')
    if d.get('pct') is not None and not (isinstance(d['pct'], int) and 0 <= d['pct'] <= 100):
        error(f'{ruta}.pct: debe ser un entero de 0 a 100 o null')
    for k in ('incAbiertas', 'incCerradas', 'commits7d'):
        if d.get(k) is not None and not isinstance(d[k], int):
            error(f'{ruta}.{k}: debe ser un entero')
    if 'fechaVersion' in d and not (isinstance(d['fechaVersion'], str) and FECHA.match(d['fechaVersion'])):
        error(f'{ruta}.fechaVersion: formato AAAA-MM-DD')
    v = d.get('veredicto')
    if v is not None and not (isinstance(v, dict) and v.get('nivel') in ESTADOS and v.get('texto')):
        error(f'{ruta}.veredicto: necesita «nivel» (si, parcial, no o nd) y «texto»')
    if d.get('fuente') not in (None, 'auditoria', 'doc'):
        error(f'{ruta}.fuente: debe ser «auditoria» o «doc»')
    if 'req' in d:
        req = d['req']
        esperados = REQUISITOS.get(a, [])
        if not isinstance(req, dict):
            error(f'{ruta}.req: debe ser un objeto')
        else:
            for k in esperados:
                e = req.get(k)
                if not isinstance(e, dict) or e.get('estado') not in ESTADOS:
                    error(f'{ruta}.req.{k}: falta o su estado no es si, parcial, no o nd')
            for k in req:
                if k not in esperados:
                    error(f'{ruta}.req.{k}: requisito desconocido')
    elif completa and a in REQUISITOS:
        error(f'{ruta}.req: falta el semáforo')
    for k in ('retos', 'hace'):
        if k in d:
            lista_de_textos(d[k], f'{ruta}.{k}')
    if 'compat' in d:
        bloques(d['compat'], f'{ruta}.compat')
    s = d.get('senales', {})
    if not isinstance(s, dict) or any(k not in SENALES.get(a, []) or not isinstance(x, bool) for k, x in s.items()):
        error(f'{ruta}.senales: solo admite {SENALES.get(a)} con true o false')
    if a == 'designcraft' and completa:
        if not d.get('fechaVersion'):
            error(f'{ruta}.fechaVersion: falta la fecha de publicación de la versión')
        b = d.get('bloqueo')
        if not (isinstance(b, dict) and isinstance(b.get('resuelto'), bool) and b.get('texto')):
            error(f'{ruta}.bloqueo: necesita «resuelto» (true o false) y «texto»')
        p = d.get('problemas')
        if not (isinstance(p, dict) and isinstance(p.get('issue'), int)):
            error(f'{ruta}.problemas: necesita «issue» (número) e «items»')
        else:
            lista_de_textos(p.get('items'), f'{ruta}.problemas.items')


def main():
    try:
        with open(ARCHIVO, encoding='utf-8') as f:
            datos = json.load(f)
    except Exception as e:  # noqa: BLE001
        print(f'ERROR: {ARCHIVO} no se puede leer como JSON: {e}')
        return 1
    if datos.get('formato') != 2:
        error('formato: debe ser 2')
    aud = datos.get('auditorias')
    if not isinstance(aud, list) or not aud:
        error('auditorias: debe ser una lista con al menos una auditoría')
        aud = []
    claves = []
    for i, a in enumerate(aud):
        r = f'auditorias[{i}]'
        if not isinstance(a, dict):
            error(f'{r}: debe ser un objeto')
            continue
        if not (isinstance(a.get('fecha'), str) and FECHA.match(a['fecha'])):
            error(f'{r}.fecha: formato AAAA-MM-DD')
        if 'hora' in a and not (isinstance(a['hora'], str) and HORA.match(a['hora'])):
            error(f'{r}.hora: formato HH:MM')
        if a.get('tipo') not in ('manual', 'automatica'):
            error(f'{r}.tipo: debe ser «manual» o «automatica»')
        if not (isinstance(a.get('conclusion'), str) and a['conclusion'].strip()):
            error(f'{r}.conclusion: falta')
        claves.append(f"{a.get('fecha')} {a.get('hora', '00:00')}")
        completa = (i == 0)
        apps = a.get('apps') or {}
        if completa:
            for k in APPS:
                if k not in apps:
                    error(f'{r}.apps.{k}: falta la ficha')
            s = a.get('suite') or {}
            if not isinstance(s.get('appsWeb'), int) or not s.get('lanzador') or not s.get('otras'):
                error(f'{r}.suite: necesita «appsWeb», «lanzador» y «otras»')
            lista_de_textos(a.get('legal'), f'{r}.legal')
            if not isinstance(a.get('novedades'), list):
                error(f'{r}.novedades: debe ser una lista')
            elif a['novedades']:
                lista_de_textos(a['novedades'], f'{r}.novedades')
            fv = (apps.get('designcraft') or {}).get('fechaVersion')
            if fv and a.get('fecha') and fv > a['fecha']:
                error(f'{r}: la versión de DesignCraft no puede ser posterior a la auditoría')
            for ruta, t in textos(a):
                m = FECHA_EN_TEXTO.search(t)
                if m:
                    error(f'{r}.{ruta}: trae una fecha («{m.group(0)}»). La página solo muestra la fecha '
                          'de la auditoría y la de la versión de DesignCraft: quítala o di «desde la 0.23.0».')
                if re.search(r'<[a-z/!]', t, re.I):
                    error(f'{r}.{ruta}: no admite HTML; usa **negrita** o [texto](https://…)')
        for k, d in apps.items():
            if k not in APPS:
                error(f'{r}.apps.{k}: app desconocida')
            else:
                app(k, d, f'{r}.apps.{k}', completa)
    if claves != sorted(claves, reverse=True):
        error('auditorias: deben ir de la más reciente a la más antigua')
    if len(set(claves)) != len(claves):
        error('auditorias: hay dos con la misma fecha y hora')

    for e in errores:
        print('ERROR:', e)
    for a in avisos:
        print('AVISO:', a)
    if errores:
        print(f'{len(errores)} errores: no publiques hasta corregirlos.')
        return 1
    print(f'datos/auditoria.json es correcto ({len(aud)} auditorías; la última, del {aud[0]["fecha"]}).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
