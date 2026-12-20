#!/usr/bin/env python3
"""Recoge los datos objetivos de GitHub para la auditoría semanal de ArtCraft.

Solo lee: no escribe en la página ni en datos/. Lo usa la auditoría de los lunes (o una
auditoría pedida a mano) como punto de partida; quien audita revisa estos datos, los
contrasta y escribe datos/auditoria.json.

Fuentes (todas públicas, sin credenciales):
  - git ls-remote / git fetch de los repositorios de storytold (versiones, fechas, commits,
    si un arreglo está integrado en main);
  - raw.githubusercontent.com (hoja de ruta ROADMAP.md de cada app);
  - la API de búsqueda de GitHub sin autenticar (incidencias y PR), con 7 s entre llamadas.

Uso:
  python3 auditoria/recoger.py                 # «desde» = fecha de la última auditoría
  python3 auditoria/recoger.py --desde 2026-12-06 --salida /tmp/hechos.json

Si un dato no se puede leer, el campo queda en null y se anota en «avisos»: nunca se inventa.
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

ORG = 'storytold'
APPS = ['designcraft', 'vectorcraft', 'photocraft', 'pdfcraft', 'lightcraft',
        'filmcraft', 'effectcraft', 'anicraft', 'texturecraft', 'materialcraft']
LANZADOR = 'craft-launcher'
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCHIVO_AUDITORIA = os.path.join(RAIZ, 'datos', 'auditoria.json')
PAUSA_BUSQUEDA = 7.0  # la búsqueda sin autenticar admite unas 10 llamadas por minuto

FASES = {
    'pre-alpha': 'pre-alfa', 'pre alpha': 'pre-alfa', 'prealpha': 'pre-alfa',
    'alpha': 'alfa', 'early alpha': 'alfa', 'late alpha': 'alfa',
    'beta': 'beta', 'early beta': 'beta', 'open beta': 'beta', 'public beta': 'beta',
    'stable': 'estable', 'release': 'estable', 'released': 'estable', 'ga': 'estable', '1.0': 'estable',
}
# Temas de imprenta que la auditoría vigila en las incidencias nuevas de DesignCraft.
# La búsqueda admite como mucho cinco operadores por consulta.
TEMAS = [
    ('PDF/X, color y salida', 'PDF/X OR FOGRA OR CMYK OR overprint OR Pantone OR "output intent"'),
    ('IDML, INDD e InDesign', 'IDML OR INDD OR InDesign OR ".ai" OR EPS OR PSD'),
    ('Idiomas y Mac', 'Catalan OR Spanish OR hyphenation OR spellcheck OR Monterey OR Intel'),
]

avisos = []
_ultima_busqueda = [0.0]


def aviso(texto):
    avisos.append(texto)
    print('  aviso:', texto, file=sys.stderr)


def ejecutar(cmd, cwd=None, timeout=600):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_LFS_SKIP_SMUDGE='1'))
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])}…: {r.stderr.strip()[:300]}")
    return r.stdout


def pedir(url, intentos=3):
    ultimo = ''
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={
                'User-Agent': 'artcraft-seguimiento (auditoria semanal)',
                'Accept': 'application/vnd.github+json'})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            ultimo = f'HTTP {e.code}'
            if e.code == 404:
                return None
            if e.code in (403, 429):
                time.sleep(65)  # límite de la búsqueda: esperar a que se renueve
                continue
            time.sleep(3 * (i + 1))
        except Exception as e:  # noqa: BLE001
            ultimo = str(e)[:200]
            time.sleep(3 * (i + 1))
    raise RuntimeError(f'{url}: {ultimo}')


def buscar(q, por_pagina=30, tipo='issues', pagina=1):
    espera = PAUSA_BUSQUEDA - (time.time() - _ultima_busqueda[0])
    if espera > 0:
        time.sleep(espera)
    url = (f'https://api.github.com/search/{tipo}?q={urllib.parse.quote(q, safe=":/+")}'
           f'&per_page={por_pagina}&page={pagina}')
    try:
        texto = pedir(url)
    finally:
        _ultima_busqueda[0] = time.time()
    if texto is None:
        raise RuntimeError(f'búsqueda sin respuesta: {q}')
    datos = json.loads(texto)
    if 'items' not in datos:
        raise RuntimeError(f'búsqueda rechazada: {q}: {str(datos)[:200]}')
    return datos


def resumen_item(i, cuerpo=0):
    r = {'numero': i['number'], 'estado': i['state'], 'titulo': i['title'],
         'creada': i['created_at'][:10], 'cerrada': (i.get('closed_at') or '')[:10] or None,
         'actualizada': i['updated_at'][:10]}
    if i.get('pull_request') is not None:
        r['integrado_el'] = (i['pull_request'].get('merged_at') or '')[:10] or None
    if cuerpo:
        r['cuerpo'] = (i.get('body') or '')[:cuerpo]
    return r


# ------------------------------------------------------------------ git

def url_repo(repo):
    return f'https://github.com/{ORG}/{repo}'


def version_de(etiqueta):
    m = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', etiqueta)
    return tuple(int(x) for x in m.groups()) if m else None


def leer_etiquetas(repo):
    salida = ejecutar(['git', 'ls-remote', '--tags', '--refs', url_repo(repo)], timeout=180)
    estables, nocturnas = [], []
    for linea in salida.splitlines():
        partes = linea.split('\trefs/tags/')
        if len(partes) != 2:
            continue
        etq = partes[1].strip()
        if version_de(etq):
            estables.append(etq)
        elif 'nightly' in etq:
            nocturnas.append(etq)
    estables.sort(key=version_de)
    nocturnas.sort()
    return estables, nocturnas


def fecha_etiqueta(repo, etq, tmp):
    d = os.path.join(tmp, f'{repo}-etq')
    if not os.path.isdir(d):
        ejecutar(['git', 'init', '-q', '--bare', d])
    ejecutar(['git', 'fetch', '-q', '--depth', '1', '--filter=tree:0', url_repo(repo),
              f'refs/tags/{etq}:refs/tags/{etq}'], cwd=d, timeout=300)
    return ejecutar(['git', 'log', '-1', '--format=%cI', etq], cwd=d).strip()


def historia_main(repo, desde, tmp):
    """Clon sin archivos (solo commits) de la rama principal desde una fecha."""
    d = os.path.join(tmp, f'{repo}-main')
    if os.path.isdir(d):
        shutil.rmtree(d)
    ejecutar(['git', 'clone', '-q', '--bare', '--filter=tree:0', f'--shallow-since={desde}',
              url_repo(repo), d], timeout=900)
    return d


def contar_commits(d, desde):
    return int(ejecutar(['git', 'rev-list', '--count', f'--since={desde}', 'HEAD'], cwd=d).strip())


def commits_que_citan(d, numero, desde):
    salida = ejecutar(['git', 'log', '--format=%h %cs %s', f'--since={desde}', '-E',
                       f'--grep=#{numero}([^0-9]|$)', 'HEAD'], cwd=d)
    return [l for l in salida.splitlines() if l.strip()][:8]


# --------------------------------------------------------- hoja de ruta

def leer_hoja_de_ruta(repo, desde):
    md = pedir(f'https://raw.githubusercontent.com/{ORG}/{repo}/main/ROADMAP.md')
    if md is None:
        return {'existe': False}
    r = {'existe': True, 'fase': None, 'fase_leida': None, 'linea_fase': None, 'pct': None,
         'pct_revisado': None, 'ultima_actualizacion': None, 'novedades': []}
    mf = re.search(r'^[>\s*_-]*Stage:\s*\**\s*([A-Za-z0-9][A-Za-z0-9. -]*?)\s*(?:\*\*|\(|·|\||;|,|$)', md, re.I | re.M)
    if mf:
        r['fase_leida'] = mf.group(1).strip()
        r['fase'] = FASES.get(r['fase_leida'].lower(), f'sin reconocer: {r["fase_leida"]}')
        inicio = md.rfind('\n', 0, mf.start()) + 1
        fin = md.find('\n', mf.end())
        r['linea_fase'] = re.sub(r'\*\*', '', md[inicio:fin if fin > 0 else None]).strip()[:500]
    for linea in md.splitlines():
        t = linea.strip()
        if t.startswith('|'):
            celdas = [c.strip() for c in t.split('|')[1:-1]]
            if len(celdas) >= 2 and re.search(r'ready[ -]for[ -]real[ -]work', celdas[0], re.I):
                m = re.search(r'(\d{1,3})(?:[.,]\d+)?\s*%', celdas[1])
                if m:
                    r['pct'] = int(m.group(1))
                    break
    if r['pct'] is None:
        m = re.search(r'ready[ -]for[ -]real[ -]work[^\n%]{0,40}?(\d{1,3})(?:[.,]\d+)?\s*%', md, re.I)
        if m:
            r['pct'] = int(m.group(1))
    m = re.search(r'Last reviewed:\**\s*(\d{4}-\d{2}-\d{2})', md, re.I)
    if m:
        r['pct_revisado'] = m.group(1)
    m = re.search(r'Last updated:\**\s*(\d{4}-\d{2}-\d{2})', md, re.I)
    if m:
        r['ultima_actualizacion'] = m.group(1)
    for linea in md.splitlines()[:400]:
        m = re.match(r'\s*[-*]\s+\*\*(\d{4}-\d{2}-\d{2})\*\*\s*[·:–-]?\s*(.*)', linea)
        if m and m.group(1) >= desde:
            r['novedades'].append(f'{m.group(1)} · {m.group(2)[:400]}')
    r['novedades'] = r['novedades'][:40]
    return r


# ---------------------------------------------------------------- datos

def auditoria_anterior():
    try:
        with open(ARCHIVO_AUDITORIA, encoding='utf-8') as f:
            datos = json.load(f)
        return datos['auditorias'][0]
    except Exception:  # noqa: BLE001
        return None


def incidencias_citadas(anterior):
    """Números #NNN que cita la última auditoría en la ficha de DesignCraft."""
    if not anterior:
        return [], []
    dc = (anterior.get('apps') or {}).get('designcraft') or {}
    texto = json.dumps(dc, ensure_ascii=False)
    prs = sorted({int(n) for n in re.findall(r'PR #(\d{2,5})', texto)})
    todas = sorted({int(n) for n in re.findall(r'#(\d{2,5})', texto)})
    return [n for n in todas if n not in prs], prs


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--desde', help='fecha AAAA-MM-DD; por defecto, la de la última auditoría')
    ap.add_argument('--salida', default='/tmp/hechos-artcraft.json')
    args = ap.parse_args()

    anterior = auditoria_anterior()
    desde = args.desde or (anterior or {}).get('fecha') or (dt.date.today() - dt.timedelta(days=7)).isoformat()
    hace7 = (dt.date.today() - dt.timedelta(days=7)).isoformat()
    tmp = tempfile.mkdtemp(prefix='artcraft-')
    hechos = {'generado': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
              'desde': desde, 'apps': {}, 'lanzador': None, 'designcraft': {},
              'repos_storytold': None, 'avisos': avisos}
    try:
        for repo in APPS + [LANZADOR]:
            print(f'· {repo}', file=sys.stderr)
            a = {}
            try:
                estables, nocturnas = leer_etiquetas(repo)
                if estables:
                    a['version'] = estables[-1].lstrip('v')
                    a['fechaVersion'] = fecha_etiqueta(repo, estables[-1], tmp)[:10]
                    a['versiones_desde'] = [e.lstrip('v') for e in estables
                                            if version_de(e) > version_de(estables[0])][-6:]
                else:
                    a['version'] = None
                    aviso(f'{repo}: no hay etiquetas de versión estable')
                a['ultima_nocturna'] = nocturnas[-1] if nocturnas else None
            except Exception as e:  # noqa: BLE001
                aviso(f'{repo}: no se pudo leer la versión ({e})')
            if repo == LANZADOR:
                hechos['lanzador'] = a
                continue
            try:
                a['hoja_de_ruta'] = leer_hoja_de_ruta(repo, desde)
            except Exception as e:  # noqa: BLE001
                aviso(f'{repo}: no se pudo leer ROADMAP.md ({e})')
            try:
                desde_historia = min(desde, hace7) if repo != 'designcraft' else '2026-10-01'
                d = historia_main(repo, desde_historia, tmp)
                a['commits7d'] = contar_commits(d, hace7)
                a['commits_desde_auditoria'] = contar_commits(d, desde)
                if repo == 'designcraft':
                    hechos['designcraft']['_historia'] = d
            except Exception as e:  # noqa: BLE001
                aviso(f'{repo}: no se pudieron contar los commits ({e})')
            try:
                a['incAbiertas'] = buscar(f'repo:{ORG}/{repo} is:issue is:open', 1)['total_count']
                a['incCerradas'] = buscar(f'repo:{ORG}/{repo} is:issue is:closed', 1)['total_count']
            except Exception as e:  # noqa: BLE001
                aviso(f'{repo}: no se pudieron contar las incidencias ({e})')
            hechos['apps'][repo] = a

        # ---------- DesignCraft a fondo
        dc = hechos['designcraft']
        d = dc.pop('_historia', None)
        citadas, prs = incidencias_citadas(anterior)
        prs = sorted(set(prs) | {241})
        dc['prs'] = {}
        for n in prs:
            info = {'numero': n}
            try:
                items = buscar(f'repo:{ORG}/designcraft is:pr {n}', 10)['items']
                it = next((i for i in items if i['number'] == n), None)
                if it:
                    info.update(resumen_item(it))
            except Exception as e:  # noqa: BLE001
                aviso(f'PR #{n}: no se pudo leer su estado ({e})')
            if d:
                try:
                    info['commits_en_main'] = commits_que_citan(d, n, '2026-10-01')
                    cabeza = ejecutar(['git', 'ls-remote', url_repo('designcraft'), f'refs/pull/{n}/head']).split()
                    if cabeza:
                        info['cabeza'] = cabeza[0][:12]
                        r = subprocess.run(['git', 'merge-base', '--is-ancestor', cabeza[0], 'HEAD'], cwd=d,
                                           capture_output=True)
                        info['cabeza_en_main'] = (r.returncode == 0)
                except Exception as e:  # noqa: BLE001
                    aviso(f'PR #{n}: no se pudo comprobar si está en main ({e})')
            info['integrado'] = bool(info.get('integrado_el')) or bool(info.get('cabeza_en_main'))
            dc['prs'][str(n)] = info

        dc['incidencias_citadas'] = {}
        for k in range(0, len(citadas), 5):
            grupo = citadas[k:k + 5]
            try:
                items = buscar(f'repo:{ORG}/designcraft is:issue ' + ' OR '.join(map(str, grupo)), 50)['items']
                for n in grupo:
                    it = next((i for i in items if i['number'] == n), None)
                    dc['incidencias_citadas'][str(n)] = resumen_item(it) if it else {'numero': n, 'estado': 'no encontrada'}
            except Exception as e:  # noqa: BLE001
                aviso(f'incidencias {grupo}: no se pudo leer su estado ({e})')
        if d:
            for n in citadas:
                try:
                    c = commits_que_citan(d, n, desde)
                    if c and str(n) in dc['incidencias_citadas']:
                        dc['incidencias_citadas'][str(n)]['commits_desde_auditoria'] = c
                except Exception as e:  # noqa: BLE001
                    aviso(f'#{n}: no se pudieron buscar sus commits ({e})')

        dc['nuevas_por_tema'] = {}
        for nombre, q in TEMAS:
            try:
                r = buscar(f'repo:{ORG}/designcraft is:issue created:>={desde} {q}', 30)
                dc['nuevas_por_tema'][nombre] = {'total': r['total_count'],
                                                 'muestra': [resumen_item(i) for i in r['items']]}
            except Exception as e:  # noqa: BLE001
                aviso(f'tema «{nombre}»: no se pudo buscar ({e})')
        try:
            r = buscar(f'repo:{ORG}/designcraft is:issue is:closed closed:>={desde}', 1)
            dc['cerradas_desde_auditoria'] = r['total_count']
            r = buscar(f'repo:{ORG}/designcraft is:issue created:>={desde}', 1)
            dc['abiertas_desde_auditoria'] = r['total_count']
        except Exception as e:  # noqa: BLE001
            aviso(f'no se pudieron contar las incidencias desde {desde} ({e})')
        try:
            r = buscar(f'repo:{ORG}/designcraft is:issue in:title "Check here first"', 10)
            if r['items']:
                ultima = max(r['items'], key=lambda i: i['created_at'])
                dc['problemas_conocidos'] = resumen_item(ultima, cuerpo=12000)
        except Exception as e:  # noqa: BLE001
            aviso(f'no se pudo leer la lista de problemas conocidos ({e})')

        # ---------- repositorios de la organización
        try:
            r = buscar(f'org:{ORG}', 100, tipo='repositories')
            repos = sorted(r['items'], key=lambda x: x['name'])
            hechos['repos_storytold'] = {
                'total': r['total_count'],
                'nuevos_desde_auditoria': [x['name'] for x in repos if x['created_at'][:10] >= desde]}
        except Exception as e:  # noqa: BLE001
            aviso(f'no se pudo leer la lista de repositorios de {ORG} ({e})')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    with open(args.salida, 'w', encoding='utf-8') as f:
        json.dump(hechos, f, ensure_ascii=False, indent=1)
    print(f'Datos guardados en {args.salida} ({len(avisos)} avisos).', file=sys.stderr)


if __name__ == '__main__':
    main()
