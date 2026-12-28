import argparse
import sys
from pathlib import Path

from faker import VERSION

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from bigquery.test_data import Generation, generate_all


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--regression", action="store_true", help="集計ロジックの検証用データを生成して検算する")
    if parser.parse_args().regression:
        from bigquery.test_data.checks import check_regressions

        check_regressions()
        return
    settings = Generation()
    population = generate_all(settings)
    print(f"{settings.version} seed={settings.seed} Faker={VERSION} locale={settings.locale}")
    for target in (population.moving, population.ec, population.member_platform):
        for table, rows in target.items():
            print(f"{table}: {len(rows)}")
    print(f"poc_truth: {len(population.poc_truth)}")


if __name__ == "__main__":
    main()
