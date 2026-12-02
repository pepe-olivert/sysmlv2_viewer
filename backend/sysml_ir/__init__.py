"""sysml_ir — SysML v2 model extraction into a normalized intermediate representation.

Pipeline: discover .sysml files -> parse with the generated ANTLR parser
-> extract elements with an ANTLR listener -> resolve names
across files -> emit a versioned JSON intermediate representation (IR).
"""

__version__ = "0.1.1"
SCHEMA_VERSION = "1.1.0"
