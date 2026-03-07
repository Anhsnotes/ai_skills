#!/usr/bin/env python3
"""
Execute a SQL query against Postgres using credentials from profiles.yml.

Usage:
  python run_query.py --profiles ~/.dbt/profiles.yml --profile my_project \
    --sql "SELECT * FROM analytics.orders" --limit 100

Output: JSON {"columns": [...], "rows": [...], "row_count": N, "truncated": bool, "limit": N}
"""

import sys
import os
import json
import argparse
from typing import Optional

try:
    import yaml
except ImportError:
    print(json.dumps({"error": "pyyaml not installed. Run: pip install pyyaml"}))
    sys.exit(1)


def get_connection_info(profiles_path: str, profile_name: Optional[str]) -> dict:
    """Read connection details from profiles.yml."""
    expanded = os.path.expanduser(profiles_path)
    if not os.path.exists(expanded):
        raise FileNotFoundError(f"profiles.yml not found at {profiles_path}")

    with open(expanded) as f:
        profiles = yaml.safe_load(f)

    if profile_name and profile_name in profiles:
        profile_data = profiles[profile_name]
    else:
        # Fall back to first available profile
        profile_data = next(iter(profiles.values()))

    target = profile_data.get("target", "dev")
    cfg = profile_data.get("outputs", {}).get(target, {})

    return {
        "host": cfg.get("host", "localhost"),
        "port": int(cfg.get("port", 5432)),
        "database": cfg.get("dbname") or cfg.get("database"),
        "user": cfg.get("user"),
        "password": cfg.get("password"),
    }


def execute_query(conn_info: dict, sql: str, limit: int = 100) -> dict:
    """Execute SQL and return results capped at limit rows."""
    try:
        import psycopg2
        import psycopg2.extras
    except ImportError:
        return {"error": "psycopg2 not installed. Run: pip install psycopg2-binary"}

    stripped_sql = sql.strip().rstrip(";")

    # Wrap in a subquery to apply limit + detect truncation
    wrapped = f"SELECT * FROM ({stripped_sql}) _q LIMIT {limit + 1}"

    conn = None
    try:
        conn = psycopg2.connect(
            host=conn_info["host"],
            port=conn_info["port"],
            dbname=conn_info["database"],
            user=conn_info["user"],
            password=conn_info["password"],
        )
        cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cursor.execute(wrapped)

        rows = cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]

        truncated = len(rows) > limit
        if truncated:
            rows = rows[:limit]

        return {
            "columns": columns,
            "rows": [list(dict(row).values()) for row in rows],
            "row_count": len(rows),
            "truncated": truncated,
            "limit": limit,
        }
    except Exception as e:
        return {"error": str(e)}
    finally:
        if conn:
            conn.close()


def main():
    parser = argparse.ArgumentParser(description="Execute SQL via dbt profiles.yml")
    parser.add_argument("--profiles", required=True, help="Path to profiles.yml")
    parser.add_argument("--profile", default=None, help="Profile name to use")
    parser.add_argument("--sql", required=True, help="SQL query to execute")
    parser.add_argument("--limit", type=int, default=100, help="Max rows to return")
    args = parser.parse_args()

    try:
        conn_info = get_connection_info(args.profiles, args.profile)
        result = execute_query(conn_info, args.sql, args.limit)
        print(json.dumps(result, indent=2, default=str))
    except Exception as e:
        print(json.dumps({"error": str(e)}))
        sys.exit(1)


if __name__ == "__main__":
    main()
