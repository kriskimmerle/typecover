# typecover

**Python type annotation coverage reporter.** Like [`interrogate`](https://github.com/econchick/interrogate) for docstrings, but for type hints. Measures what percentage of your functions, methods, parameters, and variables have type annotations.

Zero dependencies. A-F grading. CI integration.

## Why?

| Tool | What it checks |
|------|---------------|
| `mypy` | Type **correctness** (are types right?) |
| `pyright` | Type **correctness** + completeness score |
| `interrogate` | **Docstring** coverage |
| **typecover** | Type **annotation** coverage (do annotations exist?) |

mypy and pyright tell you if your types are *correct*. typecover tells you if they *exist*.

## Install

```bash
curl -O https://raw.githubusercontent.com/kriskimmerle/typecover/main/typecover.py
chmod +x typecover.py
```

## Quick Start

### Check a file

```bash
python typecover.py my_module.py
```

Output:
```
  📝 Type Annotation Coverage  A

  Coverage:        94.4%  (17/18 annotated)
  Missing:         1
  Files:           1

  █████████████████████████████████████░░░ 94.4%

  Coverage by Kind

  Return types         ███████████████   100.0%  (6/6)
  Parameters           ███████████████   100.0%  (6/6)
  Variables            █████████░░░░░░    66.7%  (2/3)
  Class variables      ███████████████   100.0%  (3/3)
```

### Check a project

```bash
python typecover.py src/
```

### Show missing annotations

```bash
python typecover.py src/ --missing
```

```
  Missing Annotations

  src/utils.py
    L   4 → greet               (missing return type)
    L   4 ◆ greet(name)         (missing parameter type)
    L  31 ■ Config.name         (missing class variable type)
    L  46 ● result              (missing variable type)

  Legend: → return type  ◆ parameter  ● variable  ■ class variable
```

### CI mode

```bash
# Fail if coverage below 80%
python typecover.py src/ --check 80
```

```yaml
# GitHub Actions
- name: Type coverage check
  run: python typecover.py src/ --check 80
```

### Quiet mode

```bash
python typecover.py src/ -q
# Output: ✓ 94.4% type coverage (17/18) Grade: A
```

## Usage

```
typecover [targets...] [options]

Targets:
  targets                  Files or directories (default: current directory)

Filters:
  --skip-dunders           Skip __dunder__ methods
  --skip-private           Skip _private functions/methods
  --skip-tests             Skip test_ functions
  --no-variables           Only check function signatures (no variables)

Output:
  --missing                Show all missing annotations
  --all-files              Show all files (including 100% coverage)
  --json                   Output as JSON
  -q, --quiet              One-line summary only

CI:
  --check PCT              Exit 1 if coverage below PCT%
```

## What Gets Checked

| Item | Symbol | Example |
|------|--------|---------|
| Return types | → | `def foo() -> int:` |
| Parameters | ◆ | `def foo(x: int):` |
| Module variables | ● | `count: int = 0` |
| Class variables | ■ | `class C: name: str` |

### What's Skipped by Default

- `self` and `cls` parameters (always skipped)
- `UPPER_CASE` constants (convention: no annotation needed)
- Files in `__pycache__`, `.git`, `venv`, `node_modules`, etc.

### Optional Skips

- `--skip-dunders`: Skip `__init__`, `__str__`, etc.
- `--skip-private`: Skip `_helper`, `_internal`, etc.
- `--skip-tests`: Skip `test_something` functions
- `--no-variables`: Only check function/method signatures

## Grading

| Coverage | Grade |
|----------|-------|
| ≥ 95% | A+ |
| ≥ 90% | A |
| ≥ 80% | B |
| ≥ 70% | C |
| ≥ 60% | D |
| < 60% | F |

## Tips

- **Start with `--no-variables`** — Function signatures matter more than variable annotations
- **Use `--skip-dunders`** — `__init__` return types are always `None`, not that informative
- **Gradual adoption** — Set `--check` to your current coverage and ratchet up over time
- **Combine with mypy** — typecover ensures annotations exist, mypy ensures they're correct

## Requirements

- Python 3.9+
- No dependencies

## License

MIT
