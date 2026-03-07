#!/usr/bin/env python3
"""
Parse a dbt project into a data dictionary for SQL generation.

Reads:
  - dbt_project.yml  → project name, model paths, profile name
  - models/**/*.sql  → model SQL, ref() and source() calls
  - models/**/*.yml  → column descriptions and source definitions
  - ~/.dbt/profiles.yml → Postgres connection details

Usage: python parse_dbt_project.py <project_path>

Output: JSON data dictionary with models, sources, and profile.
"""

import sys
import os
import json
import re
from pathlib import Path
from typing import Dict, List, Tuple, Optional

try:
    import yaml
except ImportError:
    print(json.dumps({"error": "pyyaml not installed. Run: pip install pyyaml"}))
    sys.exit(1)


# ---------------------------------------------------------------------------
# Jinja extraction helpers
# ---------------------------------------------------------------------------

def extract_refs(sql: str) -> List[str]:
    """Extract model names from {{ ref('model') }} calls."""
    return re.findall(r"\{\{\s*ref\s*\(\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}", sql)


def extract_sources(sql: str) -> List[Tuple[str, str]]:
    """Extract (source_name, table_name) from {{ source('src', 'tbl') }} calls."""
    return re.findall(
        r"\{\{\s*source\s*\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}",
        sql
    )


# ---------------------------------------------------------------------------
# Schema / sources YAML loading
# ---------------------------------------------------------------------------

def load_schema_files(models_dir: Path) -> Dict:
    """
    Walk the models directory and collect all model + source metadata from .yml files.
    Returns {"models": {name: {description, columns}}, "sources": {src.tbl: {...}}}
    """
    result = {"models": {}, "sources": {}}

    for yml_file in models_dir.rglob("*.yml"):
        try:
            with open(yml_file) as f:
                content = yaml.safe_load(f)
            if not isinstance(content, dict):
                continue

            # Model descriptions and columns
            for model in content.get("models", []):
                name = model.get("name", "")
                if not name:
                    continue
                result["models"][name] = {
                    "description": model.get("description", ""),
                    "columns": {
                        col["name"]: col.get("description", "")
                        for col in model.get("columns", [])
                        if "name" in col
                    },
                }

            # Source definitions
            for source in content.get("sources", []):
                source_name = source.get("name", "")
                source_database = source.get("database", "")
                source_schema = source.get("schema", source_name)

                for table in source.get("tables", []):
                    table_name = table.get("name", "")
                    if not table_name:
                        continue
                    key = f"{source_name}.{table_name}"
                    result["sources"][key] = {
                        "source_name": source_name,
                        "table_name": table_name,
                        "database": source_database,
                        "schema": source_schema,
                        "description": table.get("description", ""),
                        "columns": {
                            col["name"]: col.get("description", "")
                            for col in table.get("columns", [])
                            if "name" in col
                        },
                    }
        except Exception:
            pass  # Skip malformed YAML

    return result


# ---------------------------------------------------------------------------
# Profile loading
# ---------------------------------------------------------------------------

def find_profiles_yml(project_path: Path) -> Optional[str]:
    """Search for profiles.yml in standard locations."""
    candidates = [
        os.path.expanduser("~/.dbt/profiles.yml"),
        str(project_path / "profiles.yml"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def parse_profile(profiles_path: str, profile_name: str) -> Dict:
    """Extract connection details for the given profile + target."""
    with open(profiles_path) as f:
        profiles = yaml.safe_load(f)

    profile_data = profiles.get(profile_name, {})
    if not profile_data:
        # Fall back to first available profile
        if profiles:
            profile_name, profile_data = next(iter(profiles.items()))
        else:
            return {}

    target = profile_data.get("target", "dev")
    outputs = profile_data.get("outputs", {})
    cfg = outputs.get(target, {})

    return {
        "profile_name": profile_name,
        "target": target,
        "type": cfg.get("type", "postgres"),
        "host": cfg.get("host", "localhost"),
        "port": cfg.get("port", 5432),
        "database": cfg.get("dbname") or cfg.get("database", ""),
        "schema": cfg.get("schema", "public"),
        "user": cfg.get("user", ""),
        # Password intentionally omitted from data dict — run_query.py reads it directly
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    if len(sys.argv) < 2:
        print(json.dumps({"error": "Usage: parse_dbt_project.py <project_path>"}))
        sys.exit(1)

    project_path = Path(sys.argv[1]).resolve()
    dbt_project_file = project_path / "dbt_project.yml"

    if not dbt_project_file.exists():
        print(json.dumps({
            "error": f"dbt_project.yml not found in {project_path}. "
                     "Is this the right directory?"
        }))
        sys.exit(1)

    with open(dbt_project_file) as f:
        dbt_project = yaml.safe_load(f)

    project_name = dbt_project.get("name", "default")
    # dbt supports both "model-paths" (newer) and "source-paths" (older)
    model_paths = dbt_project.get("model-paths") or dbt_project.get("source-paths") or ["models"]
    profile_name_from_project = dbt_project.get("profile", project_name)

    # Load profiles.yml
    profiles_path = find_profiles_yml(project_path)
    profile = {}
    if profiles_path:
        profile = parse_profile(profiles_path, profile_name_from_project)
        profile["profiles_path"] = profiles_path
    else:
        profile = {
            "profiles_path": None,
            "error": "profiles.yml not found. Expected at ~/.dbt/profiles.yml"
        }

    target_database = profile.get("database", "")
    target_schema = profile.get("schema", "public")

    # Collect schema metadata from all model dirs
    all_schema = {"models": {}, "sources": {}}
    for mp in model_paths:
        models_dir = project_path / mp
        if models_dir.exists():
            partial = load_schema_files(models_dir)
            all_schema["models"].update(partial["models"])
            all_schema["sources"].update(partial["sources"])

    # Parse SQL model files
    models = {}
    for mp in model_paths:
        models_dir = project_path / mp
        if not models_dir.exists():
            continue

        for sql_file in sorted(models_dir.rglob("*.sql")):
            model_name = sql_file.stem
            with open(sql_file) as f:
                sql_content = f.read()

            refs = extract_refs(sql_content)
            sources = extract_sources(sql_content)
            schema_info = all_schema["models"].get(model_name, {})

            full_table = (
                f"{target_database}.{target_schema}.{model_name}"
                if target_database
                else f"{target_schema}.{model_name}"
            )

            models[model_name] = {
                "path": str(sql_file.relative_to(project_path)),
                "sql": sql_content,
                "description": schema_info.get("description", ""),
                "columns": schema_info.get("columns", {}),
                "refs": refs,
                "sources": [f"{s[0]}.{s[1]}" for s in sources],
                "full_table_name": full_table,
            }

    # Resolve sources to full table names
    resolved_sources = {}
    for key, src in all_schema["sources"].items():
        db = src.get("database") or target_database
        schema = src.get("schema", "public")
        table = src["table_name"]
        full_table = f"{db}.{schema}.{table}" if db else f"{schema}.{table}"
        resolved_sources[key] = {**src, "full_table_name": full_table}

    output = {
        "project_name": project_name,
        "profile": profile,
        "models": models,
        "sources": resolved_sources,
    }

    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
