"""Command-line interface for the knowledge management system."""

import sys
import textwrap
from .knowledge_base import KnowledgeBase


def _hr(char="-", width=60):
    print(char * width)


def _print_doc(doc, verbose=False):
    print(f"  ID:      {doc.id}")
    print(f"  Title:   {doc.title}")
    print(f"  Tags:    {', '.join(doc.tags) or '(none)'}")
    print(f"  Summary: {doc.summary or '(none)'}")
    print(f"  Created: {doc.created_at[:19]}")
    if verbose:
        _hr()
        print(textwrap.fill(doc.content, width=72, initial_indent="  ", subsequent_indent="  "))


def cmd_add(kb: KnowledgeBase, args: list[str]):
    """add <title> -- reads content from stdin"""
    if not args:
        print("Usage: kms add <title>")
        print("Then paste your content. Press Ctrl+D (EOF) when done.")
        return
    title = " ".join(args)
    print(f"Paste content for '{title}' (Ctrl+D to finish):")
    content = sys.stdin.read().strip()
    if not content:
        print("No content provided.")
        return
    doc = kb.add_document(title, content)
    print(f"\nAdded document:")
    _print_doc(doc)


def cmd_list(kb: KnowledgeBase, _args):
    docs = kb.list_documents()
    if not docs:
        print("Knowledge base is empty.")
        return
    print(f"Knowledge base — {len(docs)} document(s):\n")
    for doc in docs:
        _hr()
        _print_doc(doc)
    _hr()


def cmd_get(kb: KnowledgeBase, args: list[str]):
    if not args:
        print("Usage: kms get <id>")
        return
    doc = kb.get_document(args[0])
    if not doc:
        print(f"Document not found: {args[0]}")
        return
    _hr()
    _print_doc(doc, verbose=True)
    _hr()


def cmd_delete(kb: KnowledgeBase, args: list[str]):
    if not args:
        print("Usage: kms delete <id>")
        return
    ok = kb.delete_document(args[0])
    print("Deleted." if ok else f"Document not found: {args[0]}")


def cmd_search(kb: KnowledgeBase, args: list[str]):
    if not args:
        print("Usage: kms search <query>")
        return
    query = " ".join(args)
    results = kb.search(query)
    if not results:
        print("No relevant documents found.")
        return
    print(f"\nSearch results for '{query}':\n")
    for r in results:
        _hr()
        print(f"  Score:  {r['relevance_score']:.2f}")
        print(f"  Reason: {r['reason']}")
        _print_doc(r["document"])
    _hr()


def cmd_ask(kb: KnowledgeBase, args: list[str]):
    if not args:
        print("Usage: kms ask <question>")
        return
    question = " ".join(args)
    answer = kb.ask(question)
    _hr()
    print(textwrap.fill(answer, width=72))
    _hr()


def cmd_overview(kb: KnowledgeBase, _args):
    overview = kb.summarize_kb()
    _hr()
    print(textwrap.fill(overview, width=72))
    _hr()


COMMANDS = {
    "add": (cmd_add, "add <title>          Add a document (content from stdin)"),
    "list": (cmd_list, "list                 List all documents"),
    "get": (cmd_get, "get <id>             Show full document"),
    "delete": (cmd_delete, "delete <id>          Delete a document"),
    "search": (cmd_search, "search <query>       Semantic search"),
    "ask": (cmd_ask, "ask <question>       Answer a question from the knowledge base"),
    "overview": (cmd_overview, "overview             Summarize the whole knowledge base"),
}


def print_help():
    print("Knowledge Management System — powered by Claude\n")
    print("Usage:  python main.py <command> [args]\n")
    print("Commands:")
    for _, (_, help_text) in COMMANDS.items():
        print(f"  {help_text}")


def run(argv: list[str] | None = None):
    args = (argv or sys.argv)[1:]
    if not args or args[0] in ("-h", "--help", "help"):
        print_help()
        return

    cmd = args[0]
    rest = args[1:]

    if cmd not in COMMANDS:
        print(f"Unknown command: {cmd}")
        print_help()
        sys.exit(1)

    kb = KnowledgeBase()
    COMMANDS[cmd][0](kb, rest)
