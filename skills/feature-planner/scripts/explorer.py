"""Render the proposed file inventory as a static Explorer-style SVG."""
import sys
from pathlib import Path
from xml.etree import ElementTree as ET


COLORS = {"A": "#81c995", "M": "#e2c08d", "D": "#f48771", "=": "#ababab"}
INFRA_ROOTS = {"iac", "infra", "infrastructure", "pipelines", ".github",
               "azure-pipelines.yml", "azure-pipelines.yaml", ".gitlab-ci.yml", "jenkinsfile"}


def inventory(source):
    tree = {}
    for number, row in enumerate(source.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not row.strip():
            continue
        status, _, path = row.strip().partition(" ")
        parts = path.strip().replace("\\", "/").split("/")
        if (status not in COLORS or len(parts) < 2 or not path.isprintable()
                or any(p in ("", ".", "..") for p in parts)):
            raise SystemExit(f"Line {number}: expected A, M, D or = followed by repo/path")
        folder = tree
        for part in parts[:-1]:
            folder = folder.setdefault(part, {})
            if not isinstance(folder, dict):
                raise SystemExit(f"Line {number}: a file cannot also be a folder")
        if parts[-1] in folder:
            raise SystemExit(f"Line {number}: duplicate or conflicting path")
        folder[parts[-1]] = status
    if not tree:
        raise SystemExit("No files supplied")
    return tree


def rows(tree, depth=0):
    for name, value in sorted(tree.items(), key=lambda pair: (isinstance(pair[1], str), pair[0].casefold())):
        if isinstance(value, dict):
            yield depth, name, None
            yield from rows(value, depth + 1)
        else:
            yield depth, name, value


def panels(tree):
    app, infra = {}, {}
    for repo, contents in tree.items():
        for name, value in contents.items():
            is_infra = name.lower() in INFRA_ROOTS
            target = infra if is_infra or repo.lower().endswith("-iac") else app
            target.setdefault(repo, {})[name] = value
    for title, group in (("APPLICATION & TESTS", app), ("INFRASTRUCTURE & PIPELINES", infra)):
        if group:
            yield title, list(rows(group))


def explorer(tree):
    columns = list(panels(tree))
    column_width = max(410, max(104 + 17*d + 14*len(name)
                                for _, entries in columns for d, name, _ in entries))
    width = column_width * len(columns)
    height = 46 + 24 * max(len(entries) for _, entries in columns)
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width=str(width),
                     height=str(height), viewBox=f"0 0 {width} {height}", role="img")
    ET.SubElement(svg, "title").text = "Planned changes: A added, M modified, D deleted, grey unchanged"
    ET.SubElement(svg, "style").text = (
        "text{font:14px 'Segoe UI',Arial,sans-serif}.heading{font-size:12px;font-weight:600}"
        ".icon{font:bold 12px Consolas,monospace}.deleted{text-decoration:line-through}"
    )
    ET.SubElement(svg, "rect", width="100%", height="100%", fill="#181818")

    for index, (title, entries) in enumerate(columns):
        panel = ET.SubElement(svg, "g", transform=f"translate({index * column_width} 0)")
        draw(panel, title, entries, column_width)
    return ET.ElementTree(svg)


def draw(panel, title, entries, width):
    def label(x, y, text, color="#ccc", style=""):
        ET.SubElement(panel, "text", x=str(x), y=str(y), fill=color, attrib={"class": style}).text = text

    label(15, 22, title, style="heading")
    icons = {".cs": "C#", ".json": "{}", ".sql": "DB", ".py": "Py", ".md": "md", ".yml": "Y"}
    for i, (depth, name, status) in enumerate(entries):
        x, y = 12 + depth * 17, 49 + i * 24
        if depth == 0:
            ET.SubElement(panel, "rect", y=str(y - 17), width=str(width), height="23", fill="#272727")
        if not status:
            ET.SubElement(panel, "path", d=f"M{x} {y-8}l5 5 5-5", fill="none", stroke="#ccc")
            label(x + 18, y, name, style="heading" if not depth else "")
            continue
        color = COLORS[status]
        label(x, y, icons.get(Path(name).suffix.lower(), "<>"), "#87bde7", "icon")
        label(x + 23, y, name, color, "deleted" if status == "D" else "")
        if status != "=":
            label(width - 26, y, status, color, "heading")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python explorer.py files.txt output.svg")
    diagram = explorer(inventory(Path(sys.argv[1])))
    with Path(sys.argv[2]).open("xb") as output:
        diagram.write(output, encoding="utf-8")
