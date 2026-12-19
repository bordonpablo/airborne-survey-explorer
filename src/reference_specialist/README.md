# reference_specialist: the specialist's delivery, explained and compared

Everything about the delivery of a processing specialist (Geosoft `.dat`/`.ddf` files): maps of every column of
his chain, the theory behind each correction, interactive results pages, the comparison with our own processing,
and the export of all of it for students.

| Folder | What is in it | Output |
|---|---|---|
| `specialist_maps/` | reader of the Geosoft delivery (used by every other folder), maps and QGIS files of every column | `runs/<campaign>/reference_specialist/magnetics/`, `radiometrics/` |
| `theory/` | theory slides (magnetics in Spanish and English, radiometry in Spanish) and the scripts that help build them | the slides themselves (`*.html` in this folder) |
| `results_pages/` | interactive page of the specialist's chain, step by step (scripts, templates, style, behaviour) | `runs/<campaign>/reference_specialist/chain_corrections*.html` |
| `comparison/` | our processing (M2) against the specialist's, step by step | `runs/<campaign>/comparison_specialist/<run_name>/` |
| `student_export/` | one folder (and a .zip) with the slides and the results pages, as HTML and as PDF | `outputs/material_especialista/` |

All the commands below are run from the project root.

## Input (not in git)

```
data/reference/<area>/magnetics.dat       + magnetics.ddf       (column layout of the fixed-width .dat)
data/reference/<area>/Radiometrics.dat    + Radiometrics.ddf
```

The campaigns and their delivery files are listed in `CAMPAIGNS` at the top of
`specialist_maps/plot_specialist_magnetics.py` (the radiometric script uses the same list). Add an entry to use
another delivery.

## specialist_maps: maps and GIS files of every column

- `plot_specialist_magnetics.py`: magnetics (raw, compensated, diurnal, IGRF removal, heading, levelling...), compared with M2.
- `plot_specialist_radiometrics.py`: radiometrics (K, U, Th, total counts, dose rate: raw, corrected, despiked, levelled), compared with M3.

```powershell
python src/reference_specialist/specialist_maps/plot_specialist_magnetics.py                      # all campaigns
python src/reference_specialist/specialist_maps/plot_specialist_magnetics.py Nisleg_2022
python src/reference_specialist/specialist_maps/plot_specialist_magnetics.py Nisleg_2022 --maps-only   # skip impact and GIS files
python src/reference_specialist/specialist_maps/plot_specialist_radiometrics.py Nisleg_2022             # radiometrics (same options)
```

Output in `runs/<campaign>/reference_specialist/`:

| Folder | Content |
|---|---|
| `magnetics/maps_points/`, `radiometrics/maps_points/` | one map per column, every sample drawn as a point |
| `magnetics/maps_filled/`, `radiometrics/maps_filled/` | the same maps interpolated to a 60 m grid (values between lines are interpolated, not measured) |
| `magnetics/impact/`, `radiometrics/impact/` | difference maps and magnitude table: what each step changes |
| `radiometrics/profiles/` | per line (all stages of the line) and per flight (all lines overlaid), organised by date and flight |
| `magnetics/gis/`, `radiometrics/gis/` | QGIS project and GeoPackages (all columns in one layer, one file per column); the radiometric folder also has one GeoTIFF per column |
| `radiometrics/README.md` | what each radiometric column is and how the data were processed |
| `docs/` | notes about the delivery, kept by hand |

When a campaign has several deliveries (for example Mandalgobi: **RT** = real-time compensation,
**PMC** = post-mission compensation), each folder has one sub-folder per delivery.

All maps and the QGIS styles share one colour scale: blue (low), green, yellow, orange, red, magenta (high).
The limits of each map are the 2nd and 98th percentile, so outliers do not wash out the scale.

## theory: the slides

| Slides | Files | How they are made |
|---|---|---|
| Magnetic correction chain (general, any campaign; 52 slides) | `theory_deck.html` (Spanish), `theory_deck_en.html` (English) | edited by hand, both at once (same slides, same order). Book and course figures: `extract_book_figures.py` (`--deck theory_deck_en.html` for the English one) |
| Radiometry and GammAn (24 slides, Spanish) | `radiometry_theory_deck.html` | `python src/reference_specialist/theory/build_radiometry_deck.py` (texts in `radiometry_deck_template.html`; needs `pip install pymupdf`, not a project dependency) |

Each slide file is self-contained (figures inside): it opens with a double click, no server needed. The last slide
links to the results pages in `runs/` (relative links, so they work while both stay in this repository layout).

## results_pages: the specialist's chain, step by step

```powershell
python src/reference_specialist/results_pages/build_chain_page.py Nisleg_2022
python src/reference_specialist/results_pages/build_chain_page.py Mandalgobi_2019
python src/reference_specialist/results_pages/build_radiometry_chain_page.py Nisleg_2022
```

`build_chain_page.py` writes each magnetic page in Spanish (`<page>.html`) and English (`<page>_en.html`). The page
is assembled from three parts:

- `chain_page_<area>_<lang>.html`: the texts of one campaign in one language (one template per campaign, because
  the chain and the readme differ: Mandalgobi averages the sensors before the heading correction and adds the
  continuation to an idealised drape surface);
- `chain_page_engine.js`: the behaviour, shared, with the fixed texts in both languages; the number of steps comes
  from the data;
- `chain_page.css`: the style, shared.

The chain of each campaign (columns per sensor, columns shared after the average, which step removes the IGRF)
is in `CAMPAIGNS` at the top of `build_chain_page.py`. Mandalgobi has two deliveries, so two pages:
`chain_corrections_RT.html` (real-time compensation) and `chain_corrections_PMC.html` (post-mission compensation,
one more step: the filter of the compensated data).

The radiometric page (Spanish only) has its own template, `radiometry_chain_page_template.html`.

## comparison: our processing against the specialist's

```powershell
python src/reference_specialist/comparison/compare_m02.py                                   # maps and tables, run of config/project.yaml (after M2)
python src/reference_specialist/comparison/build_comparison_page.py Nisleg_2022 [run_name]  # interactive page (template comparison_page_template.html)
python src/reference_specialist/comparison/compare_input_by_line.py Nisleg_2022 [run_name]  # input data, line by line
```

## student_export: the material for students

```powershell
python src/reference_specialist/student_export/export_student_folder.py
```

Copies the slides and the results pages to `outputs/material_especialista/` (and a .zip), each one as HTML and as
PDF, with a start page (`00_LEEME_README.html`). Regenerate the pages first if they changed.

- **HTML**: interactive and offline (data and figures are inside each file). Students unzip the folder and open
  the files in a browser; no server is needed.
- **PDF**: printed by Edge or Chrome in headless mode, every step (and every slide) one after the other. It is the
  version to use where the HTML scripts do not run (previews of Google Drive, Teams, Moodle, e-mail).
