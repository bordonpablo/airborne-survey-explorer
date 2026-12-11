"""
The colour scale used by every map of the project.

Blue = low values, then green, yellow, orange, red and magenta = high values. One scale for all
maps (M2 corrections, specialist reference maps, QGIS styles), so a colour always means the same
thing: "low" or "high" within the range of that map.

Use:
    from src.utils.colormaps import SURVEY_CMAP
    ax.scatter(x, y, c=values, cmap=SURVEY_CMAP, vmin=vmin, vmax=vmax)
"""

from matplotlib.colors import LinearSegmentedColormap

SURVEY_CMAP = LinearSegmentedColormap.from_list(
    'survey', ['#2f3fc4', '#1e90d8', '#21b36b', '#a6d93a', '#f7e51c', '#f7a21b', '#e8341c', '#d11f6b', '#b0179e'])
