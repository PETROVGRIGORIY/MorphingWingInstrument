import threading
from concurrent.futures import Future

from ..optimization_definition import (
    ObjectiveFunction, OptimizationSettings, OptimizationResult,
    AirfoilGenerationStrategy, AirfoilDeformationStrategy
)
from ..objective_functions_evaluation.cruise_drag_evaluation import (
    evaluate_airfoil_deformation_pair_drag
)


def make_fitness_function(
        opt_settings: OptimizationSettings,
        objective_function: ObjectiveFunction,
        generation_strategy: AirfoilGenerationStrategy,
        deformate_strategy: AirfoilDeformationStrategy | None = None
    ):
    """Строит функцию приспособленности для PyGAD.

    Хромосома содержит параметры генерации исходного профиля
    и параметры его деформации.

    Для каждой хромосомы вычисляется целевая функция конкретной
    пары «профиль + деформация».

    Если стратегия деформации не задана, хромосома содержит
    только параметры генерации профиля.
    """

    # Количество генов, отвечающих за генерацию профиля
    n_generation_genes = len(generation_strategy.parameter_space)

    cache: dict[tuple, Future[tuple[float, OptimizationResult | None]]] = {}
    lock = threading.Lock()

    def fitness(ga_instance, solution, solution_idx) -> float:
        genes = tuple(
            g.item() if hasattr(g, "item") else g
            for g in solution
        )

        # Проверяем наличие расчёта в кэше
        with lock:
            future = cache.get(genes)
            is_owner = future is None

            if is_owner:
                future = cache[genes] = Future()

        # Только один поток рассчитывает данную хромосому
        if is_owner:
            value = 0.0
            result = None

            try:
                if objective_function == ObjectiveFunction.MIN_CRUISE_DRAG:

                    # Разделение генов генерации и деформации
                    generation_genes = genes[:n_generation_genes]
                    deformation_genes = genes[n_generation_genes:]

                    # Генерация исходного профиля
                    af = generation_strategy.generate_airfoil(
                        *generation_genes
                    )

                    # Деформация исходного профиля
                    deformed_af = None
                    deformation_params = None

                    if deformate_strategy is not None:
                        deformation_params = deformation_genes

                        deformed_af = deformate_strategy.deformate_airfoil(
                            af, *deformation_params
                        )

                    # Расчёт целевой функции для одной пары
                    result = evaluate_airfoil_deformation_pair_drag(
                        af=af,
                        settings=opt_settings,
                        deformed_af=deformed_af,
                        deformation_params=deformation_params
                    )

                    if result.clmax_cd_ratio is not None:
                        value = result.clmax_cd_ratio

            except Exception:
                value = 0.0
                result = None

            except BaseException as exc:
                future.set_exception(exc)
                raise

            future.set_result((value, result))

        # Остальные потоки ожидают завершения расчёта
        value, _ = future.result()
        return value

    fitness.cache = cache
    return fitness
