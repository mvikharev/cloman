"""Configuration manager for OpenClaw instances."""

import os
import shutil
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader

BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = BASE_DIR / "templates"
INSTANCES_DIR = BASE_DIR / "instances"
CONFIGS_DIR = BASE_DIR / "configs"

_jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    keep_trailing_newline=True,
)


def render_docker_compose(
    instance_name: str,
    telegram_token: str,
    port: int,
) -> str:
    template = _jinja_env.get_template("docker-compose.yml.j2")
    return template.render(
        instance_name=instance_name,
        telegram_token=telegram_token,
        port=port,
    )


def render_openclaw_config(
    telegram_token: str,
    dm_policy: str = "pairing",
    default_model: str = "claude-sonnet-4-6",
    voice_id: str = "alloy",
) -> str:
    template = _jinja_env.get_template("openclaw-config.yml.j2")
    return template.render(
        telegram_token=telegram_token,
        dm_policy=dm_policy,
        default_model=default_model,
        voice_id=voice_id,
    )


def create_instance_files(
    instance_name: str,
    telegram_token: str,
    port: int,
    dm_policy: str = "pairing",
    default_model: str = "claude-sonnet-4-6",
    voice_id: str = "alloy",
) -> Path:
    """Create all config/compose files for a new instance."""
    instance_dir = INSTANCES_DIR / instance_name
    workspace_dir = instance_dir / "workspace"
    data_dir = instance_dir / "data"

    instance_dir.mkdir(parents=True, exist_ok=True)
    workspace_dir.mkdir(exist_ok=True)
    data_dir.mkdir(exist_ok=True)

    # Docker compose
    compose_content = render_docker_compose(instance_name, telegram_token, port)
    (instance_dir / "docker-compose.yml").write_text(compose_content)

    # OpenClaw config
    config_content = render_openclaw_config(
        telegram_token, dm_policy, default_model, voice_id
    )
    (workspace_dir / "config.yml").write_text(config_content)

    # Copy config to git-tracked directory
    sync_config_to_git(instance_name)

    return instance_dir


def sync_config_to_git(instance_name: str) -> None:
    """Copy runtime config to the git-tracked configs directory."""
    src = INSTANCES_DIR / instance_name / "workspace" / "config.yml"
    dst_dir = CONFIGS_DIR / instance_name
    dst_dir.mkdir(parents=True, exist_ok=True)
    if src.exists():
        shutil.copy2(str(src), str(dst_dir / "config.yml"))
        # Also copy docker-compose for tracking
        compose_src = INSTANCES_DIR / instance_name / "docker-compose.yml"
        if compose_src.exists():
            shutil.copy2(str(compose_src), str(dst_dir / "docker-compose.yml"))


def update_config_field(instance_name: str, field_path: str, value) -> None:
    """Update a specific field in an instance's OpenClaw config.

    field_path uses dot notation, e.g. 'agents.defaults.model'
    """
    config_file = INSTANCES_DIR / instance_name / "workspace" / "config.yml"
    if not config_file.exists():
        raise FileNotFoundError(f"Config not found for instance '{instance_name}'")

    config = yaml.safe_load(config_file.read_text())

    # Navigate to the parent of the target field
    keys = field_path.split(".")
    obj = config
    for key in keys[:-1]:
        if key not in obj:
            obj[key] = {}
        obj = obj[key]
    obj[keys[-1]] = value

    config_file.write_text(yaml.dump(config, default_flow_style=False))
    sync_config_to_git(instance_name)


def remove_instance_files(instance_name: str) -> None:
    """Remove all files for an instance."""
    instance_dir = INSTANCES_DIR / instance_name
    config_dir = CONFIGS_DIR / instance_name
    if instance_dir.exists():
        shutil.rmtree(str(instance_dir))
    if config_dir.exists():
        shutil.rmtree(str(config_dir))
