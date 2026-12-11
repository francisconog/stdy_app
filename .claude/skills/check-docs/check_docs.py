"""Mechanical checks of the project's docs against the code: what can be checked without reading.

    python3 .claude/skills/check-docs/check_docs.py [doc.md ...]     # from the repo root; default: every doc

Reports, per doc and line:
- links: relative links to files that don't exist, #anchors that match no heading;
- paths: `backtick` paths (with a slash, or a file name with an extension) that exist nowhere in the repo;
- names: `backtick` identifiers (functions, settings, hooks, flags, commands) that appear nowhere in the code;
- endpoints: the code map's endpoint table against frontend/openapi.json (both directions);
- commits: `abc1234` hashes (ROADMAP) that git doesn't know.

Findings are leads, not verdicts: a name may be gone from the code because the doc is stale, or be a word that
was never code. The skill's reading pass decides. Standard library only.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DOCS = ["README.md", "CLAUDE.md", "ROADMAP.md", "CHANGELOG.md", "backend/README.md", "frontend/README.md",
        "backend/ingest/README.md", "backend/docs/*.md", ".claude/skills/*/SKILL.md"]
SKIP_DIRS = {"node_modules", ".git", "__pycache__", "dist", "staticfiles", ".venv", ".pytest_cache"}
CODE_EXT = {".py", ".ts", ".tsx", ".css", ".yml", ".yaml", ".toml", ".json", ".html", ".cfg", ".ini", ".sh",
            ".example", ".po", ""}
# Names from Django, React or the web server that the docs mention for context, not defined in our code
EXTERNAL = {"dangerouslySetInnerHTML", "SESSION_COOKIE_AGE", "RawSQL", "HttpOnly", "client_max_body_size",
            "_e2e"}  # the temporary test account's name


def data_dir() -> Path:
    """backend/data (out of git, but for a few files). A git worktree has only those: then the main checkout's."""
    local = ROOT / "backend" / "data"
    git = [subprocess.run(["git", "rev-parse", flag], cwd=ROOT, capture_output=True, text=True).stdout.strip()
           for flag in ("--git-dir", "--git-common-dir")]
    if not all(git) or (ROOT / git[0]).resolve() == (ROOT / git[1]).resolve():
        return local  # the main checkout itself (or no git)
    main = (ROOT / git[1]).resolve().parent / "backend" / "data"
    return main if main.exists() else local


DATA = data_dir()


def files(base: Path):
    """The repo's files, without dependencies and build outputs, as (path, path relative to the repo).
    backend/data (out of git) is included, from the main checkout in a worktree: the docs name its files."""
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in filenames:
            p = Path(dirpath) / f
            yield p, p.relative_to(base)
    if base == ROOT and ROOT not in DATA.parents:
        for p, rel in files(DATA):
            yield p, Path("backend", "data", rel)


def corpus():
    """The code's text (backend/data: only its YAML), every file and folder name, the Python class names."""
    text, names = [], set()
    for p, rel in files(ROOT):
        names.update(rel.parts)
        names.add(p.stem)
        in_data = DATA in p.parents
        if (p.suffix in (".yaml", ".yml") if in_data else p.suffix in CODE_EXT) and p.stat().st_size < 2_000_000:
            text.append(p.read_text(encoding="utf-8", errors="ignore"))
    code = "\n".join(text)
    return code, names, {c.lower() for c in re.findall(r"^class (\w+)", code, re.M)}


def is_table(name: str, classes: set[str]) -> bool:
    """A database table (<app>_<model>, or <app>_<model>_<field> for a many-to-many) or one of Django's
    many-to-many columns."""
    if m := re.fullmatch(r"(?:from|to)_(\w+)_id", name):  # columns of a many-to-many to the same model
        return m.group(1) in classes
    app, _, rest = name.partition("_")
    if app in ("auth", "django"):
        return True
    return app in ("accounts", "audit", "brands", "content", "materials", "study", "teaching") and \
        any(rest == c or rest.startswith(c + "_") for c in classes)


def path_exists(tok: str, every_file: set[str]) -> bool:
    t = tok.split(":")[0].removeprefix("./").rstrip("/")
    candidates = [t]
    if re.search(r"\.\w+$", t.rsplit("/", 1)[-1]):  # module.function: the module's file
        candidates.append(t.rsplit(".", 1)[0] + ".py")
    else:
        candidates.append(t + ".py")
    prefix = re.compile(rf"(^|/){re.escape(t)}[^/]*$")  # a file name's start, as in `migrations/0002`–`0009`
    if "/" in t and any(prefix.search(f) for f in every_file):
        return True
    for c in candidates:
        if (ROOT / c).exists() or (ROOT / "backend" / c).exists() or \
                any(f == c or f.endswith("/" + c) or f.startswith(c + "/") or ("/" + c + "/") in ("/" + f)
                    for f in every_file):
            return True
    return False


def slug(heading: str) -> str:  # GitHub's anchor for a heading
    s = re.sub(r"[`*\[\]()]", "", heading.strip().lower())
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    out, seen = set(), {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := re.match(r"#{1,6} (.+)", line):
            a = slug(m.group(1))
            n = seen.get(a, 0)
            seen[a] = n + 1
            out.add(a if n == 0 else f"{a}-{n}")
    return out


def norm_path(p: str) -> str:
    return re.sub(r"\{[^}]+\}|<[^>]+>|:[a-z_]+\b", "{}", p.split("?")[0].rstrip("/"))


def endpoint_rows(text: str):
    """(method, path, line) from the code map's endpoint table: `| GET / PUT | `/a`, `/b` | ...`."""
    for i, line in enumerate(text.splitlines(), 1):
        if m := re.match(r"\| ((?:GET|POST|PUT|PATCH|DELETE)(?: / (?:GET|POST|PUT|PATCH|DELETE))*) \| ([^|]+)\|",
                         line):
            for method in m.group(1).split(" / "):
                for path in re.findall(r"`([^`]+)`", m.group(2)):
                    yield method, norm_path(path), i


def hidden_endpoints(code: str) -> set[tuple[str, str]]:
    """(method, path) of Ninja routes left out of the API schema (`include_in_schema=False`, e.g. a brand's logo,
    a file rather than JSON): they're real endpoints the schema doesn't list. Paths are the router's, without the
    mount prefix."""
    found = set()
    for m in re.finditer(r"@router\.(get|post|put|patch|delete)\(\s*\"([^\"]+)\"[^)]*include_in_schema=False", code):
        found.add((m.group(1).upper(), norm_path(m.group(2))))
    return found


def main(argv):
    docs = [ROOT / a for a in argv] if argv else sorted({p for g in DOCS for p in ROOT.glob(g)})
    code, names, classes = corpus()
    every_file = {rel.as_posix() for _, rel in files(ROOT)}
    findings = []

    def add(doc, line, kind, what):
        findings.append((doc.relative_to(ROOT).as_posix(), line, kind, what))

    for doc in docs:
        text = doc.read_text(encoding="utf-8")
        in_fence = False
        for i, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            # links
            for target in re.findall(r"\]\(([^)\s]+)\)", re.sub(r"`[^`\n]*`", "", line)):
                if target.startswith(("http:", "https:", "mailto:")) or re.search(r"[<>…]", target):
                    continue
                file, _, anchor = target.partition("#")
                dest = (doc.parent / file).resolve() if file else doc
                if not dest.exists():
                    add(doc, i, "link", f"{target}: no such file")
                elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
                    add(doc, i, "link", f"{target}: no heading with that anchor")
            # backticks
            for tok in re.findall(r"`([^`\n]+)`", line):
                tok = tok.strip()
                if " " in tok or not tok or tok.startswith(("/", "http:", "https:")) or tok in EXTERNAL or \
                        re.search(r"[<>{}*=]|\.\.\.|…|NN", tok):
                    continue
                if re.fullmatch(r"[0-9a-f]{7,40}", tok):
                    if subprocess.run(["git", "cat-file", "-e", f"{tok}^{{commit}}"], cwd=ROOT,
                                      capture_output=True).returncode:
                        add(doc, i, "commit", f"{tok}: not a commit")
                    continue
                if tok.startswith(".") and "/" not in tok:  # an extension: .apkg, .test.ts
                    continue
                pathlike = "/" in tok or re.search(r"\.(py|tsx?|md|css|json|ya?ml|toml|sh|apkg|po|html)$", tok)
                if pathlike:
                    if not path_exists(tok, every_file):
                        add(doc, i, "path", tok)
                    continue
                ident = re.fullmatch(r"(--?[a-z][\w-]*|[A-Za-z_][\w]*(?:\.[A-Za-z_]\w*)*)(\(\))?", tok)
                if not ident:
                    continue
                name = ident.group(1)
                # only names that look like code: snake_case, camelCase, CONSTANTS, dotted, flags, calls
                if not (re.search(r"_|[a-z][A-Z]|^[A-Z0-9_]{3,}$|\.|^--", name) or ident.group(2)):
                    continue
                if name.startswith("-"):  # a command-line flag, as the parser spells it
                    if re.search(rf"[\"']{re.escape(name)}[\"'=]", code):
                        continue
                    add(doc, i, "name", tok)
                    continue
                last = name.split(".")[-1]
                # a column `x_id` is the field `x` in the code; other names may end in _id themselves
                if last in names or is_table(last, classes) or any(
                        re.search(rf"(?<![\w-]){re.escape(n)}(?![\w])", code) for n in {last, last.removesuffix("_id")}):
                    continue
                add(doc, i, "name", tok)

    # the code map's endpoint table against the API schema
    spec = json.loads((ROOT / "frontend/openapi.json").read_text(encoding="utf-8"))
    api = {(m.upper(), norm_path(p)) for p, ops in spec["paths"].items() for m in ops}
    code_map = ROOT / "backend/docs/code-map.md"
    rows = list(endpoint_rows(code_map.read_text(encoding="utf-8")))
    documented = {(m, p) for m, p, _ in rows}
    for m, p in sorted(api - documented):
        add(code_map, 0, "endpoint", f"{m} {p}: in the API, not in the endpoint table")
    hidden = hidden_endpoints(code)
    for m, p, i in rows:
        if (m, p) not in api and not any(m == hm and p.endswith(hp) for hm, hp in hidden):
            add(code_map, i, "endpoint", f"{m} {p}: in the table, not in the API")

    for doc, line, kind, what in findings:
        print(f"{doc}:{line}\t{kind}\t{what}")
    print(f"{len(findings)} finding(s) in {len(docs)} doc(s)", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])
