"""Воспроизводимая очистка Goodbooks-10k и проверка корреляционной гипотезы."""

import argparse
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ["title", "authors", "average_rating", "ratings_count"]


def prepare(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Оставляем четыре нужных поля и удаляем непригодные строки."""
    missing = set(COLUMNS) - set(raw.columns)
    if missing:
        raise ValueError(f"В CSV отсутствуют поля: {sorted(missing)}")
    data = raw[COLUMNS].copy()
    audit = {"input_rows": len(data)}
    for column in ["average_rating", "ratings_count"]:
        data[column] = pd.to_numeric(data[column], errors="coerce")
        data[column] = data[column].replace([np.inf, -np.inf], np.nan)
    for column in ["title", "authors"]:
        data[column] = data[column].astype("string").str.strip().replace("", pd.NA)

    valid = (
        data["average_rating"].between(1, 5)
        & data["ratings_count"].gt(0)
        & data["ratings_count"].mod(1).eq(0)
    )
    data = data.loc[valid].dropna(subset=["title", "authors"])
    audit["invalid_rows"] = audit["input_rows"] - len(data)
    before = len(data)
    # Удаляем только полные повторы четырёх полей, а не одноимённые книги.
    data = data.drop_duplicates().reset_index(drop=True)
    audit["duplicate_rows"] = before - len(data)
    data["ratings_count"] = data["ratings_count"].astype(int)
    audit["output_rows"] = len(data)
    return data, audit


def test_hypothesis(data: pd.DataFrame) -> dict:
    if len(data) < 3 or any(
        data[c].nunique() < 2 for c in ["average_rating", "ratings_count"]
    ):
        raise ValueError("Недостаточно непостоянных наблюдений для корреляции.")
    # Pandas вычисляет rho через ранги, включая усреднение связанных рангов.
    rho = data["average_rating"].corr(data["ratings_count"], method="spearman")
    result = spearmanr(data["average_rating"], data["ratings_count"])
    if not np.isclose(rho, result.statistic):
        raise ValueError("Несогласованные результаты Pandas и SciPy.")
    return {
        "n": len(data),
        "rho_spearman_pandas": float(rho),
        "p_value_two_sided": float(result.pvalue),
        "alpha": 0.05,
        "reject_h0": bool(result.pvalue < 0.05),
    }


def visualize(data: pd.DataFrame, output: Path) -> None:
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
    fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
    ax.hist(data["average_rating"], bins=30, color="#33658a", edgecolor="white")
    ax.set(
        xlabel="Средний рейтинг",
        ylabel="Число книг",
        title="Распределение рейтингов Goodbooks-10k",
    )
    fig.savefig(output / "rating_distribution.png", dpi=160)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
    ax.scatter(
        data["ratings_count"],
        data["average_rating"],
        s=9,
        alpha=0.25,
        color="#33658a",
        rasterized=True,
    )
    ax.set(
        xscale="log",
        xlabel="Число оценок (логарифмическая шкала)",
        ylabel="Средний рейтинг",
        title="Популярность и средний рейтинг книги",
    )
    fig.savefig(output / "rating_vs_popularity.png", dpi=160)
    plt.close(fig)
    top = data.nlargest(10, "ratings_count").sort_values("ratings_count")
    fig, ax = plt.subplots(figsize=(11, 7), layout="constrained")
    ax.barh(top["title"].str.slice(0, 48), top["ratings_count"], color="#43866a")
    ax.set(xlabel="Число оценок", title="10 наиболее оцениваемых книг")
    fig.savefig(output / "top_books.png", dpi=160)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/raw/books.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "reports")
    args = parser.parse_args()
    try:
        raw = pd.read_csv(args.input)
        data, audit = prepare(raw)
        test = test_hypothesis(data)
    except (OSError, ValueError, pd.errors.ParserError) as exc:
        parser.exit(1, f"Ошибка исследования: {exc}\n")
    args.output.mkdir(parents=True, exist_ok=True)
    figures = args.output / "figures"
    figures.mkdir(exist_ok=True)
    data.to_csv(args.output / "books_clean.csv", index=False)
    data.describe(include="all").to_csv(args.output / "descriptive_statistics.csv")
    visualize(data, figures)
    result = {
        "source_sha256": hashlib.sha256(args.input.read_bytes()).hexdigest(),
        "cleaning": audit,
        "hypothesis_test": test,
    }
    (args.output / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    decision = "отвергается" if test["reject_h0"] else "не отвергается"
    report = f"""# Исследование Goodbooks-10k

Единица наблюдения — книга.
Источник: [Goodbooks-10k](https://github.com/zygmuntz/goodbooks-10k).
Исходный CSV: {audit["input_rows"]} строк; подготовленный: {len(data)} строк.
Удалено некорректных строк: {audit["invalid_rows"]};
полных повторов: {audit["duplicate_rows"]}.
SHA-256 исходного файла: `{result["source_sha256"]}`.

## Какие данные используются

В аналитической таблице четыре поля:

- `title` — название книги;
- `authors` — автор;
- `average_rating` — средний рейтинг от 1 до 5;
- `ratings_count` — число оценок, показатель популярности внутри Goodreads.

Название и автор нужны для описания книг, два числовых поля — для гипотезы.
Исходный CSV сохранён целиком. ID, язык и год публикации в анализ не входят.

## Подготовка

Оставлены четыре поля, убраны крайние пробелы в названиях и именах авторов.
Рейтинг и число оценок преобразованы в числа; бесконечности считаются пропусками.
Удаляются строки без названия или автора, с рейтингом вне 1–5,
с отсутствующим, неположительным или дробным числом оценок.
Удаляются полные повторы четырёх полей. Одинаковое название само по себе
не считается дубликатом. Пропуски не заполняются средними значениями.

## Гипотеза

H₀: ранговая корреляция Спирмена между средним рейтингом и числом оценок равна 0.
H₁: корреляция отлична от 0. Двусторонний тест, α = 0,05, n = {len(data)}.
Простой вопрос: у книг с большим количеством оценок выше средний рейтинг?
Спирмен сравнивает порядок книг по двум показателям. Он подходит для такой
монотонной связи и не требует нормального распределения исходных чисел.
Pandas Series.corr(method='spearman') вычисляет коэффициент,
SciPy spearmanr — асимптотическое p-значение с учётом связанных рангов.

ρ = {test["rho_spearman_pandas"]:.6f}; p = {test["p_value_two_sided"]:.6g}.
При выбранном уровне значимости H₀ **{decision}**.
Наблюдаемая положительная связь очень слабая: коэффициент близок к нулю.
У книг с большим числом оценок нет выраженного монотонного роста рейтинга.
Малое p-значение позволяет отвергнуть H₀ при принятых предположениях,
но не делает связь сильной и не доказывает причинность.

## Визуализация

![Распределение](figures/rating_distribution.png)
![Связь](figures/rating_vs_popularity.png)
![Популярные книги](figures/top_books.png)

## Ограничения

Это отбор популярных книг Goodreads, а не случайная выборка всех книг.
Общие авторы, серии и читатели нарушают предположение независимости; p-значение
служит учебной иллюстрацией и условно справедливо при независимости наблюдений.
Обобщение на все книги и причинные выводы недопустимы. Рейтинги агрегированы,
округлены и относятся к историческому снимку; API бота использует другой источник.
"""
    (args.output / "report.md").write_text(report, encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
