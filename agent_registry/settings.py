import os
import re


def validate_skill_name(name: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,62}[a-z0-9]", name):
        raise ValueError("Skill 名が不正です。")


def skill_settings(key: str) -> dict[str, str]:
    settings = {}
    for item in os.getenv(key, "").split():
        name, _, value = item.partition("=")
        if not name or not value or "=" in value or name in settings:
            raise ValueError(f"{key} に重複または不正な指定があります。")
        validate_skill_name(name)
        if key == "SKILL_REVISIONS" and not re.fullmatch(r"rev-[a-z0-9-]+", value):
            raise ValueError("Skill の版 ID が不正です。")
        settings[name] = value
    return settings
