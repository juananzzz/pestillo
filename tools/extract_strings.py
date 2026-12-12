"""List every translatable string (calls to _("...")) in the package.

    python3 tools/extract_strings.py            # print them
    python3 tools/extract_strings.py --check    # report strings missing from each locale
"""
import ast
import json
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "src" / "pestillo"


def strings() -> list[str]:
    found = set()
    for path in PKG.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "_" and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                found.add(node.args[0].value)
    return sorted(found)


if __name__ == "__main__":
    all_strings = strings()
    if "--check" not in sys.argv:
        print(json.dumps(all_strings, indent=1, ensure_ascii=False))
        sys.exit(0)
    bad = False
    for f in sorted((PKG / "locales").glob("*.json")):
        table = json.loads(f.read_text(encoding="utf-8"))
        missing = [s for s in all_strings if s not in table]
        extra = [s for s in table if s not in all_strings]
        print(f"{f.stem}: {len(all_strings) - len(missing)}/{len(all_strings)}"
              + (f", missing {len(missing)}" if missing else "")
              + (f", unused {len(extra)}" if extra else ""))
        for s in missing:
            print("   -", repr(s))
        bad |= bool(missing)
    sys.exit(1 if bad else 0)
