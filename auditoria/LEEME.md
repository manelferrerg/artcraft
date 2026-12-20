# Cómo se audita y se publica esta página

La página https://manelferrerg.github.io/artcraft/ sigue la suite ArtCraft frente a Adobe, sobre todo DesignCraft (el clon de InDesign) para trabajos de imprenta.

## Una sola fuente y una sola fecha

- **Todo lo que muestra la página sale de `datos/auditoria.json`**, y ese archivo solo lo escribe la auditoría: la automática de cada lunes a las 8:00 (hora de Madrid) o una hecha a mano cuando Manel la pide.
- `index.html` solo presenta los datos. No contiene cifras ni textos que caduquen.
- La página muestra una única fecha: la de la auditoría. La única otra fecha permitida es la de **publicación** de la versión de DesignCraft (`fechaVersion`), que es un dato de la app.
- Ningún texto de la auditoría lleva fechas («el 8 de diciembre», «desde el 6 dic»). Se escribe «desde la 0.23.0», «ya», «sigue». Los meses sin día («desde octubre») se admiten.

## Archivos

| Archivo | Qué hace |
| --- | --- |
| `datos/auditoria.json` | Todas las auditorías, la más reciente primero. |
| `index.html` | La página. Lee el JSON al abrirse. |
| `auditoria/recoger.py` | Reúne los datos objetivos de GitHub (versiones, fases, porcentajes, incidencias, arreglos integrados). Solo lee. |
| `auditoria/validar.py` | Comprueba el JSON antes de publicar. Si falla, no se publica. |
| `auditoria/probar.py` | Abre la página en un navegador sin ventana y comprueba que se ve bien y que no aparecen fechas sueltas. |

## Procedimiento de cada auditoría

1. `python3 auditoria/recoger.py --salida /tmp/hechos.json` (tarda unos 5 minutos: la búsqueda de GitHub sin credenciales admite unas 10 consultas por minuto).
2. Leer los hechos y la auditoría anterior (`auditorias[0]`). Contrastar:
   - **DesignCraft:** versión publicada en GitHub Releases y su fecha de publicación (no la de la etiqueta: la etiqueta puede llevar horas de adelanto); fase, porcentaje y distancia a la alfa y la beta en `ROADMAP.md` y `docs/roadmap.md`; carencias en `docs/gaps.md` y `docs/file-format-parity.md`; notas de la versión nueva; estado de cada incidencia que cita la auditoría y de los PR vigilados (#241, #459…). **Una incidencia cerrada no prueba que el fallo esté resuelto:** hay que ver el arreglo integrado en `main` y, mejor, en la versión publicada.
   - **Incidencias nuevas** sobre PDF/X, color, FOGRA, Pantone, sobreimpresión, IDML/INDD, gráficos colocados, castellano/catalán y Mac Intel.
   - **Lista «Check here first: known issues»** más reciente.
   - **Resto de la suite:** versión, fase y porcentaje de cada app según su `ROADMAP.md` (o su README si no tiene hoja de ruta).
   - **Web de ArtCraft** (número de apps, versión del lanzador) y **prensa de la última semana**, sobre todo cualquier acción legal de Adobe.
3. Escribir una auditoría nueva al principio de `auditorias`, completa: se revisan **todos** los textos; nada se copia de la anterior sin comprobarlo. Si algo no se puede comprobar esa semana, se dice en `novedades`.
4. `python3 auditoria/validar.py` y `python3 auditoria/probar.py`. Corregir hasta que los dos terminen sin errores.
5. Publicar: `git add -A && git commit -m "Auditoría del AAAA-MM-DD" && git push`. GitHub Pages la publica en uno o dos minutos.

En todo momento se distingue lo que el proyecto dice de sí mismo de lo que se ha comprobado.

## Formato de `datos/auditoria.json`

```text
{
  "formato": 2,
  "auditorias": [                      la más reciente primero
    {
      "fecha": "AAAA-MM-DD", "hora": "HH:MM",     hora de Madrid
      "tipo": "automatica" | "manual",
      "conclusion": "Primera frase, que sale en negrita. Resto del veredicto.",
      "novedades": ["Lo más importante de esta auditoría, frente a la anterior", …],
      "suite": {"appsWeb": 17, "lanzador": "0.21.0", "otras": "WordCraft (Word) · …"},
      "legal": ["párrafo", …],
      "apps": {
        "designcraft": {
          "version": "0.23.0", "fechaVersion": "AAAA-MM-DD",     publicación en GitHub Releases
          "fase": "pre-alfa" | "alfa" | "beta" | "estable" | null, "faseTexto": "opcional",
          "pct": 47 | null, "incAbiertas": 1163, "incCerradas": 802, "commits7d": 1043,
          "veredicto": {"nivel": "no" | "parcial" | "si" | "nd", "texto": "No sirve para imprenta"},
          "fuente": "auditoria" | "doc",
          "distancia": "Alfa: … · Beta: …",
          "bloqueo": {"resuelto": false, "texto": "…"},
          "req": {"pdfx": {"estado": "si" | "parcial" | "no" | "nd", "nota": "…"}, …},
          "problemas": {"issue": 3292, "items": ["…"]},
          "retos": ["…"], "hace": ["…"],
          "compat": [bloques],
          "senales": {"beta": false, …}
        },
        … las otras nueve apps, con los campos que tengan
      }
    }
  ]
}
```

- Bloques de `compat`: `{"p": "texto"}`, `{"tenue": "texto"}`, `{"titulo": "opcional", "lista": ["…"]}`, `{"tabla": {"cabecera": […], "filas": [[…]]}}` (una celda `"si:SÍ"`, `"parcial:…"` o `"no:NO"` sale como etiqueta de color) y `{"aviso": {"titulo": "…", "texto": "…", "pasos": ["…"]}}`.
- En los textos se puede usar `**negrita**`, `[texto](https://…)`, `#123` (incidencia) y `PR #123`. No se admite HTML.
- Los identificadores de requisitos y señales están en `auditoria/validar.py`.
