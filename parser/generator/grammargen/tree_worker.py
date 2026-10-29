"""Subprocess worker: parse files with one parser provider and print a canonical digest of every parse tree.

    python -I -B tree_worker.py --root PYTHON_ROOT FILE...   ->  one JSON object on stdout

The canonical form of a tree is a pre-order sequence: ``(ruleName`` for rule nodes, ``)`` at their end, and
``line:col:tokenText`` for terminals (``!`` prefix for error nodes). Two parsers that produce the same canonical
form produce the same input to every listener-based consumer (rule names, nesting, token text and positions).
Error positions are compared; ANTLR error *messages* are recorded but not compared because they list expected
tokens in token-type order, which differs between grammars that define the same tokens in a different order.

Kept dependency-free and isolated: each provider runs in its own interpreter, so two providers never share
``sys.modules``.
"""

import hashlib
import importlib
import json
import sys
import traceback
from pathlib import Path


def load_classes(root):
    manifest = Path(root) / "parser-manifest.json"
    classes = {}
    if manifest.is_file():
        for dialect, d in json.loads(manifest.read_text(encoding="utf-8"))["interface"]["dialects"].items():
            lx, ps = (d["lexer"].rsplit(".", 1), d["parser"].rsplit(".", 1))
            classes[dialect] = (getattr(importlib.import_module(lx[0]), lx[1]),
                                getattr(importlib.import_module(ps[0]), ps[1]))
    else:
        for dialect, name in (("sysml", "SysMLv2"), ("kerml", "KerMLv2")):
            pkg = f"LoggingParsers.{name}"
            classes[dialect] = (getattr(importlib.import_module(f"{pkg}.{name}Lexer"), f"{name}Lexer"),
                                getattr(importlib.import_module(f"{pkg}.{name}Parser"), f"{name}Parser"))
    return classes


def canonical(tree, rule_names):
    from antlr4.tree.Tree import ErrorNode, TerminalNode

    out = []
    stack = [tree]
    while stack:
        node = stack.pop()
        if node is None:
            out.append(")")
            continue
        if isinstance(node, TerminalNode):
            tok = node.getSymbol()
            prefix = "!" if isinstance(node, ErrorNode) else ""
            out.append(f"{prefix}{tok.line}:{tok.column}:{tok.text}")
            continue
        out.append("(" + rule_names[node.getRuleIndex()])
        stack.append(None)
        kids = list(node.getChildren()) if node.children else []
        stack.extend(reversed(kids))
    return out


def main(argv):
    sys.dont_write_bytecode = True
    sys.setrecursionlimit(20000)
    root = argv[argv.index("--root") + 1]
    keep = "--keep-trees" in argv
    files = [a for i, a in enumerate(argv) if not a.startswith("--") and argv[i - 1] != "--root"]
    sys.path.insert(0, root)
    try:
        from antlr4 import CommonTokenStream, InputStream
        from antlr4.error.ErrorListener import ErrorListener

        classes = load_classes(root)
    except Exception:
        print(json.dumps({"fatal": "IMPORT_FAILED", "traceback": traceback.format_exc()}))
        return
    results = {}
    for f in files:
        dialect = "kerml" if f.endswith(".kerml") else "sysml"
        errors = []

        class Collector(ErrorListener):
            def __init__(self, source):
                self.source = source

            def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):  # noqa: N802
                errors.append([self.source, line, column + 1, getattr(offendingSymbol, "text", None), msg])

        entry = {"dialect": dialect}
        try:
            lexer_cls, parser_cls = classes[dialect]
            lexer = lexer_cls(InputStream(Path(f).read_text(encoding="utf-8")))
            lexer.removeErrorListeners()
            lexer.addErrorListener(Collector("lexer"))
            tokens = CommonTokenStream(lexer)
            parser = parser_cls(tokens)
            parser.removeErrorListeners()
            parser.addErrorListener(Collector("parser"))
            tree = parser.entryRuleRootNamespace()
            tokens.fill()
            form = canonical(tree, parser.ruleNames)
            hidden = [f"{t.line}:{t.column}:{t.text}" for t in tokens.tokens if t.channel != 0]
            entry.update({
                "treeSha256": hashlib.sha256("\n".join(form).encode("utf-8")).hexdigest(),
                "hiddenSha256": hashlib.sha256("\n".join(hidden).encode("utf-8")).hexdigest(),
                "nodes": sum(1 for x in form if x.startswith("(")),
                "rulesUsed": sorted({x[1:] for x in form if x.startswith("(")}),
                "errors": errors,
            })
            if keep:
                entry["tree"] = form
        except Exception:
            entry["exception"] = traceback.format_exc()
        results[f] = entry
    print(json.dumps({"files": results}))


if __name__ == "__main__":
    main(sys.argv[1:])
