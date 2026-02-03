#!/usr/bin/env python3
"""typecover — Python Type Annotation Coverage Reporter.

Like `interrogate` for docstrings, but for type hints. Measures what
percentage of your functions, methods, and variables have type annotations.

Usage:
    # Check a file
    typecover my_module.py

    # Check a project
    typecover src/

    # CI mode: fail if coverage below threshold
    typecover src/ --check 80

    # Show missing annotations
    typecover src/ --missing

Author: Molty (github.com/kriskimmerle/typecover)
License: MIT
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

__version__ = "0.1.0"

# ── Color helpers ──────────────────────────────────────────────────────

NO_COLOR = os.environ.get("NO_COLOR") is not None or not sys.stdout.isatty()


def _c(code: str, text: str) -> str:
    if NO_COLOR:
        return text
    return f"\033[{code}m{text}\033[0m"


def red(t: str) -> str:
    return _c("31", t)


def green(t: str) -> str:
    return _c("32", t)


def yellow(t: str) -> str:
    return _c("33", t)


def cyan(t: str) -> str:
    return _c("36", t)


def bold(t: str) -> str:
    return _c("1", t)


def dim(t: str) -> str:
    return _c("2", t)


# ── Data structures ──────────────────────────────────────────────────


@dataclass
class AnnotationInfo:
    """Info about a single annotatable item."""
    name: str
    kind: str  # "function", "method", "parameter", "return", "variable", "class-var"
    line: int
    has_annotation: bool
    parent: Optional[str] = None  # class name for methods

    @property
    def qualified_name(self) -> str:
        if self.parent:
            return f"{self.parent}.{self.name}"
        return self.name

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.qualified_name,
            "kind": self.kind,
            "line": self.line,
            "annotated": self.has_annotation,
        }


@dataclass
class FileCoverage:
    """Coverage stats for a single file."""
    path: str
    items: List[AnnotationInfo] = field(default_factory=list)
    parse_error: Optional[str] = None

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def annotated(self) -> int:
        return sum(1 for i in self.items if i.has_annotation)

    @property
    def missing(self) -> int:
        return self.total - self.annotated

    @property
    def coverage(self) -> float:
        if self.total == 0:
            return 100.0
        return (self.annotated / self.total) * 100

    def coverage_by_kind(self) -> Dict[str, Tuple[int, int]]:
        """Returns {kind: (annotated, total)} breakdown."""
        breakdown: Dict[str, List[int]] = {}
        for item in self.items:
            if item.kind not in breakdown:
                breakdown[item.kind] = [0, 0]
            breakdown[item.kind][1] += 1
            if item.has_annotation:
                breakdown[item.kind][0] += 1
        return {k: (v[0], v[1]) for k, v in breakdown.items()}

    def missing_items(self) -> List[AnnotationInfo]:
        return [i for i in self.items if not i.has_annotation]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "total": self.total,
            "annotated": self.annotated,
            "missing": self.missing,
            "coverage": round(self.coverage, 1),
            "items": [i.to_dict() for i in self.items],
        }


@dataclass
class ProjectCoverage:
    """Coverage stats for the whole project."""
    files: List[FileCoverage] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(f.total for f in self.files)

    @property
    def annotated(self) -> int:
        return sum(f.annotated for f in self.files)

    @property
    def missing(self) -> int:
        return self.total - self.annotated

    @property
    def coverage(self) -> float:
        if self.total == 0:
            return 100.0
        return (self.annotated / self.total) * 100

    @property
    def grade(self) -> str:
        pct = self.coverage
        if pct >= 95:
            return "A+"
        if pct >= 90:
            return "A"
        if pct >= 80:
            return "B"
        if pct >= 70:
            return "C"
        if pct >= 60:
            return "D"
        return "F"

    def coverage_by_kind(self) -> Dict[str, Tuple[int, int]]:
        breakdown: Dict[str, List[int]] = {}
        for f in self.files:
            for kind, (ann, tot) in f.coverage_by_kind().items():
                if kind not in breakdown:
                    breakdown[kind] = [0, 0]
                breakdown[kind][0] += ann
                breakdown[kind][1] += tot
        return {k: (v[0], v[1]) for k, v in breakdown.items()}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total": self.total,
            "annotated": self.annotated,
            "missing": self.missing,
            "coverage": round(self.coverage, 1),
            "grade": self.grade,
            "files": [f.to_dict() for f in self.files],
        }


# ── AST Analyzer ─────────────────────────────────────────────────────

# Names that are typically not annotated (test functions, dunders, etc.)
SKIP_PARAMS = {"self", "cls"}


class TypeCoverageVisitor(ast.NodeVisitor):
    """AST visitor that collects type annotation information."""

    def __init__(
        self,
        skip_dunders: bool = False,
        skip_private: bool = False,
        skip_tests: bool = False,
        include_variables: bool = True,
    ):
        self.items: List[AnnotationInfo] = []
        self.skip_dunders = skip_dunders
        self.skip_private = skip_private
        self.skip_tests = skip_tests
        self.include_variables = include_variables
        self._class_stack: List[str] = []

    def _should_skip(self, name: str) -> bool:
        if self.skip_dunders and name.startswith("__") and name.endswith("__"):
            return True
        if self.skip_private and name.startswith("_") and not name.startswith("__"):
            return True
        if self.skip_tests and name.startswith("test"):
            return True
        return False

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_func(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_func(node)

    def _visit_func(self, node) -> None:
        if self._should_skip(node.name):
            self.generic_visit(node)
            return

        parent = self._class_stack[-1] if self._class_stack else None
        kind = "method" if parent else "function"

        # Check return type annotation
        has_return = node.returns is not None
        self.items.append(AnnotationInfo(
            name=node.name,
            kind="return",
            line=node.lineno,
            has_annotation=has_return,
            parent=parent,
        ))

        # Check parameter annotations
        all_args = []
        all_args.extend(node.args.args)
        all_args.extend(node.args.posonlyargs)
        all_args.extend(node.args.kwonlyargs)
        if node.args.vararg:
            all_args.append(node.args.vararg)
        if node.args.kwarg:
            all_args.append(node.args.kwarg)

        for arg in all_args:
            if arg.arg in SKIP_PARAMS:
                continue

            has_ann = arg.annotation is not None
            self.items.append(AnnotationInfo(
                name=f"{node.name}({arg.arg})",
                kind="parameter",
                line=arg.lineno if hasattr(arg, 'lineno') else node.lineno,
                has_annotation=has_ann,
                parent=parent,
            ))

        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if self._should_skip(node.name):
            return

        self._class_stack.append(node.name)

        # Check class-level variable annotations
        if self.include_variables:
            for item in node.body:
                if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    self.items.append(AnnotationInfo(
                        name=item.target.id,
                        kind="class-var",
                        line=item.lineno,
                        has_annotation=True,
                        parent=node.name,
                    ))
                elif isinstance(item, ast.Assign):
                    for target in item.targets:
                        if isinstance(target, ast.Name):
                            # Assignment without annotation
                            self.items.append(AnnotationInfo(
                                name=target.id,
                                kind="class-var",
                                line=item.lineno,
                                has_annotation=False,
                                parent=node.name,
                            ))

        self.generic_visit(node)
        self._class_stack.pop()

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        """Module-level annotated assignment (x: int = 5)."""
        if not self.include_variables:
            return
        if self._class_stack:
            return  # Handled in visit_ClassDef

        if isinstance(node.target, ast.Name):
            name = node.target.id
            if not self._should_skip(name):
                self.items.append(AnnotationInfo(
                    name=name,
                    kind="variable",
                    line=node.lineno,
                    has_annotation=True,
                ))

    def visit_Assign(self, node: ast.Assign) -> None:
        """Module-level assignment without annotation."""
        if not self.include_variables:
            return
        if self._class_stack:
            return  # Handled in visit_ClassDef

        for target in node.targets:
            if isinstance(target, ast.Name):
                name = target.id
                # Skip UPPER_CASE constants (convention: they don't need annotations)
                if name.isupper():
                    continue
                if not self._should_skip(name):
                    self.items.append(AnnotationInfo(
                        name=name,
                        kind="variable",
                        line=node.lineno,
                        has_annotation=False,
                    ))


def analyze_file(
    path: str,
    skip_dunders: bool = False,
    skip_private: bool = False,
    skip_tests: bool = False,
    include_variables: bool = True,
) -> FileCoverage:
    """Analyze a single Python file for type annotation coverage."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            source = f.read()
    except Exception as e:
        return FileCoverage(path=path, parse_error=str(e))

    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as e:
        return FileCoverage(path=path, parse_error=f"SyntaxError: {e}")

    visitor = TypeCoverageVisitor(
        skip_dunders=skip_dunders,
        skip_private=skip_private,
        skip_tests=skip_tests,
        include_variables=include_variables,
    )
    visitor.visit(tree)

    return FileCoverage(path=path, items=visitor.items)


# ── File discovery ───────────────────────────────────────────────────

DEFAULT_EXCLUDES = {
    "__pycache__", ".git", ".tox", ".mypy_cache", ".pytest_cache",
    "node_modules", "venv", ".venv", "env", ".env", "build", "dist",
    ".eggs", "*.egg-info", ".nox", ".ruff_cache",
}


def find_python_files(
    path: str,
    exclude_dirs: Optional[Set[str]] = None,
) -> List[str]:
    """Find all Python files in a path."""
    if exclude_dirs is None:
        exclude_dirs = DEFAULT_EXCLUDES

    p = Path(path)

    if p.is_file():
        if p.suffix == ".py":
            return [str(p)]
        return []

    files = []
    for root, dirs, filenames in os.walk(str(p)):
        # Filter excluded dirs
        dirs[:] = [
            d for d in dirs
            if d not in exclude_dirs and not d.endswith(".egg-info")
        ]

        for f in sorted(filenames):
            if f.endswith(".py"):
                files.append(os.path.join(root, f))

    return files


# ── Display ──────────────────────────────────────────────────────────


def _pct_color(pct: float) -> str:
    """Color a percentage based on value."""
    s = f"{pct:.1f}%"
    if pct >= 90:
        return green(s)
    if pct >= 70:
        return yellow(s)
    return red(s)


def _bar(pct: float, width: int = 20) -> str:
    """Draw a coverage bar."""
    filled = int(pct / 100 * width)
    empty = width - filled
    if pct >= 90:
        return green("█" * filled) + dim("░" * empty)
    if pct >= 70:
        return yellow("█" * filled) + dim("░" * empty)
    return red("█" * filled) + dim("░" * empty)


def _display_summary(project: ProjectCoverage) -> None:
    """Display project summary."""
    print()
    grade = project.grade
    if grade.startswith("A"):
        grade_str = green(bold(grade))
    elif grade.startswith("B"):
        grade_str = green(bold(grade))
    elif grade.startswith("C"):
        grade_str = yellow(bold(grade))
    else:
        grade_str = red(bold(grade))

    print(f"  {bold('📝 Type Annotation Coverage')}  {grade_str}")
    print()
    print(f"  {'Coverage:':<16} {_pct_color(project.coverage)}  "
          f"({project.annotated}/{project.total} annotated)")
    print(f"  {'Missing:':<16} {project.missing}")
    print(f"  {'Files:':<16} {len(project.files)}")
    print()

    # Bar
    print(f"  {_bar(project.coverage, 40)} {_pct_color(project.coverage)}")
    print()


def _display_breakdown(project: ProjectCoverage) -> None:
    """Display coverage breakdown by kind."""
    print(bold("  Coverage by Kind"))
    print()

    kind_labels = {
        "return": "Return types",
        "parameter": "Parameters",
        "variable": "Variables",
        "class-var": "Class variables",
    }

    breakdown = project.coverage_by_kind()
    for kind in ["return", "parameter", "variable", "class-var"]:
        if kind not in breakdown:
            continue
        ann, tot = breakdown[kind]
        pct = (ann / tot * 100) if tot > 0 else 100.0
        label = kind_labels.get(kind, kind)
        print(f"  {label:<20} {_bar(pct, 15)} {_pct_color(pct):>8}  ({ann}/{tot})")

    print()


def _display_file_table(project: ProjectCoverage, show_all: bool = False) -> None:
    """Display per-file coverage table."""
    files = project.files
    if not show_all:
        # Only show files with < 100% coverage
        files = [f for f in files if f.coverage < 100 or f.parse_error]
        if not files:
            print(green("  All files have 100% type annotation coverage! 🎉"))
            print()
            return

    print(bold("  Per-File Coverage"))
    print()

    # Sort by coverage (lowest first)
    files = sorted(files, key=lambda f: f.coverage)

    path_width = min(50, max(len(f.path) for f in files) if files else 10)

    header = f"  {'File':<{path_width}}  {'Coverage':>10}  {'Annotated':>10}  {'Missing':>8}  {'Bar'}"
    print(bold(header))
    print("  " + "─" * (path_width + 45))

    for f in files:
        if f.parse_error:
            print(f"  {f.path:<{path_width}}  {red('ERROR'):>10}  {dim(f.parse_error[:30])}")
            continue

        path = f.path
        if len(path) > path_width:
            path = "..." + path[-(path_width - 3):]

        ratio = f"{f.annotated}/{f.total}"
        print(
            f"  {path:<{path_width}}  "
            f"{_pct_color(f.coverage):>10}  "
            f"{ratio:>10}  "
            f"{f.missing:>8}  "
            f"{_bar(f.coverage, 15)}"
        )

    print()


def _display_missing(project: ProjectCoverage, max_items: Optional[int] = None) -> None:
    """Display missing annotations."""
    print(bold("  Missing Annotations"))
    print()

    count = 0
    for f in sorted(project.files, key=lambda x: x.path):
        missing = f.missing_items()
        if not missing:
            continue

        print(f"  {dim(f.path)}")
        for item in missing:
            kind_label = {
                "return": "→",
                "parameter": "◆",
                "variable": "●",
                "class-var": "■",
            }.get(item.kind, "?")

            parent_str = f"{item.parent}." if item.parent else ""
            print(f"    {dim(f'L{item.line:>4}')} {kind_label} {parent_str}{item.name}")

            count += 1
            if max_items and count >= max_items:
                remaining = project.missing - count
                if remaining > 0:
                    print(f"\n  {dim(f'... and {remaining} more (use --missing to show all)')}")
                print()
                return

        print()

    if count == 0:
        print(green("  No missing annotations! 🎉"))
        print()

    # Legend
    print(dim("  Legend: → return type  ◆ parameter  ● variable  ■ class variable"))
    print()


# ── CLI ──────────────────────────────────────────────────────────────


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="typecover",
        description="Python type annotation coverage reporter.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            examples:
              # Check a file
              typecover my_module.py

              # Check a project
              typecover src/

              # CI mode: fail if below 80%%
              typecover src/ --check 80

              # Show missing annotations
              typecover src/ --missing

              # Exclude dunders and test functions
              typecover src/ --skip-dunders --skip-tests

              # Only check function signatures (no variables)
              typecover src/ --no-variables
        """),
    )

    parser.add_argument(
        "targets",
        nargs="*",
        default=["."],
        help="Files or directories to check (default: current directory)",
    )
    parser.add_argument(
        "--missing",
        action="store_true",
        help="Show all missing annotations",
    )
    parser.add_argument(
        "--check",
        type=float,
        metavar="PCT",
        help="CI mode: exit 1 if coverage below PCT%%",
    )
    parser.add_argument(
        "--skip-dunders",
        action="store_true",
        help="Skip __dunder__ methods",
    )
    parser.add_argument(
        "--skip-private",
        action="store_true",
        help="Skip _private methods/functions",
    )
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="Skip test_ functions",
    )
    parser.add_argument(
        "--no-variables",
        action="store_true",
        help="Don't check variable annotations (only function signatures)",
    )
    parser.add_argument(
        "--all-files",
        action="store_true",
        help="Show all files (including 100%% coverage)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output as JSON",
    )
    parser.add_argument(
        "-q", "--quiet",
        action="store_true",
        help="Suppress detailed output, show only summary line",
    )
    parser.add_argument(
        "-V", "--version",
        action="version",
        version=f"typecover {__version__}",
    )

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    # Collect all Python files
    all_files: List[str] = []
    for target in args.targets:
        all_files.extend(find_python_files(target))

    if not all_files:
        print(yellow("No Python files found."))
        return 0

    # Analyze
    project = ProjectCoverage()
    for path in all_files:
        file_cov = analyze_file(
            path,
            skip_dunders=args.skip_dunders,
            skip_private=args.skip_private,
            skip_tests=args.skip_tests,
            include_variables=not args.no_variables,
        )
        project.files.append(file_cov)

    # JSON output
    if args.json:
        print(json.dumps(project.to_dict(), indent=2))
        if args.check is not None and project.coverage < args.check:
            return 1
        return 0

    # Quiet mode
    if args.quiet:
        status = "PASS" if (args.check is None or project.coverage >= args.check) else "FAIL"
        icon = green("✓") if status == "PASS" else red("✗")
        print(f"{icon} {_pct_color(project.coverage)} type coverage "
              f"({project.annotated}/{project.total}) "
              f"Grade: {project.grade}")
        if args.check is not None and project.coverage < args.check:
            return 1
        return 0

    # Full output
    _display_summary(project)
    _display_breakdown(project)
    _display_file_table(project, show_all=args.all_files)

    if args.missing:
        _display_missing(project)
    elif project.missing > 0:
        _display_missing(project, max_items=15)

    # CI check
    if args.check is not None:
        if project.coverage < args.check:
            print(red(f"  ✗ FAIL: Coverage {project.coverage:.1f}% below {args.check}% threshold"))
            return 1
        else:
            print(green(f"  ✓ PASS: Coverage {project.coverage:.1f}% meets {args.check}% threshold"))

    return 0


if __name__ == "__main__":
    sys.exit(main())
