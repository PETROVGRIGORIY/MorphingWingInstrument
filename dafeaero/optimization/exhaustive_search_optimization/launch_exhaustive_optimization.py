from pathlib import Path
import logging
import math
import threading
from concurrent.futures import ThreadPoolExecutor

from tqdm.auto import tqdm

from ...facade.airfoil import Airfoil
from ..optimization_definition import (
    ObjectiveFunction,
    OptimizationSettings,
    MinCruiseDragOptSettings,
    MinCruiseDragResult,
    AirfoilDeformationStrategy
)
from ..objective_functions_evaluation.cruise_drag_evaluation import (
    evaluate_airfoil_drag
)


def evaluate_af_sequence(
    airfoils,
    optimization_settings,
    deformate_strategy,
    position,
    desc,
    stop,
    logger: logging.Logger | None = None
) -> list[MinCruiseDragResult]:
    """Вычисляет характеристики набора профилей."""

    results = []

    for airfoil in tqdm(
        airfoils, desc=desc, unit="шт", position=position
    ):
        if stop.is_set():
            break

        try:
            result = evaluate_airfoil_drag(
                airfoil,
                optimization_settings,
                deformate_strategy
            )

        except Exception:
            result = MinCruiseDragResult(
                airfoil=airfoil,
                drag_X=None,
                clmax_cd_ratio=None,
                best_cl_max=None,
                best_deformation=None
            )

        results.append(result)

        if logger is not None:
            logger.info(result)

    return results


def launch_exhaustive_optimization(
    airfoil_sequence: list[Airfoil] | tuple[Airfoil, ...],
    objective_function: ObjectiveFunction,
    optimization_settings: OptimizationSettings,
    deformate_strategy: AirfoilDeformationStrategy | None = None,
    threads: int = 1,
    log_path: Path | None = None
) -> dict:
    """
    Поиск наилучшего профиля под заданную целевую функцию перебором.

    :param airfoil_sequence: Список или кортеж профилей Airfoil.
    :param objective_function: Целевая функция.
    :param optimization_settings: Настройки расчёта.
    :param deformate_strategy: Стратегия деформации профиля.
        Если None, расчёт выполняется без деформации.
    :param threads: Число потоков расчёта.
        Профили распределяются между потоками.
    :param log_path: Путь сохранения лог-файла.
        Если None, логирование в файл не выполняется.

    :return: Словарь с результатами оптимизации:
             1. result: Лучший найденный результат или None.
             2. results: Результаты расчёта всех профилей.
    :rtype: dict

    :raises ValueError: Если список профилей пуст или указано
        некорректное число потоков.
    :raises TypeError: Если настройки не соответствуют целевой функции.
    :raises NotImplementedError: Если целевая функция не реализована.
    """

    # Проверка входных параметров
    if not airfoil_sequence:
        raise ValueError("airfoil_sequence пуст: нечего перебирать")

    if objective_function != ObjectiveFunction.MIN_CRUISE_DRAG:
        raise NotImplementedError(
            f"Целевая функция {objective_function} не реализована"
        )

    if not isinstance(optimization_settings, MinCruiseDragOptSettings):
        raise TypeError("Несовместимые настройки и целевая функция")

    if not isinstance(threads, int) or threads < 1:
        raise ValueError("threads должен быть целым числом не меньше 1")

    # Создание логгера
    logger = None
    handler = None

    try:
        if log_path is not None:
            log_path = Path(log_path)
            log_path.parent.mkdir(parents=True, exist_ok=True)

            logger = logging.Logger(
                "exhaustive_search",
                level=logging.INFO
            )

            handler = logging.FileHandler(
                log_path,
                mode="w",
                encoding="utf-8"
            )

            handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s | %(levelname)s | %(message)s"
                )
            )

            logger.addHandler(handler)

        # Распределение профилей между потоками
        airfoils = list(airfoil_sequence)
        threads = min(threads, len(airfoils))

        parts = [airfoils[i::threads] for i in range(threads)]
        stop_event = threading.Event()

        def run_part(i: int):
            desc = "Перебор профилей" if threads == 1 else f"Поток {i + 1}"

            return evaluate_af_sequence(
                parts[i],
                optimization_settings,
                deformate_strategy,
                i,
                desc,
                stop_event,
                logger
            )

        # Запуск параллельных вычислений
        print("Запуск оптимизации перебором.")

        if logger is not None:
            logger.info("Запуск оптимизации перебором")
            logger.info("Целевая функция: %s", objective_function.value)
            logger.info("Настройки оптимизации: %s", optimization_settings)
            logger.info("Количество профилей: %s", len(airfoils))
            logger.info("Количество потоков: %s", threads)

        with ThreadPoolExecutor(max_workers=threads) as pool:
            try:
                part_results = list(pool.map(run_part, range(threads)))

            except KeyboardInterrupt:
                stop_event.set()

                if logger is not None:
                    logger.warning("Оптимизация прервана пользователем")

                raise

        # Восстановление исходного порядка профилей
        results = [
            part_results[i % threads][i // threads]
            for i in range(len(airfoils))
        ]

        # Поиск лучшего профиля
        best_result = max(
            (
                result for result in results
                if result.clmax_cd_ratio is not None
                and math.isfinite(result.clmax_cd_ratio)
                and result.clmax_cd_ratio > 0
            ),
            key=lambda result: result.clmax_cd_ratio,
            default=None
        )

        print("Оптимизация перебором завершена.")

        if logger is not None:
            logger.info("Оптимизация завершена")
            logger.info("Лучший результат: %s", best_result)

        return {
            "result": best_result,
            "results": results
        }

    finally:
        # Закрытие лог-файла
        if handler is not None:
            logger.removeHandler(handler)
            handler.close()
