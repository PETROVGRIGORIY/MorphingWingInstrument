import yaml
import pygad

from pathlib import Path
import logging

from ..optimization_definition import (
    ObjectiveFunction,
    OptimizationSettings, MinCruiseDragOptSettings,
    AirfoilGenerationStrategy, AirfoilDeformationStrategy
)
from .fitness_evaluator import make_fitness_function
from .parse_gene_space import parse_gene_space
from .on_generation import make_on_generation


def _load_settings(path: Path) -> dict:
    """Читает YAML-файл с настройками."""
    with open(path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def launch_ga_optimization(
    objective_function: ObjectiveFunction,
    optimization_settings: OptimizationSettings,
    generation_strategy: AirfoilGenerationStrategy,
    deformate_strategy: AirfoilDeformationStrategy | None = None,
    threads: int = 1,
    log_path: Path | None = None,
    config_filename: str = "optimization_settings.yaml"
) -> dict:
    """
    Запускает генетический алгоритм (PyGAD) для поиска оптимального
    аэродинамического профиля на основе заданной целевой функции.

    Функция выполняет полный цикл оптимизации:
    1. Загружает гиперпараметры ГА из YAML-файла.
    2. Парсит пространство параметров стратегии генерации.
    3. Проверяет соответствие настроек выбранной целевой функции.
    4. Инициализирует и запускает PyGAD, скрывая логику расчёта
    и перебора деформаций за функцией приспособленности.
    5. Выполняет итоговый расчёт лучшего найденного профиля.
    6. Возвращает словарь с результатами оптимизации.

    Пример использования:
        generation_strategy = AirfoilGenerationStrategy(
            generate_airfoil=lambda a, b, c: Airfoil.naca(f"{a}{b}{c:02d}"),
            parameter_space=(
                (0, 7),
                (1, 8),
                ParameterSequence(6, 15)
            )
        )

        deformate_strategy = AirfoilDeformationStrategy(
            deformate_airfoil=lambda af, angle, hinge_x: af.with_flap(angle, hinge_x),
            parameter_space=(
                ParameterSequence(5, 35, 5),
                ParameterSequence(0.75)
            )
        )

        settings = MinCruiseDragOptSettings(9, 14, 5, 9, 0.85)

        result = launch_ga_optimization(
            objective_function=ObjectiveFunction.MIN_CRUISE_DRAG,
            optimization_settings=settings,
            generation_strategy=generation_strategy,
            deformate_strategy=deformate_strategy
        )

    :param objective_function: Enum, определяющий цель оптимизации
        (например, MIN_CRUISE_DRAG).
    :param optimization_settings: Датакласс с физическими параметрами
        задачи (скорости, масса аппарата, удлинение крыла и др.).
    :param generation_strategy: Стратегия генерации исходного профиля,
        содержащая функцию генерации и пространство её параметров.
    :param deformate_strategy: Стратегия деформации профиля,
        содержащая функцию деформации и пространство её параметров.
        Если None, расчёт выполняется без деформации профиля.
    :param threads: Число потоков расчёта.
        Профили распределяются между потоками.
    :param log_path: Путь сохранения лог-файла.
        Если None, логирование в файл не выполняется.
    :param config_filename: Имя YAML-файла с настройками ГА
        (популяция, мутации, скрещивание), который лежит
        в той же директории, что и этот скрипт.

    :return: Словарь с результатами оптимизации:
            1. genes (list): Лучшая комбинация генов.
            2. fitness (float): Лучшее значение функции приспособленности.
            3. result (MinCruiseDragResult): Результат аэродинамического
                расчёта оптимального профиля, содержащий:
                    - airfoil: Исходный профиль.
                    - drag_X: Размерное сопротивление на крейсере (Н).
                    - clmax_cd_ratio: Отношение Cl_max / Cd_cruise.
                    - best_cl_max: Cl_max оптимальной конфигурации.
                    - best_deformation: Оптимальные параметры деформации.
            4. ga_instance (pygad.GA): Объект PyGAD для анализа
                сходимости и построения графиков.
    :rtype: dict

    :raises FileNotFoundError: Если файл конфигурации не найден.
    :raises TypeError: Если тип optimization_settings не соответствует
                    выбранной целевой функции.
    :raises NotImplementedError: Если целевая функция не реализована.
    :raises RuntimeError: Если ни одна особь не дала валидного результата.
    """
    if not isinstance(threads, int) or threads < 1:
        raise ValueError("threads должен быть целым числом не меньше 1")
    config_path = Path(__file__).parent / config_filename
    
    if not config_path.exists():
        raise FileNotFoundError(f"Файл настроек не найден: {config_path}")
        
    ga_settings = _load_settings(config_path)['genetic_algorithm']
    
    # Пространство параметров профиля
    parameter_space = generation_strategy.parameter_space
    if deformate_strategy is not None:
        parameter_space += deformate_strategy.parameter_space
    pygad_space, gene_types = parse_gene_space(parameter_space)

    if objective_function == ObjectiveFunction.MIN_CRUISE_DRAG:
        if not isinstance(optimization_settings, MinCruiseDragOptSettings):
            raise TypeError("Несоответствие настроек и целевой функции")
    else:
        raise NotImplementedError(
            f"Целевая функция {objective_function} не реализована"
        )

    logger = None
    handler = None

    try:
        if log_path is not None:
            log_path = Path(log_path)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            logger = logging.Logger("genetic_algorithm", level=logging.INFO)
            handler = logging.FileHandler(
                log_path,
                mode="w",
                encoding="utf-8"
            )
            handler.setFormatter(
                logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
            )
            logger.addHandler(handler)
    
        fitness_func = make_fitness_function(
            opt_settings=optimization_settings,
            objective_function=objective_function,
            generation_strategy=generation_strategy,
            deformate_strategy=deformate_strategy
        )
        # Инициализация PyGAD
        ga_instance = pygad.GA(
            fitness_func=fitness_func,
            num_genes=len(pygad_space),
            gene_space=pygad_space,
            gene_type=gene_types,

            num_generations=ga_settings['num_generations'],
            num_parents_mating=ga_settings['num_parents_mating'],
        
            sol_per_pop=ga_settings['sol_per_pop'],
        
            parent_selection_type=ga_settings['parent_selection_type'],
            K_tournament=ga_settings['K_tournament'],
            keep_elitism=ga_settings['keep_elitism'],
            crossover_type=ga_settings['crossover_type'],
            crossover_probability=ga_settings['crossover_probability'],
            mutation_type=ga_settings['mutation_type'],
            mutation_probability=ga_settings['mutation_probability'],
            mutation_by_replacement=ga_settings['mutation_by_replacement'],
            stop_criteria=ga_settings['stop_criteria'],
            random_seed=ga_settings.get('seed'),
            parallel_processing=["thread", threads] if threads > 1 else None,
            save_best_solutions=True,
            on_generation = make_on_generation(logger, fitness_func),
            logger=logger
        )
        ga_instance.run()

        # Глобальный победитель
        best_idx = max(
            range(len(ga_instance.best_solutions_fitness)),
            key=lambda i: ga_instance.best_solutions_fitness[i]
        )

        solution = ga_instance.best_solutions[best_idx]
        solution_fitness = ga_instance.best_solutions_fitness[best_idx]

        if solution_fitness <= 0:
            raise RuntimeError("Ни один расчёт не завершился успешно")

        genes = [g.item() if hasattr(g, "item") else g for g in solution]

        _, result = fitness_func.cache[tuple(genes)].result()

        if logger is not None:
            logger.info("Оптимизация завершена")
            logger.info("Лучшие гены: %s", genes)
            logger.info("Fitness: %s", solution_fitness)
            logger.info("Лучший результат: %s", result)

        return {
            "genes": genes,
            "fitness": solution_fitness,
            "result": result,
            "ga_instance": ga_instance
        }

    finally:
        if handler is not None:
            logger.removeHandler(handler)
            handler.close()
