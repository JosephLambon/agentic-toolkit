#!/usr/bin/env python3
"""Turn each reviewer's report into one GitHub PR review.

Usage:
  python3 review.py plan --out DIR [--redact ROLE ...]
  python3 review.py submit --out DIR --role ROLE [--evidence-url URL]

Reads DIR/state.json (written by prepare.py) and DIR/reports/<role>.md.

plan picks each role's review event, splits the report, and prints one JSON
object. For each role it writes:
- <role>.review.md: the report without its Evidence section; a link to the
  evidence comment replaces that section at submit time.
- <role>.evidence.md, only when "hasEvidence": post it as a normal PR comment
  (so its files can be attached), then pass that comment's URL to submit.
- <role>.review.json: the API payload (event, pinned commit, inline comments).
A role whose report can't be parsed gets "error" instead and no files.

Event rules, in order:
1. Verdict "Not ready" -> REQUEST_CHANGES. Verdict Ready or Ready after
   minor fixes, confidence above 85%, and no blocker or major finding in any
   report (either origin), and all four roles have complete, readable
   reports -> APPROVE. Anything else, including the verdict
   "Incomplete", -> COMMENT.
2. All reviews come from one account, and GitHub counts only that account's
   latest approve/request-changes. So when any role requests changes, the
   others' APPROVE becomes COMMENT; otherwise a later approval would cancel it.
   "standingReview" is the account's current approve/request-changes state on
   the PR: if it is CHANGES_REQUESTED and any role would APPROVE, ask the user.
3. GitHub refuses approve/request-changes from the PR's author, so on your
   own PR every event becomes COMMENT (the verdict stays in the body).

Inline comments come from DIR/reports/<role>.inline.json:
[{"id": "B1", "path": "src/a.py", "line": 42, "body": "..."}]. Only lines
inside the PR diff's hunks (new side) can carry one; GitHub rejects the whole
review otherwise. The rest are listed under "notInline" and stay in the
findings table. "missingInline" lists findings whose WHY cites a diff line
but have no inline entry.

--redact ROLE (repeatable) is for exploit details on a public repo: first
replace <role>.md with the redacted text (keep the verdict line and the
findings table's ID and severity columns). plan remembers the role in
reports/redacted.json for later runs, then drops the role's inline
comments and evidence, and the review says details are shared privately.

submit posts DIR/reports/<role>.review.json, prints the review's URL, and
records it in <role>.submitted.json; it refuses to post a role twice. If
GitHub rejects the inline comments (422), it retries once with them moved
into the body. If the PR head has moved past the reviewed commit, an APPROVE
is sent as COMMENT ("approvalWithheld"). It refuses when evidence exists but no --evidence-url is given,
when the body links a local file, or when the body is over GitHub's limit.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROLES = ("feature", "bugs", "performance", "security")
VERDICT_RE = re.compile(r"\*\*Verdict:\*\*\s*\*?(Ready after minor fixes|Ready|Not ready|Incomplete)\*?"
                        r"\s*[-–—|·]\s*\*\*Confidence:\*\*\s*\*?(High|Medium|Low)\*?\s*\((\d{1,3})\s*%\)")
SEVERITIES = ("blocker", "major", "minor")
LINK_RE = re.compile(r"\]\(\s*<?([^)\s>]+)")
CITE_RE = re.compile(r"([\w.\-/]+\.\w+):(\d+)")
PLACEHOLDER = "<!-- evidence-link -->"
APPROVE_ABOVE = 85
MAX_BODY = 65536


class Fail(Exception):
    pass


def run(cmd, stdin=None, check=True):
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, input=stdin)
    except FileNotFoundError:
        raise Fail(f"`{cmd[0]}` isn't installed or isn't on PATH.")
    if check and result.returncode != 0:
        raise Fail(f"`{' '.join(cmd[:5])} ...` failed: {(result.stderr or result.stdout).strip()}")
    return result


def load_state(out):
    state = Path(out).resolve() / "state.json"
    if not state.exists():
        raise Fail(f"No {state}: run prepare.py first.")
    data = json.loads(state.read_text())
    if "head" not in data:
        raise Fail(f"{state} is from an older prepare.py; re-run prepare.py with a new --out.")
    return data


def diff_lines(state):
    """{path: set of new-side line numbers GitHub can comment on} (GitHub shows 3 context lines)."""
    diff = run(["git", "-C", state["repoPath"], "-c", "core.quotePath=false", "diff", "--no-color",
                "--no-ext-diff", "-U3", "--src-prefix=a/", "--dst-prefix=b/",
                state["mergeBase"], state["head"]]).stdout
    lines, path, old_left, new_left, new = {}, None, 0, 0, 0
    for line in diff.splitlines():
        if old_left > 0 or new_left > 0:
            tag = line[:1]
            if tag in (" ", "+") and path:
                lines.setdefault(path, set()).add(new)
            if tag in (" ", "+"):
                new, new_left = new + 1, new_left - 1
            if tag in (" ", "-"):
                old_left -= 1
        elif line.startswith("+++ "):
            path = None if line[4:] == "/dev/null" else line[6:]
        elif line.startswith("@@"):
            m = re.match(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            old_left = int(m.group(1) or 1)
            new, new_left = int(m.group(2)), int(m.group(3) or 1)
    return lines


def sections(text):
    """Split into (start, end, heading) for each '### ' section, ignoring fenced blocks."""
    lines, starts, fenced = text.splitlines(keepends=True), [], False
    offset = 0
    for line in lines:
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("### "):
            starts.append((offset, line[4:].strip()))
        offset += len(line)
    return [(s, starts[i + 1][0] if i + 1 < len(starts) else len(text), h)
            for i, (s, h) in enumerate(starts)]


def clean(cell):
    return cell.strip().strip("*`_ ").strip()


def findings(text, role):
    """[(id, severity, why)] from the Findings table; fails on rows it can't read."""
    rows = []
    for start, end, heading in sections(text):
        if heading != "Findings":
            continue
        for line in text[start:end].splitlines():
            if not line.startswith("|") or re.match(r"^\|[\s:|-]+\|?$", line):
                continue
            cells = [clean(c) for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            if cells[0].upper() == "ID":
                continue
            if not re.fullmatch(r"[FBPS]\d+", cells[0]) or len(cells) < 2 or cells[1].lower() not in SEVERITIES:
                raise Fail(f"{role}.md: can't read findings row {line.strip()[:80]!r}; "
                           "ID must be like B1 and severity blocker, major or minor.")
            rows.append((cells[0], cells[1].lower(), cells[4] if len(cells) > 4 else ""))
        if not rows and "No findings." not in text[start:end]:
            raise Fail(f"{role}.md: Findings section has no readable rows and doesn't say 'No findings.'")
    return rows


def local_links(text):
    """Link targets gh would treat as local files (as attachments.mjs does)."""
    text = re.sub(r"^\s*(```|~~~).*?^\s*\1[^\n]*$", "", text, flags=re.M | re.S)
    text = re.sub(r"(`+)(?:(?!\1).)+?\1", "", text, flags=re.S)
    return [t for t in LINK_RE.findall(text)
            if not re.match(r"^[a-z][a-z0-9+.-]*:", t, re.I) and not t.startswith("#")]


def read_inline(path, role):
    if not path.exists():
        return []
    try:
        items = json.loads(path.read_text())
    except json.JSONDecodeError as err:
        raise Fail(f"{path.name} isn't valid JSON: {err}")
    if not isinstance(items, list):
        raise Fail(f"{path.name} must be a JSON array.")
    for i, item in enumerate(items):
        if not (isinstance(item, dict) and isinstance(item.get("path"), str)
                and isinstance(item.get("line"), int) and isinstance(item.get("body"), str)):
            raise Fail(f"{path.name} item {i} needs string path, integer line and string body.")
    return items


def plan_role(role, reports, commentable, redact):
    for suffix in ("review.json", "review.md", "evidence.md"):
        (reports / f"{role}.{suffix}").unlink(missing_ok=True)
    text = (reports / f"{role}.md").read_text()
    verdict = VERDICT_RE.search(text)
    if not verdict:
        raise Fail(f"{role}.md has no line like '**Verdict:** Ready - **Confidence:** High (90%)'.")
    rows = findings(text, role)
    word, confidence = verdict.group(1), int(verdict.group(3))

    evidence_file = reports / f"{role}.evidence.md"
    evidence = next((s for s in sections(text) if s[2] == "Evidence"), None)
    has_evidence = False
    if evidence:
        start, end, _ = evidence
        content = text[start:end].split("\n", 1)[1].strip() if "\n" in text[start:end] else ""
        if redact:
            replacement = "### Evidence\nDetails are shared privately with the maintainers.\n\n"
        elif content:
            title = text.lstrip().splitlines()[0].lstrip("# ").strip()
            evidence_file.write_text(f"## {title}: evidence\n\n{content}\n")
            replacement, has_evidence = f"### Evidence\n{PLACEHOLDER}\n\n", True
        else:
            replacement = ""
        text = text[:start] + replacement + text[end:]
    (reports / f"{role}.review.md").write_text(text.rstrip() + "\n")

    inline, not_inline, covered = [], [], set()
    for item in [] if redact else read_inline(reports / f"{role}.inline.json", role):
        path = item["path"].removeprefix("./")
        if item["line"] in commentable.get(path, ()):
            inline.append({"path": path, "line": item["line"], "side": "RIGHT", "body": item["body"]})
            covered.add(item.get("id"))
        else:
            not_inline.append(f"{item.get('id', '?')} {path}:{item['line']}")
    missing = [fid for fid, _, why in rows if fid not in covered and not redact
               and any(int(n) in commentable.get(p.removeprefix("./"), ()) for p, n in CITE_RE.findall(why))]
    return {"verdict": word, "confidence": confidence, "serious": [f for f, s, _ in rows if s != "minor"],
            "hasEvidence": has_evidence, "inline": inline, "notInline": not_inline, "missingInline": missing}


def plan(out, redact):
    state = load_state(out)
    reports = Path(out).resolve() / "reports"
    host = ["--hostname", state["host"]]
    viewer = run(["gh", "api", *host, "user", "--jq", ".login"]).stdout.strip()
    own_pr = viewer.lower() == state["author"].lower()
    past = json.loads(run(["gh", "api", *host, "--paginate", "--slurp",
                           f"repos/{state['repo']}/pulls/{state['number']}/reviews"]).stdout)
    standing = next((r["state"] for r in reversed([r for page in past for r in page])
                     if r["user"]["login"].lower() == viewer.lower()
                     and r["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")), None)
    commentable = diff_lines(state)
    record = reports / "redacted.json"
    redact = set(redact) | set(json.loads(record.read_text()) if record.exists() else [])
    record.write_text(json.dumps(sorted(redact)))

    roles = {}
    for role in ROLES:
        if (reports / f"{role}.md").exists():
            try:
                roles[role] = plan_role(role, reports, commentable, role in redact)
            except Fail as err:
                roles[role] = {"error": str(err)}
    if not roles:
        raise Fail(f"No reports in {reports}.")

    ok = {r: v for r, v in roles.items() if "error" not in v}
    any_serious = any(v["serious"] for v in ok.values())
    complete = len(ok) == len(ROLES) and all(v["verdict"] != "Incomplete" for v in ok.values())
    for v in ok.values():
        if v["verdict"] == "Not ready":
            v["event"], v["reason"] = "REQUEST_CHANGES", "verdict is Not ready"
        elif v["verdict"] == "Incomplete":
            v["event"], v["reason"] = "COMMENT", "incomplete pass"
        elif any_serious:
            v["event"], v["reason"] = "COMMENT", "a blocker or major finding exists in this run"
        elif not complete:
            v["event"], v["reason"] = "COMMENT", "not every role has a complete, readable report"
        elif v["confidence"] <= APPROVE_ABOVE:
            v["event"], v["reason"] = "COMMENT", f"confidence {v['confidence']}% is not above {APPROVE_ABOVE}%"
        else:
            v["event"], v["reason"] = "APPROVE", f"{v['verdict']}, {v['confidence']}%, no blocker or major findings"
    requested = any(v["event"] == "REQUEST_CHANGES" for v in ok.values())
    for role, v in ok.items():
        if own_pr and v["event"] != "COMMENT":
            v["reason"] += f"; was {v['event']}, but GitHub refuses that on your own PR"
            v["event"] = "COMMENT"
        elif requested and v["event"] == "APPROVE":
            v["reason"] += "; was APPROVE, but another role requests changes"
            v["event"] = "COMMENT"
        (reports / f"{role}.review.json").write_text(json.dumps(
            {"commit_id": state["head"], "event": v["event"], "comments": v.pop("inline")}, indent=1))
        v["inline"] = len(json.loads((reports / f"{role}.review.json").read_text())["comments"])
        del v["serious"], v["verdict"], v["confidence"]
    return {"pr": state["url"], "viewer": viewer, "ownPr": own_pr,
            "standingReview": standing, "roles": roles}


def submit(out, role, evidence_url):
    state = load_state(out)
    reports = Path(out).resolve() / "reports"
    record = reports / f"{role}.submitted.json"
    if record.exists():
        raise Fail(f"{role} was already submitted: {json.loads(record.read_text())['url']}. Not posting twice.")
    payload_file = reports / f"{role}.review.json"
    if not payload_file.exists():
        raise Fail(f"No {payload_file}: run `review.py plan --out {out}` first.")
    payload = json.loads(payload_file.read_text())
    body = (reports / f"{role}.review.md").read_text()
    if PLACEHOLDER in body:
        if not evidence_url:
            raise Fail(f"{role} has evidence: post {role}.evidence.md as a comment first, then pass "
                       "its URL with --evidence-url (on a retry, reuse the comment already posted).")
        body = body.replace(PLACEHOLDER, f"Proof for these findings: {evidence_url}")
    if local_links(body):
        raise Fail(f"{role}.review.md links local files outside Evidence: {local_links(body)}. "
                   "Move them under ### Evidence and re-run plan.")
    payload["body"] = body
    redacted = reports / "redacted.json"
    if role in (json.loads(redacted.read_text()) if redacted.exists() else []) and payload["comments"]:
        raise Fail(f"{role} is redacted but its payload has inline comments: re-run plan.")
    live = run(["gh", "api", "--hostname", state["host"],
                f"repos/{state['repo']}/pulls/{state['number']}", "--jq", ".head.sha"]).stdout.strip()
    planned = payload["event"]
    if live != state["head"] and planned == "APPROVE":
        payload["event"] = "COMMENT"
    if len(body) > MAX_BODY:
        raise Fail(f"{role} body is {len(body)} characters; GitHub's limit is {MAX_BODY}.")
    endpoint = f"repos/{state['repo']}/pulls/{state['number']}/reviews"
    post = ["gh", "api", "--hostname", state["host"], "--method", "POST", endpoint, "--input", "-"]
    result = run(post, stdin=json.dumps(payload), check=False)
    moved = False
    if result.returncode != 0 and payload["comments"] and "422" in result.stderr + result.stdout:
        lines = "\n".join(f"- `{c['path']}:{c['line']}`: {c['body']}" for c in payload["comments"])
        payload["body"] += f"\n### Line comments\n{lines}\n"
        payload["comments"], moved = [], True
        result = run(post, stdin=json.dumps(payload), check=False)
    if result.returncode != 0:
        raise Fail(f"GitHub refused the review: {(result.stderr or result.stdout).strip()}")
    review = json.loads(result.stdout)
    summary = {"role": role, "event": review.get("state"), "url": review.get("html_url"),
               "inline": len(payload["comments"]), "inlineMovedToBody": moved,
               "approvalWithheld": planned != payload["event"]}
    record.write_text(json.dumps(summary, indent=1))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("action", choices=("plan", "submit"))
    parser.add_argument("--out", required=True, help="the folder given to prepare.py")
    parser.add_argument("--role", choices=ROLES, help="submit: which report")
    parser.add_argument("--evidence-url", help="submit: URL of the role's evidence comment")
    parser.add_argument("--redact", action="append", default=[], choices=ROLES,
                        help="plan: drop inline comments and evidence for this role")
    args = parser.parse_args(argv)
    try:
        if args.action == "plan":
            result = plan(args.out, set(args.redact))
        else:
            if not args.role:
                parser.error("submit needs --role")
            result = submit(args.out, args.role, args.evidence_url)
    except Fail as err:
        print(f"review.py: {err}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
