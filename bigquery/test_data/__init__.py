from .common import Generation, Person, Population
from .ec import generate_ec
from .moving import generate_moving
from .population import generate_population

__all__ = [
    "Generation",
    "Person",
    "Population",
    "generate_all",
    "generate_ec",
    "generate_moving",
    "generate_population",
]


def generate_all(config: Generation) -> Population:
    population = generate_population(config)
    # EC の購入日を引越し日程に合わせるため、この順序で生成する。
    generate_moving(config, population)
    generate_ec(config, population)
    return population
