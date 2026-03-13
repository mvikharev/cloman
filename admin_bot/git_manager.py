"""Git operations for config versioning — one branch per instance."""

import subprocess
from pathlib import Path

import anthropic

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIGS_DIR = BASE_DIR / "configs"


def _git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git"] + list(args),
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        check=check,
    )


def get_current_branch() -> str:
    result = _git("rev-parse", "--abbrev-ref", "HEAD")
    return result.stdout.strip()


def init_branch(instance_name: str) -> None:
    """Create a new branch for an instance and make initial commit."""
    branch = f"instance/{instance_name}"

    # Ensure we have at least one commit on master
    result = _git("rev-parse", "HEAD", check=False)
    if result.returncode != 0:
        _git("add", ".")
        _git("commit", "-m", "Initial commit", check=False)

    # Create and switch to instance branch
    original = get_current_branch()
    _git("checkout", "-b", branch, check=False)

    # Stage instance configs
    config_dir = CONFIGS_DIR / instance_name
    if config_dir.exists():
        _git("add", str(config_dir))
        _git("commit", "-m", f"Initialize config for instance '{instance_name}'", check=False)

    # Return to original branch
    _git("checkout", original)


def commit_changes(instance_name: str, message: str) -> bool:
    """Commit current config changes on the instance branch. Returns True if committed."""
    branch = f"instance/{instance_name}"
    original = get_current_branch()

    try:
        _git("checkout", branch)

        config_dir = CONFIGS_DIR / instance_name
        if not config_dir.exists():
            return False

        _git("add", str(config_dir))

        # Check if there are staged changes
        result = _git("diff", "--cached", "--quiet", check=False)
        if result.returncode == 0:
            return False  # No changes

        _git("commit", "-m", message)
        return True
    finally:
        _git("checkout", original)


def get_diff(instance_name: str) -> str:
    """Get the diff of uncommitted config changes for an instance."""
    branch = f"instance/{instance_name}"
    original = get_current_branch()

    try:
        _git("checkout", branch)

        config_dir = CONFIGS_DIR / instance_name
        if not config_dir.exists():
            return ""

        _git("add", str(config_dir))
        result = _git("diff", "--cached", check=False)
        return result.stdout
    finally:
        _git("checkout", original)


def delete_branch(instance_name: str) -> None:
    """Delete the branch for an instance."""
    branch = f"instance/{instance_name}"
    _git("branch", "-D", branch, check=False)


def list_instance_branches() -> list[str]:
    """List all instance branch names."""
    result = _git("branch", "--list", "instance/*", "--format=%(refname:short)")
    branches = result.stdout.strip().split("\n")
    return [b.removeprefix("instance/") for b in branches if b]


def summarize_diff_with_claude(diff: str) -> str:
    """Use Claude to generate a commit message summarizing config changes."""
    if not diff.strip():
        return "No changes"

    client = anthropic.Anthropic()  # Uses ANTHROPIC_API_KEY env var
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=200,
        messages=[
            {
                "role": "user",
                "content": (
                    "Summarize the following config diff in one concise commit message "
                    "(max 72 chars for subject line, optional body). "
                    "Only output the commit message, nothing else.\n\n"
                    f"```diff\n{diff}\n```"
                ),
            }
        ],
    )
    return response.content[0].text.strip()
