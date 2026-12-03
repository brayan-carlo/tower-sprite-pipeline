"""Validated wind shared by the wind-driven layers of a background recipe."""

from dataclasses import dataclass
from math import hypot, isfinite, tau


@dataclass(frozen=True)
class EnvironmentWind:
    direction: tuple[float, float]
    intensity: float
    cycles: int

    def angle(self, time, local_phase):
        # Local variation stays within a tenth of a gust cycle.
        phase = (local_phase + 0.5) % 1 - 0.5
        numerator, denominator = float(time).as_integer_ratio()
        cycle = (self.cycles * numerator) % denominator / denominator
        return tau * (cycle + 0.2 * phase)


def wind_pressure(wave):
    """Shape a sine into a persistent load with smooth buildup and relaxation."""
    return 0.06 + 0.94 * ((1 + wave) * 0.5) ** 1.45


def _finite_number(value):
    return type(value) is int or (type(value) is float and isfinite(value))


def _read_wind(environment):
    if not isinstance(environment, dict):
        raise ValueError("environment must be an object")
    if "wind" not in environment:
        return None
    spec = environment["wind"]
    if not isinstance(spec, dict):
        raise ValueError("environment.wind must be an object")
    direction = spec.get("direction")
    if (not isinstance(direction, list) or len(direction) != 2
            or not all(_finite_number(value) for value in direction)):
        raise ValueError("environment.wind.direction needs a finite nonzero vector [x, y]")
    # Scale before normalizing so that any finite pair of screen components works.
    scale = max(map(abs, direction))
    if scale == 0:
        raise ValueError("environment.wind.direction needs a finite nonzero vector [x, y]")
    x, y = (value / scale for value in direction)
    length = hypot(x, y)
    intensity = spec.get("intensity")
    if not _finite_number(intensity) or not 0 <= intensity <= 1:
        raise ValueError("environment.wind.intensity must be between 0 and 1")
    cycles = spec.get("cycles")
    if type(cycles) is not int or cycles < 1:
        raise ValueError("environment.wind.cycles must be a positive integer")
    return EnvironmentWind((x / length, y / length), intensity, cycles)


def apply_environment_wind(recipe, layers):
    wind = _read_wind(recipe.get("environment", {}))
    if wind is None:
        return layers
    configured = []
    for layer in layers:
        if layer["kind"] == "wind":
            layer = dict(layer, _environment_wind=wind)
        elif layer["kind"] == "scenery" and isinstance(layer.get("wind"), dict) and layer["wind"]:
            layer = dict(layer, wind=dict(layer["wind"], _environment_wind=wind))
        configured.append(layer)
    return configured


def shared_wind(options):
    wind = options.get("_environment_wind")
    return wind if isinstance(wind, EnvironmentWind) else None


def wind_at_rest(layer):
    options = layer.get("wind") if layer["kind"] == "scenery" else layer
    wind = shared_wind(options) if isinstance(options, dict) else None
    return wind is not None and wind.intensity == 0
