#!/usr/bin/env python3
"""
PlayFab player admin tool for Gilla (no Unity needed).

Runs in GitHub Actions with the repo secrets PLAYFAB_TITLE_ID / PLAYFAB_SECRET_KEY.

Commands:
  probe                      what this title allows: catalog, inventory, segments, players
  segments                   list PlayStream segments (ids)
  list [--segment ID]        list players of the title (default: All Players segment)
  info --player-id ID        account info of one player
  prepare --player-id ID     make the account "everything": display name Ladivso,
                             charging owner/dev/admin/moderator roles (GillaStaff) and
                             (with --items all) every item of the catalog + coins/bolts

Environment: PLAYFAB_TITLE_ID, PLAYFAB_SECRET_KEY (or --title-id / --secret-key).

The secret key is sent only to https://<title>.playfabapi.com. It is never printed.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

CATALOG_FILE = os.path.join(os.path.dirname(HERE), "PlayFab", "GillaCatalog_Cosmetics.json")


def _req(base, path, body, headers, timeout=60):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            parsed = {"errorMessage": raw[:500]}
        return e.code, parsed


def _err(ans):
    if not isinstance(ans, dict):
        return str(ans)[:300]
    return "%s %s" % (ans.get("errorCode") or ans.get("error") or "", ans.get("errorMessage") or "")


class Title:
    def __init__(self, title_id, secret):
        self.title = title_id
        self.secret = secret
        self.base = "https://%s.playfabapi.com" % title_id
        self.entity_token = None
        self.title_entity = {"Id": title_id, "Type": "title"}

    def admin(self, path, body):
        return _req(self.base, path, body, {"X-SecretKey": self.secret})

    def entity(self, path, body):
        if not self.entity_token:
            st, ans = self.admin("/Authentication/GetEntityToken", {})
            if st != 200:
                raise RuntimeError("GetEntityToken: HTTP %s %s" % (st, _err(ans)))
            self.entity_token = ans["data"]["EntityToken"]
            ent = ans["data"].get("Entity") or {}
            if ent.get("Id"):
                self.title_entity = {"Id": ent["Id"], "Type": ent.get("Type") or "title"}
        return _req(self.base, path, body, {"X-EntityToken": self.entity_token})

    @staticmethod
    def data(ans):
        return ans.get("data") if isinstance(ans, dict) else None


def show(tag, st, ans):
    d = Title.data(ans)
    if st == 200 and d is not None:
        s = json.dumps(d, ensure_ascii=False)
        print("[ok] %s: %s" % (tag, s[:600]))
    else:
        print("[%s] %s: HTTP %s %s" % ("no" if st != 200 else "ok", tag, st, _err(ans) if isinstance(ans, dict) else str(ans)[:300]))
    return st == 200, d


# --------------------------------------------------------------------------- commands

def cmd_probe(t):
    print("== PlayFab probe for title", t.title)
    st, ans = t.admin("/Authentication/GetEntityToken", {})
    show("GetEntityToken", st, ans)
    st, ans = t.entity("/Catalog/GetCatalogConfig", {})
    show("Catalog/GetCatalogConfig", st, ans)
    st, ans = t.entity("/Catalog/SearchItems", {"Count": 2})
    show("Catalog/SearchItems", st, ans)
    for seg in ("AllPlayers",):
        st, ans = t.admin("/Server/GetPlayersInSegment", {"SegmentId": seg, "MaxBatchSize": 10, "SecondsToLive": 20})
        ok, d = show("Server/GetPlayersInSegment %s" % seg, st, ans)
        if ok and d:
            profs = d.get("PlayerProfiles") or []
            print("   players:", [(p.get("PlayFabId"), p.get("DisplayName")) for p in profs][:10])
    st, ans = t.admin("/Admin/GetSegments", {})
    show("Admin/GetSegments", st, ans)


def cmd_segments(t):
    st, ans = t.admin("/Admin/GetSegments", {})
    ok, d = show("Admin/GetSegments", st, ans)
    if not ok and isinstance(ans, dict):
        st2, ans2 = t.admin("/Admin/GetAllSegments", {})
        ok, d = show("Admin/GetAllSegments", st2, ans2)
    return 0 if ok else 1


def _all_players(t, segment="AllPlayers", limit=500):
    out = []
    token = None
    while len(out) < limit:
        body = {"SegmentId": segment, "MaxBatchSize": 100, "SecondsToLive": 20}
        if token:
            body["ContinuationToken"] = token
        st, ans = t.admin("/Server/GetPlayersInSegment", body)
        if st != 200:
            print("GetPlayersInSegment failed: HTTP %s %s" % (st, _err(ans)))
            break
        d = Title.data(ans) or {}
        profs = d.get("PlayerProfiles") or []
        out.extend(profs)
        token = d.get("ContinuationToken") or None
        if not token or len(profs) == 0:
            break
    return out


def cmd_list(t, segment, limit):
    profs = _all_players(t, segment, limit)
    print("players (%d):" % len(profs))
    for p in profs:
        print(" ", p.get("PlayFabId"), "|", p.get("DisplayName"), "|", p.get("Created"), "|", p.get("LastLogin"))
    return 0


def cmd_info(t, player_id):
    st, ans = t.admin("/Admin/GetUserAccountInfo", {"PlayFabId": player_id})
    ok, d = show("Admin/GetUserAccountInfo", st, ans)
    st, ans = t.admin("/Admin/GetTitleInternalData", {})
    show("Admin/GetTitleInternalData", st, ans)
    return 0 if ok else 1


def _merge_roles(t, player_id, roles):
    st, ans = t.admin("/Admin/GetTitleInternalData", {})
    data = (Title.data(ans) or {}).get("Data") or {}
    try:
        staff = json.loads(data.get("GillaStaff") or "{}")
        if not isinstance(staff, dict):
            staff = {}
    except Exception:
        staff = {}
    for role in roles:
        cur = staff.get(role) or []
        if not isinstance(cur, list):
            cur = []
        ids = [str(x).upper() for x in cur]
        if player_id.upper() not in ids:
            cur.append(player_id)
        staff[role] = cur
    value = json.dumps(staff)
    st, ans = t.admin("/Admin/SetTitleInternalData", {"Key": "GillaStaff", "Value": value})
    ok, _ = show("Admin/SetTitleInternalData GillaStaff", st, ans)
    if ok:
        print("   GillaStaff =", value)
    return ok


def _catalog_items():
    with open(CATALOG_FILE, "r", encoding="utf-8") as f:
        doc = json.load(f)
    entries = doc.get("Catalog") if isinstance(doc, dict) else doc
    items = []
    seen = set()
    for e in entries or []:
        iid = e.get("ItemId")
        if not iid or iid in seen:
            continue
        seen.add(iid)
        items.append(iid)
    return items


def _add_inventory(t, tp_entity, friendly_id, amount, tries=3):
    body = {
        "Entity": tp_entity,
        "Item": {"AlternateId": {"Type": "FriendlyId", "Value": friendly_id}},
        "Amount": int(amount),
    }
    last = None
    for attempt in range(tries):
        st, ans = t.entity("/Inventory/AddInventoryItems", body)
        if st == 200:
            return True, ""
        last = (st, _err(ans))
        if st == 429:
            time.sleep(2 + attempt * 2)
            continue
        break
    return False, "HTTP %s %s" % last


def cmd_prepare(t, player_id, name, roles, grant, coins, bolts):
    print("== prepare", player_id, "name:", name, "roles:", roles, "grant:", grant)
    st, ans = t.admin("/Admin/GetUserAccountInfo", {"PlayFabId": player_id})
    ok, info = show("GetUserAccountInfo", st, ans)
    if not ok:
        return 1
    user = (info or {}).get("UserInfo") or {}
    ti = user.get("TitleInfo") or {}
    tp = ti.get("TitlePlayerAccount") or {}
    print("   current display name:", ti.get("DisplayName"), "| title player entity:", tp.get("Id"), tp.get("Type"))

    rc = 0
    if name:
        st, ans = t.admin("/Admin/UpdateUserTitleDisplayName", {"PlayFabId": player_id, "DisplayName": name})
        ok, _ = show("UpdateUserTitleDisplayName -> %s" % name, st, ans)
        if not ok:
            rc = 1

    if roles:
        if not _merge_roles(t, player_id, roles):
            rc = 1

    if grant == "all":
        if not tp.get("Id"):
            print("!! no title player account for", player_id)
            return 1
        ent = {"Id": tp["Id"], "Type": tp.get("Type") or "title_player_account"}
        items = _catalog_items()
        print("   granting %d catalog items..." % len(items))
        okc = 0
        fails = {}
        blocked = None
        for iid in items:
            ok, why = _add_inventory(t, ent, iid, 1)
            if ok:
                okc += 1
            else:
                fails.setdefault(why, []).append(iid)
                low = why.lower()
                if any(k in low for k in ("not enabled", "catalog", "billing", "payment instrument", "api usage limits")):
                    blocked = why
                    break
        print("   items ok: %d / %d" % (okc, len(items)))
        if blocked:
            print("   STOPPED early: this title's economy can't take items: %s" % blocked)
        for why, ids in list(fails.items())[:6]:
            print("   fail:", why, "->", ", ".join(ids[:8]), ("(+%d)" % (len(ids) - 8)) if len(ids) > 8 else "")
        if okc < len(items):
            rc = 1
        for code, amount in (("CO", coins), ("BO", bolts)):
            if amount:
                ok, why = _add_inventory(t, ent, code, amount)
                print("   currency %s +%d: %s" % (code, amount, "ok" if ok else "FAIL " + why))
                if not ok:
                    rc = 1
    return rc


def cmd_cloudscript(t):
    """Shows the published CloudScript (Legacy) version/revision and key facts about its code."""
    st, ans = t.admin("/Admin/GetCloudScriptVersions", {})
    ok, d = show("Admin/GetCloudScriptVersions", st, ans)
    if not ok:
        return 1
    versions = (d or {}).get("Versions") or []
    print("   versions (Version, PublishedRevision, LatestRevision):",
          [(v.get("Version"), v.get("PublishedRevision"), v.get("LatestRevision")) for v in versions])
    pick = None
    for v in versions:
        if v.get("PublishedRevision"):
            pick = v
    if pick is None and versions:
        pick = versions[-1]
    if pick is None:
        print("   no CloudScript versions at all")
        return 0
    ver = pick.get("Version")
    rev = pick.get("PublishedRevision") or pick.get("LatestRevision")
    st, ans = t.admin("/Admin/GetCloudScriptRevision", {"Version": ver, "Revision": rev})
    ok, d = show("Admin/GetCloudScriptRevision v%s r%s" % (ver, rev), st, ans)
    if not ok:
        return 1
    print("   Version=%s Revision=%s IsPublished=%s CreatedAt=%s" % (
        d.get("Version"), d.get("Revision"), d.get("IsPublished"), d.get("CreatedAt")))
    for f in d.get("Files") or []:
        name = f.get("Filename")
        body = f.get("FileContents") or ""
        print("   file: %s | bytes: %d | lines: %d" % (name, len(body), body.count("\n") + 1))
        for needle in ("GillaStaff", "Gilla.LastPlayers", "YOUR_PLAYFAB_ID", "handlers.Publish", "handlers.Economy", "upper(currentPlayerId)"):
            print("     has %-24s %s" % (needle, needle in body))
        m = re.search(r"var\s+STAFF\s*=\s*\{.*?\};", body, re.S)
        if m:
            print("   STAFF block:\n" + m.group(0)[:900])
        m = re.search(r"var\s+ROLE_NAMES\s*=.*", body)
        if m:
            print("   ROLE_NAMES:", m.group(0)[:200])
        for i, ln in enumerate(body.splitlines()):
            if "GillaStaff" in ln or "STAFF_KEY" in ln:
                print("     L%d: %s" % (i + 1, ln.strip()[:220]))
    return 0


def cmd_title_data(t):
    st, ans = t.admin("/Admin/GetTitleInternalData", {})
    ok, d = show("Admin/GetTitleInternalData", st, ans)
    return 0 if ok else 1


def cmd_diagnose(t, player_id):
    """One-shot check: CloudScript revision, GillaStaff roles, name, bans, Shown and economy state."""
    print("== diagnose", player_id)
    st, ans = t.admin("/Admin/GetCloudScriptVersions", {})
    ok, d = show("Admin/GetCloudScriptVersions", st, ans)
    if ok:
        for v in (d or {}).get("Versions") or []:
            print("   cloudscript Version=%s PublishedRevision=%s LatestRevision=%s" % (
                v.get("Version"), v.get("PublishedRevision"), v.get("LatestRevision")))

    st, ans = t.admin("/Admin/GetTitleInternalData", {})
    ok, d = show("Admin/GetTitleInternalData", st, ans)
    if ok:
        data = (d or {}).get("Data") or {}
        for k in sorted(data):
            if k == "GillaStaff" or k.startswith("Gilla."):
                print("   title data %s = %s" % (k, str(data[k])[:600]))
        try:
            staff = json.loads(data.get("GillaStaff") or "{}")
            if not isinstance(staff, dict):
                staff = {}
        except Exception:
            staff = {}
        roles = []
        for role in ("owner", "dev", "admin", "moderator"):
            ids = [str(x).upper() for x in (staff.get(role) or [])]
            if player_id.upper() in ids:
                roles.append(role)
        print("   roles for %s in GillaStaff: %s" % (player_id, ", ".join(roles) or "NONE"))
        print("   GillaStaff JSON: %s" % json.dumps(staff)[:700])

    st, ans = t.admin("/Admin/GetUserAccountInfo", {"PlayFabId": player_id})
    ok, info = show("Admin/GetUserAccountInfo", st, ans)
    tp = {}
    if ok:
        ti = ((info or {}).get("UserInfo") or {}).get("TitleInfo") or {}
        tp = ti.get("TitlePlayerAccount") or {}
        print("   displayName=%r created=%s firstLogin=%s lastLogin=%s bannedFlag=%s" % (
            ti.get("DisplayName"), ti.get("Created"), ti.get("FirstLogin"),
            ti.get("LastLogin"), ti.get("isBanned")))
        print("   title player entity: Id=%s Type=%s" % (tp.get("Id"), tp.get("Type")))

    st, ans = t.admin("/Admin/GetUserBans", {"PlayFabId": player_id})
    ok, d = show("Admin/GetUserBans", st, ans)
    if ok:
        bans = (d or {}).get("BanData") or []
        print("   bans: %d" % len(bans))
        for b in bans[:5]:
            print("    ", b.get("BanId"), "Active=%s" % b.get("Active"), "Created=%s" % b.get("Created"),
                  "Expires=%s" % b.get("Expires"), "Reason=%r" % b.get("Reason"))

    st, ans = t.admin("/Admin/GetUserReadOnlyData", {"PlayFabId": player_id, "Keys": ["Shown"]})
    ok, d = show("Admin/GetUserReadOnlyData Shown", st, ans)
    if ok:
        print("   Shown =", str(((d or {}).get("Data") or {}).get("Shown"))[:900])

    st, ans = t.admin("/Admin/GetUserInventory", {"PlayFabId": player_id})
    show("Economy legacy Admin/GetUserInventory", st, ans)
    st, ans = t.entity("/Catalog/GetCatalogConfig", {})
    show("Economy v2 Catalog/GetCatalogConfig", st, ans)
    if tp.get("Id"):
        ent = {"Id": tp["Id"], "Type": tp.get("Type") or "title_player_account"}
        st, ans = t.entity("/Inventory/GetInventoryItems", {"Entity": ent, "Count": 50})
        show("Economy v2 Inventory/GetInventoryItems", st, ans)
    return 0


def cmd_test_inventory(t):
    """Creates a throwaway test player and tries to add items to it (does the title allow Inventory v2?)."""
    st, ans = t.admin("/Server/LoginWithServerCustomId", {"ServerCustomId": "gilla-admin-test-player", "CreateAccount": True})
    ok, d = show("Server/LoginWithServerCustomId", st, ans)
    if not ok:
        return 1
    pid = d.get("PlayFabId")
    print("   test player:", pid)
    st, ans = t.admin("/Admin/GetUserAccountInfo", {"PlayFabId": pid})
    ok, info = show("Admin/GetUserAccountInfo", st, ans)
    if not ok:
        return 1
    ti = (info.get("UserInfo") or {}).get("TitleInfo") or {}
    tp = ti.get("TitlePlayerAccount") or {}
    print("   display name:", ti.get("DisplayName"), "| title player entity:", tp.get("Id"), tp.get("Type"))
    if not tp.get("Id"):
        return 1
    ent = {"Id": tp["Id"], "Type": tp.get("Type") or "title_player_account"}
    for desc, item in (
        ("FriendlyId VipTag", {"AlternateId": {"Type": "FriendlyId", "Value": "VipTag"}}),
        ("Id VipTag", {"Id": "VipTag"}),
    ):
        st, ans = t.entity("/Inventory/AddInventoryItems", {"Entity": ent, "Item": item, "Amount": 1})
        show("Inventory/AddInventoryItems [%s]" % desc, st, ans)
    st, ans = t.entity("/Inventory/GetInventoryItems", {"Entity": ent, "Count": 50})
    show("Inventory/GetInventoryItems", st, ans)
    st, ans = t.entity("/Inventory/GetInventoryCollectionIds", {"Entity": ent})
    show("Inventory/GetInventoryCollectionIds", st, ans)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--title-id", default=os.environ.get("PLAYFAB_TITLE_ID", ""))
    ap.add_argument("--secret-key", default=os.environ.get("PLAYFAB_SECRET_KEY", ""))
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("probe")
    sub.add_parser("segments")
    p = sub.add_parser("list")
    p.add_argument("--segment", default="AllPlayers")
    p.add_argument("--limit", type=int, default=200)
    p = sub.add_parser("info")
    p.add_argument("--player-id", required=True)
    p = sub.add_parser("diagnose")
    p.add_argument("--player-id", required=True)
    sub.add_parser("title-data")
    sub.add_parser("cloudscript")
    sub.add_parser("test-inventory")
    p = sub.add_parser("prepare")
    p.add_argument("--player-id", required=True)
    p.add_argument("--display-name", default="Ladivso")
    p.add_argument("--roles", default="owner,dev,admin,moderator")
    p.add_argument("--grant", default="all", choices=["all", "roles", "none"])
    p.add_argument("--coins", type=int, default=10000000)
    p.add_argument("--bolts", type=int, default=10000000)

    a = ap.parse_args()
    title = a.title_id.strip()
    secret = a.secret_key.strip()
    if not title or not secret:
        sys.exit("ERROR: PLAYFAB_TITLE_ID / PLAYFAB_SECRET_KEY are empty (set repo secrets)")

    t = Title(title, secret)
    if a.cmd == "probe":
        return cmd_probe(t) or 0
    if a.cmd == "segments":
        return cmd_segments(t)
    if a.cmd == "list":
        return cmd_list(t, a.segment, a.limit)
    if a.cmd == "info":
        return cmd_info(t, a.player_id.strip())
    if a.cmd == "diagnose":
        return cmd_diagnose(t, a.player_id.strip())
    if a.cmd == "title-data":
        return cmd_title_data(t)
    if a.cmd == "cloudscript":
        return cmd_cloudscript(t)
    if a.cmd == "test-inventory":
        return cmd_test_inventory(t)
    if a.cmd == "prepare":
        roles = [r.strip() for r in (a.roles or "").split(",") if r.strip()]
        return cmd_prepare(t, a.player_id.strip(), (a.display_name or "").strip(), roles, a.grant, a.coins, a.bolts)
    return 2


if __name__ == "__main__":
    sys.exit(main())
