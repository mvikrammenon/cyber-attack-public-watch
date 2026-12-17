#!/usr/bin/env python3
"""Verification markers for Cyber watch. See VERIFY.md.

  python3 tools/check.py init               add markers to entries that have none
  python3 tools/check.py due [--limit 25]   list entries due for a re-check
  python3 tools/check.py mark ID page|excerpt [--open] [--every DAYS]
  python3 tools/check.py validate
"""
import argparse, datetime as dt, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILES = ("data.json", "me.json", "warnings.json")
TODAY = dt.date.today()

def load():
    return {f: json.loads((ROOT / f).read_text()) for f in FILES}

def compact(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))

def rows(xs):
    return "[\n" + ",\n".join(compact(x) for x in xs) + "\n]"

def save(d):
    # one entry per line, so each daily diff is readable
    for f in ("data.json", "me.json"):
        body = ",\n".join(f"{compact(k)}:{rows(v) if isinstance(v, list) else compact(v)}" for k, v in d[f].items())
        (ROOT / f).write_text("{\n" + body + "\n}\n")
    (ROOT / "warnings.json").write_text(rows(d["warnings.json"]) + "\n")

# Positional rows keep their marker at a fixed index; objects keep it under "check".
SLOT = {"incidents": 11, "government": 7, "companies": 6, "week": 5}

def entries(d):
    """Yield (id, kind, container, key, label, url)."""
    data, me = d["data.json"], d["me.json"]
    for name, pre in (("incidents", "i"), ("government", "g"), ("companies", "c")):
        for r in data[name]:
            k = SLOT[name]
            if name == "incidents":
                yield f"{pre}|{r[0]}|{r[4]}", name, r, k, f"{r[3]}: {r[4]}", r[9]
            elif name == "government":
                yield f"{pre}|{r[0]}|{r[1][:30]}", name, r, k, f"{r[0]}: {r[1][:60]}", r[6]
            else:
                yield f"{pre}|{r[0]}", name, r, k, r[0], r[5]
    for r in me["week"]:
        where = ",".join(r[4]) if len(r) > 4 and r[4] else "all"
        yield f"w|{r[0]}|{where}", "week", r, SLOT["week"], r[0], r[3]
    for p in me["places"]:
        yield f"p|{p['id']}", "places", p, "check", p["name"], p["url"]
    for _, items in me["groups"]:
        for it in items:
            yield f"k|{it['id']}", "checklist", it, "check", it["t"], it["url"]
    for w in d["warnings.json"]:
        yield f"x|{w['title']}", "warnings", w, "check", w["title"], w["links"][0][1]

def get(c, k):
    if isinstance(c, list):
        return c[k] if len(c) > k else None
    return c.get(k)

def put(c, k, v):
    if isinstance(c, list):
        c.extend([None] * (k + 1 - len(c)))
    c[k] = v

def interval(kind, row, m):
    if kind == "incidents":
        if m.get("open") or row[6] == "u" or row[7] == "x":
            return 2
        if (TODAY - dt.date.fromisoformat(row[0])).days < 14:
            return 4
        return 90 if m.get("passes", 0) >= 2 else 30
    if kind in ("warnings", "week") or m.get("open"):
        return 5
    return 30

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("validate")
    sub.add_parser("due").add_argument("--limit", type=int, default=25)
    mk = sub.add_parser("mark")
    mk.add_argument("id")
    mk.add_argument("how", choices=["page", "excerpt"])
    mk.add_argument("--open", action="store_true")
    mk.add_argument("--every", type=int)
    a = ap.parse_args()
    d = load()
    all_ = list(entries(d))
    ids = [e[0] for e in all_]
    if a.cmd == "init":
        for _, _, c, k, _, _ in all_:
            if not get(c, k):
                put(c, k, {"checked": None, "next": TODAY.isoformat(), "how": None})
        save(d)
    elif a.cmd == "due":
        due = [e for e in all_ if (get(e[2], e[3]) or {}).get("next", "") <= TODAY.isoformat()]
        # open or unconfirmed first, then warnings and this week, then newest incidents
        def rank(e):
            _, kind, c, k, _, _ = e
            m = get(c, k) or {}
            urgent = m.get("open") or (kind == "incidents" and (c[6] == "u" or c[7] in "tx"))
            order = 0 if urgent else {"warnings": 1, "week": 1, "incidents": 2}.get(kind, 3)
            age = -dt.date.fromisoformat(c[0]).toordinal() if kind == "incidents" else 0
            return (order, m.get("next", ""), age)
        due.sort(key=rank)
        print(f"{len(due)} due of {len(all_)}; showing {min(len(due), a.limit)}")
        for i, kind, c, k, label, url in due[: a.limit]:
            print(f"{i}\n    {kind} | {label}\n    {url}")
    elif a.cmd == "mark":
        hits = [e for e in all_ if e[0] == a.id]
        if not hits:
            sys.exit(f"no entry with id: {a.id}")
        for _, kind, c, k, _, _ in hits:
            old = get(c, k) or {}
            m = {"checked": TODAY.isoformat(), "how": a.how, "open": a.open, "passes": old.get("passes", 0) + 1}
            days = a.every or interval(kind, c, m)
            if a.how == "excerpt":
                days = min(days, 7)
            m["next"] = (TODAY + dt.timedelta(days=days)).isoformat()
            put(c, k, m)
        save(d)
        print(f"next check {m['next']}")
    else:
        errs = []
        data = d["data.json"]
        for name, n in (("incidents", 11), ("government", 7), ("companies", 6)):
            for r in data[name]:
                if len(r) not in (n, n + 1) or not str(r[9 if name == "incidents" else n - 1]).startswith("http"):
                    errs.append(f"bad {name} row: {r[:2]}")
        for r in data["incidents"]:
            try:
                dt.date.fromisoformat(r[0])
            except ValueError:
                errs.append(f"bad date: {r[:2]}")
            if r[6] not in "aou" or r[7] not in "cptx" or r[10] not in ("money", "public", "data", "travel", "shop", "work"):
                errs.append(f"bad code: {r[4]}")
        errs += [f"duplicate id: {i}" for i in set(ids) if ids.count(i) > 1 and not i.startswith("w|")]
        errs += [f"no marker: {e[0]}" for e in all_ if not get(e[2], e[3])]
        print("\n".join(errs) or f"ok: {len(all_)} entries")
        sys.exit(1 if errs else 0)

if __name__ == "__main__":
    main()
