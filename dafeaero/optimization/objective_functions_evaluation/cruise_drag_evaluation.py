import math
from itertools import product

from ...facade.airfoil import Airfoil
from ... import aerodynamics, aeroconsts
from ..optimization_definition import (
    MinCruiseDragOptSettings,
    MinCruiseDragResult,
    AirfoilDeformationStrategy
)


# Константы сходимости
STALL_CL_ITERATIONS = 5
STALL_CL_TOLERANCE = 1e-3


def _calc_stall_cl(
    af: Airfoil,
    v_stall: float,
    aspect_ratio: float,
    mass: float
) -> tuple[float, float]:
    """Итеративно находит Cl_max и Re на скорости сваливания."""

    mach_stall = aerodynamics.mach(v_stall, aeroconsts.a0)
    cl_max_estimate = 1.5
    re_stall = 0.0

    for _ in range(STALL_CL_ITERATIONS):

        # 1. Площадь крыла из условия сваливания
        wing_area = (
            2 * mass * aeroconsts.g
            / (aeroconsts.rho0 * v_stall**2 * cl_max_estimate)
        )

        chord = math.sqrt(wing_area / aspect_ratio)

        # 2. Число Рейнольдса
        re_stall = aerodynamics.re(v_stall, chord)

        # 3. Уточнённый Cl_max
        cl_max_new = af.polar(re_stall, mach_stall).cl_max

        if abs(cl_max_new - cl_max_estimate) < STALL_CL_TOLERANCE:
            return cl_max_new, re_stall

        cl_max_estimate = cl_max_new

    return cl_max_estimate, re_stall


def _calc_cruise_drag(
    af: Airfoil,
    settings: MinCruiseDragOptSettings,
    cl_max_stall: float
) -> tuple[float, float] | None:
    """Вычисляет размерное сопротивление и отношение Cl_max / Cd_cruise."""

    wing_area = (
        2 * settings.mass * aeroconsts.g
        / (aeroconsts.rho0 * settings.v_stall**2 * cl_max_stall)
    )

    chord = math.sqrt(wing_area / settings.aspect_ratio)

    cl_cruise = (
        2 * settings.mass * aeroconsts.g
        / (aeroconsts.rho0 * settings.v_cruise**2 * wing_area)
    )

    try:
        re_cruise = aerodynamics.re(settings.v_cruise, chord)

        mach_cruise = aerodynamics.mach(
            settings.v_cruise, aeroconsts.a0
        )

        polar = af.polar(re_cruise, mach_cruise)

        if cl_cruise > polar.cl_max:
            return None

        cd_profile = polar.cd_at_cl(cl_cruise)

    except ValueError:
        return None

    cd_induced = cl_cruise**2 / (
        math.pi * settings.aspect_ratio
        * settings.oswald_efficiency
    )

    cd_total = cd_profile + cd_induced

    if not math.isfinite(cd_total) or cd_total <= 0:
        return None

    dynamic_pressure = 0.5 * aeroconsts.rho0 * settings.v_cruise**2

    drag_X = dynamic_pressure * wing_area * cd_total
    clmax_cd_ratio = cl_max_stall / cd_total

    return drag_X, clmax_cd_ratio


def evaluate_airfoil_deformation_pair_drag(
    af: Airfoil,
    settings: MinCruiseDragOptSettings,
    deformed_af: Airfoil | None = None,
    deformation_params: tuple | None = None
) -> MinCruiseDragResult:
    """Вычисляет крейсерское сопротивление крыла для заданного
    исходного профиля и конкретной конфигурации его деформации.

    Деформированный профиль используется для определения максимального
    коэффициента подъёмной силы и необходимой площади крыла,
    исходный профиль — для расчёта сопротивления на крейсерской скорости.

    Если деформированный профиль не задан, расчёты выполняются
    для исходного профиля.
    """

    if deformed_af is None and deformation_params is not None:
        raise ValueError(
            "Указаны параметры без деформированного профиля"
        )

    stall_af = deformed_af if deformed_af is not None else af

    failed_result = MinCruiseDragResult(
        airfoil=af,
        drag_X=None,
        clmax_cd_ratio=None,
        best_cl_max=None,
        best_deformation=deformation_params
    )

    try:
        # Расчёт профиля на сваливании
        cl_max, _ = _calc_stall_cl(
            stall_af,
            settings.v_stall,
            settings.aspect_ratio,
            settings.mass
        )

        if not math.isfinite(cl_max) or cl_max <= 0:
            return failed_result

        # Расчёт исходного профиля на крейсере
        result = _calc_cruise_drag(af, settings, cl_max)

        if result is None:
            return failed_result

        drag_X, clmax_cd_ratio = result

        if not math.isfinite(drag_X) or drag_X <= 0:
            return failed_result

        if not math.isfinite(clmax_cd_ratio) or clmax_cd_ratio <= 0:
            return failed_result

        return MinCruiseDragResult(
            airfoil=af,
            drag_X=drag_X,
            clmax_cd_ratio=clmax_cd_ratio,
            best_cl_max=cl_max,
            best_deformation=deformation_params
        )

    except Exception:
        return failed_result


def evaluate_airfoil_drag(
    af: Airfoil,
    settings: MinCruiseDragOptSettings,
    deformate_strategy: AirfoilDeformationStrategy | None = None
) -> MinCruiseDragResult:
    """Вычисляет минимальное крейсерское сопротивление заданного профиля
    путём перебора допустимых параметров его деформации.

    Если стратегия деформации не задана, расчёт выполняется
    для исходного профиля без деформации.

    Возвращает аэродинамические характеристики оптимальной конфигурации
    и параметры её деформации.
    """

    if deformate_strategy is None:
        return evaluate_airfoil_deformation_pair_drag(af, settings)

    best_result = MinCruiseDragResult(
        airfoil=af,
        drag_X=None,
        clmax_cd_ratio=None,
        best_cl_max=None,
        best_deformation=None
    )

    for params in product(*deformate_strategy.parameter_space):

        try:
            deformed_af = deformate_strategy.deformate_airfoil(
                af, *params
            )

            result = evaluate_airfoil_deformation_pair_drag(
                af,
                settings,
                deformed_af,
                params
            )

        except Exception:
            continue

        if result.clmax_cd_ratio is None:
            continue

        if (
            best_result.clmax_cd_ratio is None
            or result.clmax_cd_ratio > best_result.clmax_cd_ratio
        ):
            best_result = result

    return best_result
