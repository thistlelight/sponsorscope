#!/usr/bin/env python3
"""SponsorScope UK - daily sponsor list update.

Finds the newest "Register of Worker and Temporary Worker licensed sponsors"
CSV on gov.uk, downloads it, keeps only what the app needs, compares it with
the previous list and writes three files into the data folder:
  data/sponsors.json  the tidied list the app searches
  data/meta.json      the list date and number of companies
  data/changes.json   companies added, removed and changed since last time

Usage:  python3 scripts/update_list.py [data-folder] [--csv local-file.csv]
If the list on gov.uk is the same date as the one already saved, nothing changes.
"""
import csv, io, json, os, re, sys, datetime, urllib.request

PAGE = "https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers"
UA = {"User-Agent": "SponsorScopeUK/1.0 (daily sponsor list update)"}


def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read()


def key_of(name, town):
    return name.strip().lower() + "|" + town.strip().lower()


def split_type_rating(s):
    s = (s or "").strip()
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", s)
    if not m:
        return s, ""
    inner = re.sub(r"\s*rating$", "", m.group(2).strip(), flags=re.I).strip()
    return m.group(1).strip(), inner


def build(text, date):
    rows = list(csv.reader(io.StringIO(text)))
    h = next((i for i, r in enumerate(rows[:8]) if any(re.search(r"organi[sz]ation", c, re.I) for c in r)), -1)
    if h < 0:
        raise SystemExit("The downloaded file does not look like the sponsor register.")
    head = [c.strip().lower() for c in rows[h]]

    def col(p):
        return next((i for i, c in enumerate(head) if re.search(p, c)), -1)

    ci = dict(n=col(r"organi[sz]ation"), t=col(r"town|city"), c=col(r"county"), y=col(r"type|rating"), r=col(r"route"))
    if ci["r"] < 0 or ci["y"] < 0:
        raise SystemExit("The file is missing the route or rating columns.")
    routes, types, r_i, t_i, recs, order = [], [], {}, {}, {}, []

    def idx(arr, m, v):
        if v not in m:
            m[v] = len(arr)
            arr.append(v)
        return m[v]

    get = lambda r, k: (r[ci[k]].strip() if ci[k] >= 0 and ci[k] < len(r) else "")
    for r in rows[h + 1:]:
        name = get(r, "n")
        if not name:
            continue
        town, county = get(r, "t"), get(r, "c")
        ty, ra = split_type_rating(get(r, "y"))
        route = get(r, "r")
        k = key_of(name, town)
        rec = recs.get(k)
        if rec is None:
            rec = [name, town, county, []]
            recs[k] = rec
            order.append(rec)
        e = [idx(routes, r_i, route), idx(types, t_i, ty), ra]
        if e not in rec[3]:
            rec[3].append(e)
    if not order:
        raise SystemExit("No companies were found in the file.")
    return {"v": 1, "date": date, "source": "daily", "count": len(order), "routes": routes, "types": types, "rows": order}


def sig(L, r):
    return ";".join(sorted(f"{L['routes'][e[0]]}:{e[2]}" for e in r[3]))


def changes(A, B):
    a = {key_of(r[0], r[1]): r for r in A["rows"]}
    added, removed, changed, seen = [], [], [], set()
    for r in B["rows"]:
        k = key_of(r[0], r[1])
        seen.add(k)
        o = a.get(k)
        if o is None:
            added.append([r[0], r[1]])
        else:
            s1, s2 = sig(A, o), sig(B, r)
            if s1 != s2:
                changed.append([r[0], r[1], s1.replace(";", ", ").replace(":", " "), s2.replace(";", ", ").replace(":", " ")])
    for k, r in a.items():
        if k not in seen:
            removed.append([r[0], r[1]])
    return {"from": A["date"], "to": B["date"], "added": len(added), "removed": len(removed), "changed": len(changed),
            "addedList": added[:300], "removedList": removed[:300], "changedList": changed[:300]}


def main():
    args = [a for a in sys.argv[1:]]
    local_csv = None
    if "--csv" in args:
        i = args.index("--csv")
        local_csv = args[i + 1]
        del args[i:i + 2]
    out = args[0] if args else "data"
    os.makedirs(out, exist_ok=True)
    meta_p, list_p, ch_p = (os.path.join(out, f) for f in ("meta.json", "sponsors.json", "changes.json"))
    old_meta = json.load(open(meta_p)) if os.path.exists(meta_p) else {}

    if local_csv:
        m = re.search(r"(\d{4}-\d{2}-\d{2})", os.path.basename(local_csv))
        date, url = (m.group(1) if m else datetime.date.today().isoformat()), "local file"
        text = open(local_csv, encoding="utf-8-sig", errors="replace").read()
    else:
        html = fetch(PAGE).decode("utf-8", "replace")
        links = re.findall(r"https://assets\.publishing\.service\.gov\.uk/[^\"'\s<>]+?\.csv", html)
        if not links:
            raise SystemExit("Could not find the CSV link on the gov.uk page. The page may have changed.")
        url = links[0]
        m = re.search(r"(\d{4}-\d{2}-\d{2})", url)
        date = m.group(1) if m else datetime.date.today().isoformat()
        if old_meta.get("date") == date:
            print(f"Already up to date ({date}). Nothing to do.")
            return
        text = fetch(url).decode("utf-8-sig", "replace")

    new = build(text, date)
    if new["count"] < 1000 and not local_csv:
        raise SystemExit(f"Only {new['count']} companies found, which looks wrong. Keeping yesterday's list.")
    ch = None
    if os.path.exists(list_p):
        try:
            ch = changes(json.load(open(list_p)), new)
        except Exception as e:  # an unreadable old list just means no change report
            print("Could not compare with the old list:", e)
    with open(list_p, "w") as f:
        json.dump(new, f, ensure_ascii=False, separators=(",", ":"))
    if ch:
        with open(ch_p, "w") as f:
            json.dump(ch, f, ensure_ascii=False, separators=(",", ":"))
    with open(meta_p, "w") as f:
        json.dump({"date": date, "count": new["count"], "source": url,
                   "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, f)
    print(f"Saved {new['count']} companies dated {date}." + (f" Added {ch['added']}, removed {ch['removed']}, changed {ch['changed']}." if ch else ""))


if __name__ == "__main__":
    main()
