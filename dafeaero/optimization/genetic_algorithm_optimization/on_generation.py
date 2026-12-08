import logging


def make_on_generation(
    logger: logging.Logger | None,
    fitness_func
):
    """Создаёт функцию логирования состава каждого поколения."""

    def on_generation(ga_instance):
        if logger is None:
            return

        logger.info(
            "Поколение %s",
            ga_instance.generations_completed
        )

        for i, solution in enumerate(ga_instance.population):
            genes = tuple(
                g.item() if hasattr(g, "item") else g
                for g in solution
            )

            fitness, result = fitness_func.cache[genes].result()

            logger.info(
                "Особь %s | Гены: %s | Fitness: %s | Результат: %s",
                i + 1,
                genes,
                fitness,
                result
            )

        logger.info(
            "Лучший Fitness поколения: %s",
            max(ga_instance.last_generation_fitness)
        )

    return on_generation
