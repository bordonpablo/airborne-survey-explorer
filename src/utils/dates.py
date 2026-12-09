"""
Parsing of flight-day folder names.

Each survey names its day folders differently:
    Mongolia 2022   : '22.04.2022'                 (DD.MM.YYYY)
    Mandalgobi 2019 : '2019-04-22'                 (YYYY-MM-DD)
                      '2019-05-07-Wiederholung'    (date + free-text suffix for repeated flights)

The date matters geophysically: the IGRF main field drifts ~100 nT/year (secular
variation), so the flight date must be read correctly to evaluate the model.
"""

import re
from datetime import datetime

_DMY = re.compile(r'(\d{2})\.(\d{2})\.(\d{4})')
_YMD = re.compile(r'(\d{4})-(\d{2})-(\d{2})')


def parse_flight_date(folder_name: str) -> datetime:
    """
    Extract the date from a flight-day folder name.

    Accepts 'DD.MM.YYYY' and 'YYYY-MM-DD', with or without a trailing suffix
    (e.g. '2019-05-07-Wiederholung' -> 2019-05-07).

    Raises ValueError if the name contains no recognisable date.
    """
    name = str(folder_name)
    m = _DMY.search(name)
    if m:
        day, month, year = m.groups()
        return datetime(int(year), int(month), int(day))
    m = _YMD.search(name)
    if m:
        year, month, day = m.groups()
        return datetime(int(year), int(month), int(day))
    raise ValueError(f"No date (DD.MM.YYYY or YYYY-MM-DD) found in folder name {folder_name!r}")
