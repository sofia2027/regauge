"""Complete the flow record of a river gauge with the help of its neighbours."""

from .filling import fill
from .finding import gauges
from .record import Record

__version__ = "0.1.0"
__all__ = ["Record", "fill", "gauges"]
