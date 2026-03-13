"""Docker lifecycle management for OpenClaw instances."""

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import config_manager, git_manager

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCES_DIR = BASE_DIR / "instances"
REGISTRY_FILE = BASE_DIR / "instance_registry.json"

PORT_START = 18701


def _load_registry() -> dict:
    if REGISTRY_FILE.exists():
        return json.loads(REGISTRY_FILE.read_text())
    return {}


def _save_registry(registry: dict) -> None:
    REGISTRY_FILE.write_text(json.dumps(registry, indent=2))


def _next_port(registry: dict) -> int:
    used = {int(v["port"]) for v in registry.values() if "port" in v}
    port = PORT_START
    while port in used:
        port += 1
    return port


def _compose(*args: str, instance_name: str) -> subprocess.CompletedProcess:
    instance_dir = INSTANCES_DIR / instance_name
    return subprocess.run(
        ["docker", "compose"] + list(args),
        cwd=str(instance_dir),
        capture_output=True,
        text=True,
    )


def create(
    name: str,
    telegram_token: str,
    port: int | None = None,
    default_model: str = "claude-sonnet-4-6",
    dm_policy: str = "pairing",
    voice_id: str = "alloy",
) -> dict:
    """Create a new OpenClaw instance. Returns instance info dict."""
    registry = _load_registry()

    if name in registry:
        raise ValueError(f"Instance '{name}' already exists")

    if port is None:
        port = _next_port(registry)

    # Create config and compose files
    config_manager.create_instance_files(
        instance_name=name,
        telegram_token=telegram_token,
        port=port,
        dm_policy=dm_policy,
        default_model=default_model,
        voice_id=voice_id,
    )

    # Create git branch
    git_manager.init_branch(name)

    # Register
    info = {
        "name": name,
        "port": port,
        "default_model": default_model,
        "dm_policy": dm_policy,
        "voice_id": voice_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "created",
    }
    registry[name] = info
    _save_registry(registry)

    return info


def start(name: str) -> str:
    """Start an instance. Returns status message."""
    registry = _load_registry()
    if name not in registry:
        return f"Instance '{name}' not found."

    result = _compose("up", "-d", instance_name=name)
    if result.returncode != 0:
        return f"Failed to start '{name}': {result.stderr}"

    registry[name]["status"] = "running"
    _save_registry(registry)
    return f"Instance '{name}' started on 127.0.0.1:{registry[name]['port']}"


def stop(name: str) -> str:
    """Stop an instance."""
    registry = _load_registry()
    if name not in registry:
        return f"Instance '{name}' not found."

    result = _compose("down", instance_name=name)
    if result.returncode != 0:
        return f"Failed to stop '{name}': {result.stderr}"

    registry[name]["status"] = "stopped"
    _save_registry(registry)
    return f"Instance '{name}' stopped."


def restart(name: str) -> str:
    """Restart an instance."""
    registry = _load_registry()
    if name not in registry:
        return f"Instance '{name}' not found."

    result = _compose("restart", instance_name=name)
    if result.returncode != 0:
        return f"Failed to restart '{name}': {result.stderr}"

    registry[name]["status"] = "running"
    _save_registry(registry)
    return f"Instance '{name}' restarted."


def remove(name: str) -> str:
    """Stop and remove an instance entirely."""
    registry = _load_registry()
    if name not in registry:
        return f"Instance '{name}' not found."

    # Stop containers first
    _compose("down", "-v", instance_name=name)

    # Remove files
    config_manager.remove_instance_files(name)

    # Remove git branch
    git_manager.delete_branch(name)

    # Unregister
    del registry[name]
    _save_registry(registry)

    return f"Instance '{name}' removed."


def status(name: str) -> dict:
    """Get detailed status for an instance."""
    registry = _load_registry()
    if name not in registry:
        return {"error": f"Instance '{name}' not found."}

    info = dict(registry[name])

    # Get live container status
    result = _compose("ps", "--format", "json", instance_name=name)
    if result.returncode == 0 and result.stdout.strip():
        try:
            containers = json.loads(result.stdout)
            if isinstance(containers, dict):
                containers = [containers]
            if containers:
                c = containers[0]
                info["container_state"] = c.get("State", "unknown")
                info["container_status"] = c.get("Status", "unknown")
        except json.JSONDecodeError:
            info["container_state"] = "unknown"
    else:
        info["container_state"] = "not running"

    return info


def list_all() -> list[dict]:
    """List all registered instances with basic info."""
    registry = _load_registry()
    instances = []
    for name, info in registry.items():
        entry = {
            "name": name,
            "port": info.get("port"),
            "status": info.get("status", "unknown"),
            "model": info.get("default_model", "?"),
        }

        # Quick live check
        result = _compose("ps", "-q", instance_name=name)
        if result.returncode == 0 and result.stdout.strip():
            entry["live"] = True
        else:
            entry["live"] = False

        instances.append(entry)

    return instances


def logs(name: str, lines: int = 50) -> str:
    """Get recent logs from an instance."""
    registry = _load_registry()
    if name not in registry:
        return f"Instance '{name}' not found."

    result = _compose("logs", "--tail", str(lines), instance_name=name)
    if result.returncode != 0:
        return f"Failed to get logs: {result.stderr}"
    return result.stdout or "(no output)"
