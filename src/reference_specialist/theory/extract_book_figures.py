"""Recorta figuras del libro de Reeves (Aeromagnetic Surveys) y del curso del especialista (Wackerle, Geointrepid, 2014)
para las diapositivas de la teoría.

Qué hace: abre el PDF, recorta cada figura de su página (rectángulo en puntos PDF, A4 = 595 x 842)
y escribe todas las imágenes, en base64, dentro de un bloque marcado de theory_deck.html
(entre /*IMG:START*/ y /*IMG:END*/). Así la presentación sigue siendo un archivo autónomo.

Se ejecuta a mano solo cuando se cambia la lista FIGS. Necesita PyMuPDF (pip install pymupdf),
que no es dependencia del proyecto.

Uso:
    python src/reference_specialist/theory/extract_book_figures.py <Reeves.pdf> <Airborne_Mag_Rad_Training_Course_Introduction.pdf>
    ... --preview <carpeta>   (guarda los PNG para revisarlos)
"""
import argparse
import base64
import io
import json
import re
from pathlib import Path

import pymupdf
from PIL import Image

# clave: (página 1-based, (x0, y0, x1, y1) en puntos, figura en el libro)
# Las claves que empiezan por 'wk_' son del curso (páginas de 720 x 540 pt); el resto, de Reeves.
FIGS = {
    'dipole':   (8,   (54, 48, 528, 324),   'Fig. 1.2'),
    'vector':   (8,   (120, 522, 540, 720), 'Fig. 1.3'),
    'weeks':    (11,  (60, 198, 528, 354),  'Fig. 1.7'),
    'projection': (16, (168, 588, 540, 744), 'Fig. 1.14a'),
    'bilobal':  (17,  (14, 564, 372, 715),  'Fig. 1.15'),
    'suscept':  (27,  (80, 52, 542, 658),   'Fig. 2.6'),
    'attitude': (40,  (120, 64, 480, 238),  'Fig. 3.4'),
    'compens':  (41,  (125, 76, 533, 340),  'Fig. 3.5'),
    'clover':   (42,  (250, 64, 526, 334),  'Fig. 3.6'),
    'wavelen':  (56,  (74, 82, 542, 322),   'Fig. 4.2'),
    'tieline':  (69,  (108, 378, 528, 658), 'Fig. 5.2'),
    'micro':    (70,  (77, 474, 337, 690),  'Fig. 5.3'),
    'images':   (92,  (74, 90, 542, 608),   'Fig. 6.7'),
    'dyke':     (120, (66, 70, 528, 634),   'Fig. 8.10'),
    'envelope': (141, (71, 70, 353, 274),   'Fig. 10.4'),
    'signat':   (143, (76, 54, 526, 382),   'Fig. 10.6'),
    # curso del especialista (Introduction, 191 diapositivas)
    'wk_pole':    (49,  (398, 52, 684, 455),  'diap. 49'),
    'wk_equator': (51,  (398, 52, 684, 455),  'diap. 51'),
    'wk_day':     (41,  (27, 185, 693, 420),  'diap. 41'),
    'wk_storm':   (42,  (27, 185, 693, 435),  'diap. 42'),
    'wk_next':    (43,  (27, 185, 693, 430),  'diap. 43'),
    'wk_dmap0':   (45,  (36, 42, 684, 495),   'diap. 45'),
    'wk_dmap1':   (46,  (36, 42, 684, 495),   'diap. 46'),
    'wk_comp':    (87,  (10, 32, 706, 505),   'diap. 87'),
    'wk_rtnoise': (91,  (36, 42, 470, 485),   'diap. 91'),
    'wk_head':    (95,  (146, 34, 570, 420),  'diap. 95'),
    'wk_c0':      (98,  (212, 42, 684, 500),  'diap. 98'),
    'wk_c1':      (99,  (212, 42, 684, 500),  'diap. 99'),
    'wk_c2':      (100, (212, 42, 684, 500),  'diap. 100'),
    'wk_c3':      (101, (212, 42, 684, 500),  'diap. 101'),
    'wk_c4':      (174, (212, 42, 684, 500),  'diap. 174'),
    'wk_c5':      (179, (212, 42, 684, 500),  'diap. 179'),
    'wk_mcorr':   (177, (212, 42, 684, 500),  'diap. 177'),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pdf', help='Reeves, Aeromagnetic Surveys')
    ap.add_argument('course', help='curso del especialista (Introduction)')
    ap.add_argument('--deck', default=str(Path(__file__).with_name('theory_deck.html')))
    ap.add_argument('--preview', default=None)
    ap.add_argument('--dpi', type=int, default=110)
    a = ap.parse_args()

    docs = {'reeves': pymupdf.open(a.pdf), 'wk': pymupdf.open(a.course)}
    out = {}
    for key, (page, rect, label) in FIGS.items():
        doc = docs['wk' if key.startswith('wk_') else 'reeves']
        pix = doc[page - 1].get_pixmap(dpi=a.dpi, clip=pymupdf.Rect(*rect))
        img = Image.open(io.BytesIO(pix.tobytes('png'))).convert('RGB')
        if a.preview:
            Path(a.preview).mkdir(parents=True, exist_ok=True)
            img.save(Path(a.preview) / f'{key}.png')
        buf = io.BytesIO()
        img.save(buf, 'JPEG', quality=80, optimize=True)
        out[key] = {'src': 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode(),
                    'w': img.width, 'h': img.height, 'label': label,
                    'book': 'Curso de Wackerle (Geointrepid, 2014)' if key.startswith('wk_') else 'Reeves, <i>Aeromagnetic Surveys</i>'}
        print(f'{key}: {label} página {page}, {img.width}x{img.height}, {len(buf.getvalue()) // 1024} kB')

    block = '/*IMG:START*/\nconst IMG = ' + json.dumps(out, ensure_ascii=False) + ';\n/*IMG:END*/'
    deck = Path(a.deck)
    html = deck.read_text(encoding='utf-8')
    if '/*IMG:START*/' in html:
        html = re.sub(r'/\*IMG:START\*/.*?/\*IMG:END\*/', lambda m: block, html, flags=re.S)
    else:
        html = html.replace("const AC = ", block + "\nconst AC = ", 1)
    deck.write_text(html, encoding='utf-8')
    print('escrito en', deck)


if __name__ == '__main__':
    main()
