"""Страницы мастера установки."""

from .welcome import WelcomePage
from .detect import DetectPage
from .options import OptionsPage
from .location import LocationPage
from .progress import ProgressPage
from .finish import FinishPage

__all__ = ["WelcomePage", "DetectPage", "OptionsPage", "LocationPage",
           "ProgressPage", "FinishPage"]
