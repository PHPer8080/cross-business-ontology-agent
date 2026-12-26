import argparse

from faker import VERSION

if __package__:
    from .generation import Generation, generate_ec, generate_moving, generate_population
else:
    from generation import Generation, generate_ec, generate_moving, generate_population


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--regression", action="store_true", help="集計ロジックの検証用データを生成して検算する")
    if parser.parse_args().regression:
        if __package__:
            from .generation.checks import check_regressions
        else:
            from generation.checks import check_regressions

        check_regressions()
        return
    settings = Generation()
    population = generate_population(settings)
    generate_moving(settings, population)
    generate_ec(settings, population)
    print(f"{settings.version} seed={settings.seed} Faker={VERSION} locale={settings.locale}")
    for target in (population.moving, population.ec, population.member_platform):
        for table, rows in target.items():
            print(f"{table}: {len(rows)}")
    print(f"poc_truth: {len(population.poc_truth)}")


if __name__ == "__main__":
    main()
