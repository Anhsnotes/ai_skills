"""Command-line interface for the KMS decision-support system."""

from __future__ import annotations

import json
import sys
import textwrap

from .client import KMSClient


def _hr(char="─", width=72):
    print(char * width)


def _wrap(text: str, indent: str = "  ") -> str:
    return textwrap.fill(text, width=72, initial_indent=indent, subsequent_indent=indent)


def _client(args) -> KMSClient:
    return KMSClient(db_path=args.get("db", "kms.db"))


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------

def cmd_ingest(args: list[str], opts: dict):
    if not args:
        print("Usage: ai-kms ingest <file> [--title 'My Title'] [--type policy]")
        return
    file_path = args[0]
    title = opts.get("title")
    doc_type = opts.get("type", "policy")
    with _client(opts) as kms:
        print(f"Ingesting {file_path} …")
        doc = kms.ingest_file(file_path, title=title, doc_type=doc_type)
        _hr()
        print(f"  Document ID : {doc.id}")
        print(f"  Title       : {doc.title}")
        print(f"  Type        : {doc.doc_type}")
        print(f"  Chunks      : {doc.chunk_count}")
        _hr()
        # Report extracted knowledge
        kms2 = kms  # reuse the same connection
        rules = kms2.list_rules()
        objects = kms2.list_business_objects()
        print(f"Knowledge base now contains {len(objects)} business object(s) and {len(rules)} rule(s).")


def cmd_ingest_text(args: list[str], opts: dict):
    """Read text from stdin and ingest it."""
    if not args:
        print("Usage: echo 'text...' | ai-kms ingest-text <title>")
        return
    title = " ".join(args)
    text = sys.stdin.read().strip()
    if not text:
        print("No text provided on stdin.")
        return
    with _client(opts) as kms:
        print(f"Ingesting text '{title}' …")
        doc = kms.ingest_text(text, title=title, doc_type=opts.get("type", "policy"))
        print(f"  Ingested: {doc.id}  ({doc.chunk_count} chunk(s))")


def cmd_decide(args: list[str], opts: dict):
    """Evaluate context against all active rules."""
    if not args:
        print("Usage: ai-kms decide '{\"field\": value, ...}' [--question 'Is this compliant?']")
        return
    try:
        context = json.loads(args[0])
    except json.JSONDecodeError as e:
        print(f"Invalid JSON context: {e}")
        return
    question = opts.get("question", "")
    object_type = opts.get("type")
    with _client(opts) as kms:
        print("Evaluating decision rules …")
        result = kms.decide(context, question=question, object_type=object_type)
        _hr("═")
        print(f"  DECISION: {result.decision}")
        _hr("═")

        print("\nDecision path:")
        _hr()
        for node in result.decision_path:
            fired = "✓" if node.condition_met else "✗"
            print(f"  {fired}  {node.rule_name}")
            print(f"      Condition : {node.condition_description}")
            if node.context_values:
                print(f"      Context   : {node.context_values}")
            print(f"      Outcome   : {node.outcome}")
            if node.outcome_detail:
                print(f"      Detail    : {node.outcome_detail}")
        _hr()

        if result.evidence:
            print("\nSupporting evidence:")
            _hr()
            for ev in result.evidence:
                print(f"  Rule    : {ev.rule_name}")
                print(f"  Source  : {ev.doc_title}" + (f", page {ev.page_number}" if ev.page_number else ""))
                print(_wrap(f'"{ev.verbatim}"'))
                print()
            _hr()

        print("\nExplanation:")
        print(_wrap(result.explanation))
        _hr()


def cmd_rules(args: list[str], opts: dict):
    """List all active decision rules."""
    with _client(opts) as kms:
        rules = kms.list_rules(object_type=opts.get("type"))
        if not rules:
            print("No rules found.")
            return
        print(f"{len(rules)} active rule(s):\n")
        for r in rules:
            _hr()
            print(f"  [{r.id[:8]}] {r.name}  (priority={r.priority}, type={r.object_type})")
            if r.description:
                print(_wrap(r.description))
            print(f"  Condition : {r.condition.description}")
            print(f"  Outcome   : {r.action.outcome}  — {r.action.outcome_detail}")
            if r.sources:
                s = r.sources[0]
                print(f"  Source    : {s.doc_title}" + (f", p.{s.page_number}" if s.page_number else ""))
        _hr()


def cmd_objects(args: list[str], opts: dict):
    """List business objects."""
    with _client(opts) as kms:
        objects = kms.list_business_objects(object_type=opts.get("type"))
        if not objects:
            print("No business objects found.")
            return
        print(f"{len(objects)} business object(s):\n")
        for obj in objects:
            _hr()
            print(f"  [{obj.id[:8]}] {obj.name}  ({obj.object_type})")
            if obj.description:
                print(_wrap(obj.description))
            if obj.attributes:
                print(f"  Attributes: {obj.attributes}")
        _hr()


def cmd_amend(args: list[str], opts: dict):
    """Validate a proposed rule amendment."""
    if len(args) < 2:
        print("Usage: ai-kms amend <rule-id> '{proposed change JSON}' [--rationale '...']")
        return
    rule_id = args[0]
    try:
        change = json.loads(args[1])
    except json.JSONDecodeError as e:
        print(f"Invalid JSON change: {e}")
        return
    rationale = opts.get("rationale", "")
    with _client(opts) as kms:
        print(f"Validating amendment for rule {rule_id} …")
        v = kms.validate_amendment(rule_id, change, rationale=rationale)
        _hr("═")
        status = "✓ VALID" if v.is_valid else "✗ INVALID"
        print(f"  Amendment {v.amendment_id[:8]}  —  {status}")
        _hr("═")
        print(f"\nOverall assessment:")
        print(_wrap(v.overall_assessment))
        if v.conflicts:
            print(f"\nConflicts ({len(v.conflicts)}):")
            for c in v.conflicts:
                print(f"  • [{c.rule_id[:8]}] {c.rule_name}: {c.description}")
        if v.scenario_impacts:
            print(f"\nScenario impacts ({len(v.scenario_impacts)}):")
            for s in v.scenario_impacts:
                desired = "✓ desired" if s.is_desired_change else "⚠ undesired"
                print(f"  • {s.scenario_description}")
                print(f"    {s.current_outcome} → {s.proposed_outcome}  [{desired}]")
        if v.side_effects:
            print(f"\nSide effects:")
            for se in v.side_effects:
                print(f"  • {se}")
        if v.recommendations:
            print(f"\nRecommendations:")
            for r in v.recommendations:
                print(f"  • {r}")
        _hr()
        print(f"\nAmendment ID: {v.amendment_id}")
        print("To apply:  ai-kms apply-amendment <amendment-id>")


def cmd_apply_amendment(args: list[str], opts: dict):
    if not args:
        print("Usage: ai-kms apply-amendment <amendment-id>")
        return
    with _client(opts) as kms:
        rule_id = kms.apply_amendment(args[0])
        print(f"Amendment applied. Rule {rule_id} has been updated.")


def cmd_docs(args: list[str], opts: dict):
    """List ingested documents."""
    with _client(opts) as kms:
        docs = kms.list_documents()
        if not docs:
            print("No documents ingested yet.")
            return
        print(f"{len(docs)} document(s):\n")
        for d in docs:
            print(f"  [{d.id[:8]}] {d.title}  ({d.doc_type}, {d.chunk_count} chunks)")


COMMANDS = {
    "ingest":            (cmd_ingest,           "ingest <file> [--title ...] [--type policy]"),
    "ingest-text":       (cmd_ingest_text,       "ingest-text <title>  (reads stdin)"),
    "decide":            (cmd_decide,            "decide '{...}' [--question '...'] [--type ...]"),
    "rules":             (cmd_rules,             "rules [--type ...]"),
    "objects":           (cmd_objects,           "objects [--type ...]"),
    "amend":             (cmd_amend,             "amend <rule-id> '{...}' [--rationale '...']"),
    "apply-amendment":   (cmd_apply_amendment,   "apply-amendment <amendment-id>"),
    "docs":              (cmd_docs,              "docs"),
}


def _print_help():
    print("Regulatory Compliance KMS — powered by Claude\n")
    print("Usage:  ai-kms <command> [args] [options]\n")
    print("Commands:")
    for _, (_, help_text) in COMMANDS.items():
        print(f"  {help_text}")
    print("\nGlobal options:")
    print("  --db <path>    SQLite database path (default: kms.db)")


def _parse_argv(argv: list[str]) -> tuple[str, list[str], dict]:
    """Very lightweight arg parser — no external dependencies."""
    if not argv:
        return "", [], {}
    cmd = argv[0]
    args: list[str] = []
    opts: dict = {}
    i = 1
    while i < len(argv):
        tok = argv[i]
        if tok.startswith("--"):
            key = tok[2:]
            if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
                opts[key] = argv[i + 1]
                i += 2
            else:
                opts[key] = True
                i += 1
        else:
            args.append(tok)
            i += 1
    return cmd, args, opts


def main(argv: list[str] | None = None):
    argv = (argv or sys.argv)[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        _print_help()
        return

    cmd, args, opts = _parse_argv(argv)
    if cmd not in COMMANDS:
        print(f"Unknown command: {cmd}")
        _print_help()
        sys.exit(1)

    COMMANDS[cmd][0](args, opts)


if __name__ == "__main__":
    main()
