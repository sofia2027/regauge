"""Complete the flow record of a river gauge with the help of its neighbours."""

import gaugelink as _gl

from . import loading as _loading
from .completing import at, complete
from .filling import fill
from .finding import gauges
from .record import Record

__version__ = "0.1.0"
__all__ = ["Record", "at", "citation", "complete", "fill", "gauges"]


def citation(record: Record | None = None) -> None:
    """Print what to cite when you publish something made with regauge.

    With a ``record``, the agencies that measured its flows are named as well.
    """
    _gl.citation()
    print(
        "\nCite RivRetrieve, which loads the flows, as:\n"
        "Lazaro, N., do Nascimento, T., Moulds, S., Kratzert, F. (2026). RivRetrieve. "
        "https://doi.org/10.5281/zenodo.25577404\n\n"
        "Cite regauge as:\n"
        f"Lazar, S. (2026). regauge {__version__}. https://github.com/sofia2027/regauge"
    )
    if record is not None:
        used = record.helpers.gauge[record.helpers.days > 0]
        names = [name for name in (record.gauge, *used) if ":" in str(name)]
        agencies = dict.fromkeys(name.partition(":")[0] for name in names)
        if agencies:
            print("\nThe flows of this record were measured by:")
            for agency in agencies:
                print(f"{_loading.agency(agency)} ({agency})")
