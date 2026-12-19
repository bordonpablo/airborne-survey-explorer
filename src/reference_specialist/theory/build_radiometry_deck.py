"""
Build radiometry_theory_deck.html: a slide deck about the radiometric correction chain and the GammAn processing.

What it does: takes the look and the navigation of the magnetic deck (theory_deck.html), crops a few figures of the
specialist's course (Wackerle, Geointrepid, 2014) from the PDF, computes a handful of numbers from the specialist's
Nisleg radiometric data (Radiometrics.dat) and writes ONE self-contained file (no internet, no server).

The slides are in radiometry_deck_template.html (edit that file to change the text). Run this script again after
editing it, or after changing the figure list below.

Needs PyMuPDF (pip install pymupdf), which is NOT a dependency of the project; only this script uses it.

Input : docs/material/wackerle material presentations/Airborne_Mag_Rad_Training_Course_Introduction.pdf
        data/reference/Nisleg/Radiometrics.dat + .ddf   (not in git)
        src/reference_specialist/theory/theory_deck.html       (only its CSS)
Output: src/reference_specialist/theory/radiometry_theory_deck.html

Usage (from the project root):
    python src/reference_specialist/theory/build_radiometry_deck.py
"""
import base64
import io
import json
import re
import sys
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

from src.reference_specialist.specialist_maps.plot_specialist_magnetics import read_dat, normalise_ids, REF_ROOT

HERE = Path(__file__).resolve().parent
COURSE = PROJECT_ROOT / 'docs' / 'material' / 'wackerle material presentations' / 'Airborne_Mag_Rad_Training_Course_Introduction.pdf'
BOOK = 'Curso de Wackerle (Geointrepid, 2014)'
ALT_LIMIT_M = 160.0
ALT_BINS = np.arange(40, 231, 10)

# key: (page 1-based, (x0, y0, x1, y1) in PDF points of a 720 x 540 page, label)
FIGS = {
    'rad_spec':    (136, (70, 80, 660, 490), 'diap. 136'),
    'rad_smooth1': (165, (25, 58, 700, 475), 'diap. 165'),
    'rad_smooth2': (166, (25, 58, 700, 475), 'diap. 166'),
    'rad_fsa':     (154, (18, 35, 240, 495), 'diap. 154'),
}


def crop_figures() -> dict:
    import pymupdf
    from PIL import Image
    doc = pymupdf.open(str(COURSE))
    out = {}
    for key, (page, rect, label) in FIGS.items():
        pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(2.2, 2.2), clip=pymupdf.Rect(*rect))
        im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=86, optimize=True)
        out[key] = dict(src='data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode('ascii'),
                        w=im.size[0], h=im.size[1], label=label, book=BOOK)
        print(f"  figure {key}: page {page}, {im.size[0]}x{im.size[1]}, {len(buf.getvalue()) / 1000:.0f} kB")
    return out


def data_facts() -> dict:
    """Numbers measured in the specialist's Nisleg radiometric data, used by the last slides."""
    df = normalise_ids(read_dat(REF_ROOT / 'Nisleg' / 'Radiometrics.dat', REF_ROOT / 'Nisleg' / 'Radiometrics.ddf'))
    h = dict(alt=[], raw=[], corr=[])
    mr, mc = df.Pot_raw.median(), df.Pot_corr.median()
    for lo in ALT_BINS[:-1]:
        s = df[(df.Rad_Alt >= lo) & (df.Rad_Alt < lo + 10)]
        if len(s) < 150:
            continue
        h['alt'].append(float(lo + 5))
        h['raw'].append(round(float(s.Pot_raw.median() / mr * 100 - 100), 1))
        h['corr'].append(round(float(s.Pot_corr.median() / mc * 100 - 100), 1))
    return dict(
        n_points=int(len(df)), n_lines=int(df.Line.nunique()), n_flights=int(df.Flight.nunique()),
        alt_median=float(df.Rad_Alt.median()), pct_over=float((df.Rad_Alt > ALT_LIMIT_M).mean() * 100),
        u_zero_pct=float((df.Ura_corr <= 1e-9).mean() * 100), u_level_neg_pct=float((df.Ura_level < 0).mean() * 100),
        despike={k: float(((df[b] - df[a]).abs() > 1e-6).mean() * 100) for k, (a, b) in
                 dict(K=('Pot_corr', 'Pot_corr_clean'), U=('Ura_corr', 'Ura_corr_clean'), Th=('Tho_corr', 'Tho_corr_clean')).items()},
        corr_alt={c: round(float(df[c].corr(df.Rad_Alt)), 2) for c in
                  ['Pot_raw', 'Pot_corr', 'Ura_raw', 'Ura_corr', 'Tho_raw', 'Tho_corr', 'Tot_raw', 'Tot_corr']},
        k_median=[round(float(mr), 1), round(float(mc), 2)], height_k=h)


def main() -> None:
    deck = (HERE / 'theory_deck.html').read_text(encoding='utf-8', errors='replace')
    css = re.search(r'<style>(.*?)</style>', deck, re.S).group(1)
    print('Cropping figures of the course ...')
    imgs = crop_figures()
    print('Reading the specialist data ...')
    facts = data_facts()
    tpl = (HERE / 'radiometry_deck_template.html').read_text(encoding='utf-8')
    html = (tpl.replace('/*__STYLE__*/', css).replace('/*__IMG__*/null', json.dumps(imgs, separators=(',', ':')))
            .replace('/*__FACTS__*/null', json.dumps(facts, separators=(',', ':'))))
    out = HERE / 'radiometry_theory_deck.html'
    out.write_text(html, encoding='utf-8')
    print(f"Saved: {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == '__main__':
    main()
