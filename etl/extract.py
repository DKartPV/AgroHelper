import csv

import pandas as pd

from etl.config import DATA_SOURCES, EXPECTED_COLUMNS


def read_source(source_name):

    if source_name not in DATA_SOURCES:
        raise ValueError(
            f"Неизвестный источник: {source_name}"
        )

    config = DATA_SOURCES[source_name]
    file_path = config["path"]

    if not file_path.is_file():
        raise FileNotFoundError(
            f"Файл не найден: {file_path}"
        )

    print(f"\nЧтение файла: {file_path.name}")

    with file_path.open(
        mode="r",
        encoding=config["encoding"],
        newline=""
    ) as file:

        reader = csv.reader(
            file,
            delimiter=config["sep"],
            strict=True
        )

        for _ in range(config["header"]):
            next(reader)

        original_columns = next(reader)

        original_columns = [
            column.strip().lower()
            for column in original_columns
        ]

        empty_column_indices = [
            index
            for index, column in enumerate(original_columns)
            if not column
        ]

        valid_column_indices = [
            index
            for index, column in enumerate(original_columns)
            if column
        ]

        columns = [
            original_columns[index]
            for index in valid_column_indices
        ]

        if len(columns) != len(set(columns)):
            raise ValueError(
                f"Обнаружены повторяющиеся "
                f"названия столбцов: {source_name}"
            )

        expected = EXPECTED_COLUMNS[source_name]

        missing_columns = [
            column
            for column in expected
            if column not in columns
        ]

        extra_columns = [
            column
            for column in columns
            if column not in expected
        ]

        if missing_columns or extra_columns:
            raise ValueError(
                f"Структура файла не соответствует БД.\n"
                f"Источник: {source_name}\n"
                f"Отсутствующие столбцы: {missing_columns}\n"
                f"Дополнительные столбцы: {extra_columns}\n"
                f"Фактические столбцы: {columns}"
            )

        for _ in range(config["skip_after_header"]):
            next(reader)

        records = []
        row_numbers = []

        while True:

            source_row_number = reader.line_num + 1

            try:
                row = next(reader)

            except StopIteration:
                break

            if not row:
                continue

            if len(row) != len(original_columns):
                raise ValueError(
                    f"Некорректное количество значений "
                    f"в строке {source_row_number} "
                    f"файла {file_path.name}.\n"
                    f"Ожидалось: {len(original_columns)}\n"
                    f"Получено: {len(row)}"
                )

            for index in empty_column_indices:

                if row[index].strip():
                    raise ValueError(
                        f"Обнаружены данные в столбце "
                        f"без заголовка.\n"
                        f"Файл: {file_path.name}\n"
                        f"Строка: {source_row_number}\n"
                        f"Столбец: {index + 1}"
                    )

            filtered_row = [
                row[index]
                for index in valid_column_indices
            ]

            records.append(filtered_row)
            row_numbers.append(source_row_number)

    df = pd.DataFrame(
        records,
        columns=columns,
        dtype=object
    )

    df = df[expected].copy()

    df.insert(
        0,
        "source_row_number",
        row_numbers
    )

    print(f"Количество записей: {len(df):,}")

    print(
        f"Количество исходных столбцов: "
        f"{len(expected)}"
    )

    print(
        f"Исключено пустых столбцов: "
        f"{len(empty_column_indices)}"
    )

    print("Проверка структуры: успешно")

    return df


def extract_all():

    datasets = {}

    for source_name in DATA_SOURCES:

        datasets[source_name] = read_source(
            source_name
        )

    return datasets


def main():

    print("=" * 60)
    print("AgroHelper - Extract")
    print("=" * 60)

    datasets = extract_all()

    print("\n" + "=" * 60)
    print("РЕЗУЛЬТАТЫ ИЗВЛЕЧЕНИЯ")
    print("=" * 60)

    summary = []

    for source_name, df in datasets.items():

        summary.append({
            "source": source_name,
            "records": len(df),
            "columns": len(df.columns) - 1,
            "status": "OK"
        })

    result = pd.DataFrame(summary)

    print(result.to_string(index=False))

    print("\nСтруктура всех источников проверена")
    print("Данные готовы к загрузке в staging")


if __name__ == "__main__":

    main()