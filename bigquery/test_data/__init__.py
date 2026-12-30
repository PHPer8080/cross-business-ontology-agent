from .common import Generation, Population
from .ec import generate_ec
from .moving import generate_moving
from .population import generate_population

__all__ = ["Generation", "Population", "generate_all"]


def generate_all(config: Generation) -> Population:
    population = generate_population(config)
    # EC の購入日を引越し日程に合わせるため、この順序で生成する。
    generate_moving(config, population)
    generate_ec(config, population)
    return population
