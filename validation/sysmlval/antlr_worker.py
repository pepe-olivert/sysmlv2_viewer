"""Subprocess worker: parse files with the generated ANTLR parser.

Run as ``python -I -B antlr_worker.py --validator ROOT FILE...``; prints one JSON
object. Kept dependency-free and separate so that an import failure or crash of
the parser is reported as a tool error, and so that no bytecode is
ever written into the parser directory.
"""

import importlib
import json
import sys
import traceback
from pathlib import Path


def main(argv):
    sys.dont_write_bytecode = True
    root = argv[argv.index("--validator") + 1]
    files = [a for i, a in enumerate(argv) if a != "--validator" and (i == 0 or argv[i - 1] != "--validator")]
    sys.path.insert(0, root)
    try:
        from antlr4 import CommonTokenStream, InputStream
        from antlr4.error.ErrorListener import ErrorListener

        classes = {}
        manifest = Path(root) / "parser-manifest.json"  # provider manifest of the generated parser: names its modules

        def load(dotted):
            module, cls = dotted.rsplit(".", 1)
            return importlib.import_module(module).__dict__[cls]

        for dialect, d in json.loads(manifest.read_text(encoding="utf-8"))["interface"]["dialects"].items():
            classes[dialect] = (load(d["lexer"]), load(d["parser"]))
    except Exception:
        print(json.dumps({"fatal": "IMPORT_FAILED", "traceback": traceback.format_exc()}))
        return

    results = []
    for f in files:
        path = Path(f)
        dialect = "kerml" if path.suffix == ".kerml" else "sysml"
        errors = []

        class Collector(ErrorListener):
            def __init__(self, source):
                self.source = source

            def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):  # noqa: N802
                errors.append({"source": self.source, "line": line, "column": column + 1, "message": msg,
                               "offendingText": getattr(offendingSymbol, "text", None)})

        entry = {"file": f, "dialect": dialect}
        try:
            text = path.read_text(encoding="utf-8")
            lexer_cls, parser_cls = classes[dialect]
            lexer = lexer_cls(InputStream(text))
            lexer.removeErrorListeners()
            lexer.addErrorListener(Collector("lexer"))
            parser = parser_cls(CommonTokenStream(lexer))
            parser.removeErrorListeners()
            parser.addErrorListener(Collector("parser"))
            parser.entryRuleRootNamespace()  # rule ends with EOF: the whole file must be consumed
            entry["completed"] = True
        except Exception:
            entry["completed"] = False
            entry["exception"] = traceback.format_exc()
        entry["errors"] = errors
        results.append(entry)
    print(json.dumps({"files": results}))


if __name__ == "__main__":
    main(sys.argv[1:])
