from ...service.parametr_sequence import ParameterSequence


def parse_gene_space(
    gene_space: tuple[list|tuple|ParameterSequence, ...]) -> tuple[list, list[type]]:
    """
    Преобразует пользовательское описание пространства генов в формат, 
    понятный для PyGAD.
    
    Функция анализирует каждый элемент и определяет:
    - Является ли ген целочисленным или дробным.
    - Является ли это явным перечислением значений или диапазоном.
    
    Пример использования:
        gene_space = (
            (0, 7),                              # целый диапазон (0, 1, ..., 7)
            (1, 8),                              # целый диапазон (1, 2, ..., 8)
            ParameterSequence(6, 15),            # явное перечисление (6, 7, ..., 15)
            (0.6, 0.8)                           # дробный диапазон (float)
        )
        pygad_space, gene_types = parse_gene_space(gene_space)

    :param gene_space: Кортеж, содержащий описания генов. Каждый элемент может быть:
        - list: явный список допустимых значений.
        - tuple из 2 элементов: диапазон [min, max]. Если оба числа 
            целые, создается range (включительно). Если хотя бы одно 
            дробное — создается непрерывный float-диапазон.
        - ParameterSequence: объект, содержащий последовательность значений.
    :type gene_space: tuple[list | tuple | ParameterSequence]
    
    :return: Кортеж из двух элементов:
             1. pygad_space (list): Список пространств генов для передачи в PyGAD.
             2. gene_types (list[type]): Список типов данных (int или float) для каждого гена.
    :rtype: tuple[list, list[type]]
    
    :raises TypeError: Если переданный объект не является списком, кортежем 
                       из 2 элементов или ParameterSequence.
    """
    pygad_space, gene_types = [], []
    for spec in gene_space:
        if isinstance(spec, ParameterSequence):
            values = spec.values()
        elif isinstance(spec, list):
            values = spec
        elif isinstance(spec, tuple) and len(spec) == 2:
            low, high = spec
            if isinstance(low, int) and isinstance(high, int):
                values = list(range(low, high + 1))
            else:                                       # дробный диапазон
                pygad_space.append({'low': low, 'high': high})
                gene_types.append(float)
                continue
        else:
            raise TypeError(f"Не удалось разобрать описание гена: {spec!r}")
        pygad_space.append(values)
        gene_types.append(int if all(isinstance(v, int) for v in values) else float)
    return pygad_space, gene_types
