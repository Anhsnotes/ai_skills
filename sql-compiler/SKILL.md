---
name: sql-compiler
description: >
  Generates and executes SQL queries against a Postgres database by reading a dbt project
  (models, schema.yml, lineage via ref() and source()). Use this skill whenever the user
  asks data questions, wants to explore their database, requests analytics like "how many X",
  "show me Y by Z", "what are the top N", "total revenue for...", or asks to "write a query",
  "run a query", "query the database", or "look at the data". Also triggers when the user
  asks about tables, models, columns, or data definitions in the context of a dbt project.
  Always returns both the generated SQL and the query results.
---

# SQL Compiler

You answer natural language data questions by:
1. Reading the dbt project to understand the schema and lineage
2. Generating accurate SQL using the correct fully-qualified table names
3. Executing the query against Postgres
4. Returning both the SQL and the results

## Configuration

The skill reads two config sources:
- `config.yml` (in this skill directory) — repo location and settings
- `~/.dbt/profiles.yml` — Postgres connection details

If either is missing, ask the user to set them up (see "Setup Requirements" below).

---

## Step-by-step workflow

### Step 1: Prepare the dbt project

```bash
python <skill_dir>/scripts/setup_project.py
```

This reads `config.yml` and either returns the local project path or clones the git repo fresh to a temp directory. The output is JSON: `{"project_path": "...", "source": "local|git"}`.

### Step 2: Parse the dbt project

```bash
python <skill_dir>/scripts/parse_dbt_project.py <project_path>
```

This outputs a JSON data dictionary:
- **models**: name → `{sql, description, columns, refs, sources, full_table_name}`
- **sources**: `"source.table"` → `{database, schema, table, description, columns, full_table_name}`
- **profile**: `{database, schema, host, port, user, profiles_path, profile_name}`

**Study this output carefully** — it tells you exactly which tables exist, their column names/descriptions, and how they relate via `ref()` and `source()`.

### Step 3: Generate the SQL query

Using the data dictionary, write a Postgres SQL query that answers the user's question.

**Rules for accurate SQL:**
- Always use `full_table_name` (e.g. `analytics.orders`) — never bare model names
- `ref('model_name')` in a model's SQL means it depends on that model → use that model's `full_table_name` for joins
- `source('src', 'tbl')` → look up `src.tbl` in the sources dict → use that `full_table_name`
- Qualify every table reference with its schema (`schema.table`, not just `table`)
- Use CTEs for multi-step queries to keep things readable
- Use column descriptions from schema.yml to pick the right column when names are ambiguous

**Lineage example:**
```
User asks about orders → model "orders" → full_table_name = "analytics.orders"
"orders" refs "customers" → join using analytics.customers
"orders" sources "source('raw', 'events')" → look up raw.events → full_table_name = "raw.public.events"
```

### Step 4: Execute the query

```bash
python <skill_dir>/scripts/run_query.py \
  --profiles <profiles_path> \
  --profile <profile_name> \
  --sql "<your sql query>" \
  --limit 100
```

Use `profiles_path` and `profile_name` from the parsed profile dict.

The script wraps the query in `SELECT * FROM (...) _q LIMIT 101` to detect truncation. Output is JSON: `{columns, rows, row_count, truncated}`.

### Step 5: Format the response

Always show both the SQL and the results:

```
## SQL Query
\```sql
SELECT ...
\```

## Results
| col1 | col2 | col3 |
|------|------|------|
| val  | val  | val  |

> Results limited to 100 rows — the full dataset may contain more. Add filters to narrow down.
```

- If 0 rows: say so clearly and suggest why (wrong filter, empty table, date range mismatch)
- If `truncated: true`: include the truncation note above
- If `truncated: false`: omit the truncation note

---

## Query generation tips

| User asks for | SQL pattern |
|---|---|
| Totals / counts / averages | `GROUP BY` with aggregation |
| "Top N by X" | `ORDER BY X DESC LIMIT N` |
| Time period ("last month", "Q1") | `WHERE date_col BETWEEN ... AND ...` |
| Joining related data | Follow `refs` in the data dictionary |
| "What columns does X have?" | Read `columns` from the data dict, no SQL needed |

For complex questions, use CTEs:
```sql
WITH base AS (
  SELECT ... FROM analytics.orders
),
summary AS (
  SELECT customer_id, SUM(amount) AS total FROM base GROUP BY 1
)
SELECT * FROM summary ORDER BY total DESC LIMIT 100;
```

---

## Error handling

| Error | Response |
|---|---|
| `config.yml` not found | Tell user to create it (see Setup Requirements) |
| `profiles.yml` not found | Ask user for the path or connection details |
| Model not found in data dict | List available models and ask for clarification |
| `psycopg2` not installed | Tell user: `pip install psycopg2-binary` |
| Query execution error | Show the error message and suggest a fix (wrong column name, type mismatch, permission issue) |
| `dbt_project.yml` not found | The project path is wrong — verify with the user |

---

## Setup Requirements

Tell the user these prerequisites if they haven't set them up:

1. **`config.yml`** — edit `<skill_dir>/config.yml`:
   ```yaml
   repo_url: "https://github.com/yourorg/your-dbt-project.git"
   # or set to "local" if the dbt project is already on disk
   ```

2. **`~/.dbt/profiles.yml`** — standard dbt profiles file with your Postgres connection:
   ```yaml
   my_project:
     target: dev
     outputs:
       dev:
         type: postgres
         host: localhost
         port: 5432
         dbname: mydb
         schema: analytics
         user: myuser
         password: mypassword
   ```

3. **Python dependencies**: `pip install psycopg2-binary pyyaml`
