#!/usr/bin/env python3
"""
Prepare the dbt project for parsing.

Reads config.yml and either:
  - Returns the current working directory (repo_url: local)
  - Clones the git repo fresh to a temp directory

Usage: python setup_project.py [local_project_path]

Output: JSON {"project_path": "...", "source": "local|git", "repo_url": "..."}
"""

import sys
import os
import json
import subprocess
import shutil
import hashlib
import tempfile
from pathlib import Path

try:
    import yaml
except ImportError:
    print(json.dumps({"error": "pyyaml not installed. Run: pip install pyyaml"}))
    sys.exit(1)


def find_config():
    """Find config.yml relative to this script (in the skill directory)."""
    script_dir = Path(__file__).parent
    skill_dir = script_dir.parent
    config_path = skill_dir / "config.yml"
    if not config_path.exists():
        return None, str(config_path)
    with open(config_path) as f:
        return yaml.safe_load(f), str(config_path)


def main():
    config, config_path = find_config()

    if config is None:
        print(json.dumps({
            "error": f"config.yml not found at {config_path}. "
                     "Create it with repo_url set to 'local' or a git URL."
        }))
        sys.exit(1)

    repo_url = config.get("repo_url", "local")

    if repo_url == "local":
        # Use provided path or current working directory
        project_path = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
        print(json.dumps({
            "project_path": str(project_path),
            "source": "local"
        }))
        return

    # Clone fresh to a temp directory
    url_hash = hashlib.md5(repo_url.encode()).hexdigest()[:8]
    clone_dir = os.path.join(tempfile.gettempdir(), f"dbt_project_{url_hash}")

    # Always clone fresh
    if os.path.exists(clone_dir):
        shutil.rmtree(clone_dir)

    result = subprocess.run(
        ["git", "clone", "--depth=1", repo_url, clone_dir],
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        print(json.dumps({
            "error": f"Git clone failed: {result.stderr.strip()}",
            "repo_url": repo_url
        }))
        sys.exit(1)

    print(json.dumps({
        "project_path": clone_dir,
        "source": "git",
        "repo_url": repo_url
    }))


if __name__ == "__main__":
    main()
