from __future__ import annotations

import json
import os
import sys
import warnings
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from label_studio_sdk import LabelStudio


def load_dotenv(path: str = ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return

    for raw_line in env_path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        os.environ.setdefault(key, value)


def get_required_env(name: str) -> str:
    value = os.getenv(name)
    if value:
        return value

    print(f"Missing required environment variable: {name}", file=sys.stderr)
    raise SystemExit(1)


def build_client() -> LabelStudio:
    load_dotenv()

    return LabelStudio(
        base_url=get_required_env("LS_URL"),
        api_key=get_required_env("LS_API_KEY"),
    )


def list_projects(client: LabelStudio) -> list:
    return list(client.projects.list(page_size=100))


def list_tasks(client: LabelStudio, project_id: int) -> list:
    return list(client.tasks.list(project=project_id, page_size=100))


def prompt_for_project_id(project_ids: set[int]) -> int:
    while True:
        selected = input("\nEnter a project ID: ").strip()
        try:
            project_id = int(selected)
        except ValueError:
            print("Please enter a numeric project ID.")
            continue

        if project_id not in project_ids:
            print("That project ID is not in the list above.")
            continue

        return project_id


def prompt_for_task_id(task_ids: set[int]) -> int:
    while True:
        selected = input("\nEnter a task ID: ").strip()
        try:
            task_id = int(selected)
        except ValueError:
            print("Please enter a numeric task ID.")
            continue

        if task_id not in task_ids:
            print("That task ID is not in the selected project.")
            continue

        return task_id


def print_task_ids(task_ids: list[int], per_row: int = 10) -> None:
    print("\nAvailable task IDs:")
    for index in range(0, len(task_ids), per_row):
        row = task_ids[index:index + per_row]
        print("  " + ", ".join(str(task_id) for task_id in row))


def model_to_dict(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            try:
                return value.model_dump(mode="json", exclude_none=True, warnings=False)
            except TypeError:
                return value.model_dump(mode="json", exclude_none=True)

    if hasattr(value, "dict"):
        return value.dict(exclude_none=True)

    return value


def round_float(value: float) -> float:
    return round(value, 4)


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_numeric_sequence(value: Any) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)) and all(
        is_number(item) for item in value
    )


def is_point_mapping(value: Any) -> bool:
    if not isinstance(value, Mapping):
        return False

    lowered_keys = {str(key).lower() for key in value.keys()}
    return {"x", "y"}.issubset(lowered_keys) and all(is_number(item) for item in value.values())


def is_numeric_tuple_sequence(value: Any) -> bool:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes, bytearray)):
        return False

    return all(
        isinstance(item, Sequence)
        and not isinstance(item, (str, bytes, bytearray))
        and 2 <= len(item) <= 4
        and all(is_number(part) for part in item)
        for item in value
    )


def should_truncate_sequence(path: tuple[str, ...], value: Sequence[Any]) -> bool:
    if len(value) <= 12:
        return False

    path_text = ".".join(path).lower()
    coord_hints = ("coord", "point", "polygon", "vertex", "bbox", "rle")

    if is_numeric_sequence(value):
        return len(value) > 20 or any(hint in path_text for hint in coord_hints) or any(
            isinstance(item, float) for item in value
        )

    if all(is_point_mapping(item) for item in value):
        return True

    return is_numeric_tuple_sequence(value)


def truncate_sequence(path: tuple[str, ...], value: Sequence[Any]) -> list[Any]:
    compacted = [compact_json(item, path) for item in value]
    hidden_items = len(compacted) - 5
    return compacted[:3] + [f"... truncated {hidden_items} items ..."] + compacted[-2:]


def compact_json(value: Any, path: tuple[str, ...] = ()) -> Any:
    value = model_to_dict(value)

    if isinstance(value, float):
        return round_float(value)

    if isinstance(value, Mapping):
        return {str(key): compact_json(item, path + (str(key),)) for key, item in value.items()}

    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        if should_truncate_sequence(path, value):
            return truncate_sequence(path, value)
        return [compact_json(item, path) for item in value]

    return value


def main() -> None:
    client = build_client()
    projects = list_projects(client)

    if not projects:
        print("No projects found.")
        return

    print("Available projects:")
    for project in projects:
        print(f"- {project.id}: {project.title}")

    project_ids = {project.id for project in projects if project.id is not None}
    project_id = prompt_for_project_id(project_ids)

    project = client.projects.get(project_id)
    task_count = project.task_number if project.task_number is not None else 0

    print(f"\nProject {project.id}: {project.title}")
    print(f"Number of tasks: {task_count}")

    tasks = list_tasks(client, project_id)
    if not tasks:
        print("This project has no tasks.")
        return

    task_ids = sorted(task.id for task in tasks if task.id is not None)
    print_task_ids(task_ids)

    task_id = prompt_for_task_id(set(task_ids))
    task = client.tasks.get(str(task_id))

    print(f"\nTask {task_id} JSON:")
    print(json.dumps(compact_json(task), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
