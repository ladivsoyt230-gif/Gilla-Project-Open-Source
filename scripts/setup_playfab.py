#!/usr/bin/env python3
"""
Deploy the Gilla server side to YOUR PlayFab title, without Unity.

It does the same thing as the project's editor menus:
  * Gilla > PlayFab > Upload Economy v2 Catalog   (Assets/Editor/GillaPlayFabEconomyV2.cs)
  * Admin > CloudScript (Legacy) > Upload + deploy (PlayFab/CloudScript/gilla_cloudscript.js)
  * optionally puts your PlayFab ID into the CloudScript STAFF block as owner
    (Title Internal Data "GillaStaff", the same data the owner menu edits)

Usage:
  python3 scripts/setup_playfab.py --title-id <TITLE_ID> --secret-key <SECRET_KEY> \
      --cloudscript PlayFab/CloudScript/gilla_cloudscript.js \
      --catalog PlayFab/GillaCatalog_Cosmetics.json \
      --owner-playfab-id <YOUR_PLAYFAB_ID>

Or via env: PLAYFAB_TITLE_ID, PLAYFAB_SECRET_KEY, GILLA_OWNER_PLAYFAB_ID.

The secret key is sent only to https://<title>.playfabapi.com (PlayFab's own API).
It is never written to disk and never printed.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

CONTENT_TYPE = "gameitem"
START_DATE = "2020-01-01T00:00:00Z"
MARK_SUFFIX = "Bundle"


class PlayFabError(Exception):
    pass


class PlayFab:
    def __init__(self, title_id, secret_key):
        self.title = title_id
        self.base = f"https://{title_id}.playfabapi.com"
        self.secret = secret_key
        self.token = None
        self.creator = {"Id": title_id, "Type": "title"}

    def raw_post(self, path, body, headers):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, method="POST")
        req.add_header("Content-Type", "application/json; charset=utf-8")
        for k, v in headers.items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                parsed = {"errorMessage": raw}
            return e.code, parsed
        except urllib.error.URLError as e:
            raise PlayFabError(f"{path}: network error: {e.reason}")

    def post(self, path, body, header=None, value=None, quiet=False):
        """POST and return the response's "data". Retries throttling like the game's editor uploader."""
        if header is not None:
            headers = {header: value}
        else:
            headers = {"X-EntityToken": self.token}
        for attempt in range(12):
            status, ans = self.raw_post(path, body, headers)
            if status == 200 and isinstance(ans, dict):
                data = ans.get("data")
                return data if isinstance(data, dict) else {}

            err = ans.get("error")
            msg = ans.get("errorMessage") or err or f"HTTP {status}"
            retry_after = ans.get("retryAfterSeconds") or 0
            try:
                retry_after = float(retry_after)
            except (TypeError, ValueError):
                retry_after = 0.0
            slow = status == 429 or any(
                s in str(err or "").lower() + " " + str(ans.get("errorCode") or "").lower()
                for s in ("ratelimit", "throttl", "concurrent")
            ) or status >= 500
            if slow and attempt < 11:
                wait = max(retry_after, 2 + attempt * 2)
                if not quiet:
                    print(f"    (PlayFab asks to slow down, waiting {wait:.0f}s...)")
                time.sleep(wait)
                continue

            details = ans.get("errorDetails")
            suffix = (" " + json.dumps(details, ensure_ascii=False)) if details else ""
            raise PlayFabError(f"{path}: HTTP {status} {msg}{suffix}")
        raise PlayFabError(f"{path}: too many retries")

    def sign_in(self):
        data = self.post("/Authentication/GetEntityToken", {}, header="X-SecretKey", value=self.secret)
        token = data.get("EntityToken")
        if not token:
            raise PlayFabError("PlayFab gave no EntityToken — check Title ID and Secret Key")
        who = data.get("Entity") or {}
        self.token = token
        self.creator = {"Id": who.get("Id") or self.title, "Type": who.get("Type") or "title"}
        return self.creator

    def admin(self, path, body):
        return self.post(path, body, header="X-SecretKey", value=self.secret)


# --------------------------------------------------------------------------- CloudScript

def deploy_cloudscript(pf, path, owner_id=None):
    with open(path, "r", encoding="utf-8") as f:
        code = f.read()
    if len(code) < 100:
        raise PlayFabError(f"CloudScript file looks empty: {path}")

    print(f"[*] Uploading CloudScript {os.path.basename(path)} ({len(code)} bytes) and publishing...")
    data = pf.admin("/Admin/UpdateCloudScript", {
        "Files": [{"Filename": "gilla_cloudscript.js", "FileContents": code}],
        "Publish": True,
    })
    print(f"[+] CloudScript deployed: Version={data.get('Version')} Revision={data.get('Revision')}")

    if owner_id:
        value = json.dumps({"owner": [owner_id]})
        pf.admin("/Admin/SetTitleInternalData", {"Key": "GillaStaff", "Value": value})
        print(f"[+] GillaStaff owner = {owner_id} (Title Internal Data)")
    return data


# --------------------------------------------------------------------------- catalog parsing

def load_legacy_catalog(path, coin, bolt):
    """Mirror of GillaPlayFabCatalogExport.Collect(): returns (coin, bolt, items)."""
    with open(path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    entries = doc.get("Catalog") if isinstance(doc, dict) else doc
    if not isinstance(entries, list) or not entries:
        raise PlayFabError(f"catalog JSON has no Catalog items: {path}")

    items = []
    seen = set()
    for e in entries:
        item_id = e.get("ItemId")
        if not item_id or item_id in seen:
            continue
        seen.add(item_id)

        cls = e.get("ItemClass") or "Cosmetic"
        name = e.get("DisplayName") or item_id
        prices = e.get("VirtualCurrencyPrices") or {}
        price = prices.get(coin)
        try:
            price = int(price) if price is not None and int(price) > 0 else None
        except (TypeError, ValueError):
            price = None

        monster = rarity = table = None
        custom = e.get("CustomData")
        if custom and cls in ("MonsterSkin", "SkinCrate"):
            try:
                cd = json.loads(custom)
            except (TypeError, json.JSONDecodeError):
                cd = {}
            monster = cd.get("monster")
            rarity = cd.get("rarity")

        container = e.get("Container") or {}
        if cls == "SkinCrate" and container.get("ResultTableContents"):
            table = container["ResultTableContents"][0]

        bundle = e.get("Bundle") or {}
        bundled = bundle.get("BundledItems") if cls == "Bundle" else None
        bundle_coins = 0
        if cls == "Bundle":
            bvc = bundle.get("BundledVirtualCurrencies") or {}
            try:
                bundle_coins = max(0, int(bvc.get(coin) or 0))
            except (TypeError, ValueError):
                bundle_coins = 0

        items.append({
            "id": item_id, "cls": cls, "name": name, "monster": monster, "rarity": rarity,
            "price": price, "bundled": bundled, "bundleCoins": bundle_coins, "table": table,
        })

    if not items:
        raise PlayFabError("legacy catalog parsed to 0 items")
    return coin, bolt, items


# --------------------------------------------------------------------------- Economy v2

def item_body(type_, friendly, name, props=None):
    body = {
        "Type": type_,
        "AlternateIds": [{"Type": "FriendlyId", "Value": friendly}],
        "Title": {"NEUTRAL": name or friendly},
        "ContentType": CONTENT_TYPE,
        "StartDate": START_DATE,
    }
    if props is not None:
        body["DisplayProperties"] = props
    return body


def price_body(currency_id, amount):
    return {"Prices": [{"Amounts": [{"ItemId": currency_id, "Amount": int(amount)}]}]}


def friendly_of(item):
    if not isinstance(item, dict):
        return None
    for alt in item.get("AlternateIds") or []:
        if isinstance(alt, dict) and alt.get("Type") == "FriendlyId":
            return alt.get("Value")
    return None


def published_map(pf):
    ids = {}
    token = None
    for _ in range(120):
        req = {"Count": 50}
        if token:
            req["ContinuationToken"] = token
        ans = pf.post("/Catalog/SearchItems", req)
        for item in ans.get("Items") or []:
            fr = friendly_of(item)
            if fr and item.get("Id"):
                ids[fr] = item["Id"]
        token = ans.get("ContinuationToken") or None
        if not token:
            break
    return ids


def wait_for(pf, ids, wanted, timeout_s=240):
    deadline = time.time() + timeout_s
    last = None
    while True:
        now = published_map(pf)
        last = now
        missing = [w for w in wanted if w not in now]
        if not missing:
            ids.update(now)
            return
        if time.time() > deadline:
            why = []
            for m in missing[:10]:
                line = f"  {m}"
                if ids.get(m):
                    try:
                        st = pf.post("/Catalog/GetItemPublishStatus", {"Id": ids[m]})
                        line += f": {st.get('Result')} {st.get('StatusMessage') or ''}"
                    except PlayFabError as e:
                        line += f": {e}"
                why.append(line)
            raise PlayFabError(
                f"{len(missing)} item(s) did not publish within {timeout_s}s "
                f"(check Game Manager > Economy > Catalog (V2) for drafts/errors):\n" + "\n".join(why)
            )
        time.sleep(4)


def turn_on_economy_v2(pf):
    ans = pf.post("/Catalog/GetCatalogConfig", {})
    config = ans.get("Config") if isinstance(ans.get("Config"), dict) else {}
    changed = False
    if config.get("IsCatalogEnabled") is not True:
        config["IsCatalogEnabled"] = True
        changed = True
    catalog = config.get("Catalog") if isinstance(config.get("Catalog"), dict) else {}
    config["Catalog"] = catalog
    types = catalog.get("ContentTypes") if isinstance(catalog.get("ContentTypes"), list) else []
    catalog["ContentTypes"] = types
    if CONTENT_TYPE not in types:
        types.append(CONTENT_TYPE)
        changed = True
    if changed:
        pf.post("/Catalog/UpdateCatalogConfig", {"Config": config})
        print(f"[+] Economy v2 turned on (content type '{CONTENT_TYPE}')")
    else:
        print("[=] Economy v2 already on")


def put_item(pf, ids, friendly, body, quiet=True):
    body["CreatorEntity"] = pf.creator
    if ids.get(friendly):
        body["Id"] = ids[friendly]
        pf.post("/Catalog/UpdateDraftItem", {"Item": body, "Publish": True})
        if not quiet:
            print(f"    updated {friendly}")
        return

    try:
        made = pf.post("/Catalog/CreateDraftItem", {"Item": body, "Publish": True})
        new_id = (made.get("Item") or {}).get("Id")
        if not new_id:
            raise PlayFabError(f"{friendly}: PlayFab returned no catalog id")
        ids[friendly] = new_id
        if not quiet:
            print(f"    added {friendly}")
        return
    except PlayFabError as first:
        # A draft with this Friendly ID may be left over from an earlier upload that did not publish.
        try:
            alt = {"AlternateId": {"Type": "FriendlyId", "Value": friendly}}
            draft = pf.post("/Catalog/GetDraftItem", alt)
            draft_id = (draft.get("Item") or {}).get("Id")
        except PlayFabError:
            raise first
        if not draft_id:
            raise first
        body["Id"] = draft_id
        pf.post("/Catalog/UpdateDraftItem", {"Item": body, "Publish": True})
        ids[friendly] = draft_id
        if not quiet:
            print(f"    updated draft {friendly}")


def upload_economy_v2(pf, coin, bolt, items, quiet=False):
    print("[*] Signing in to PlayFab title", pf.title)
    who = pf.sign_in()
    print(f"[+] Entity: {who}")

    turn_on_economy_v2(pf)

    ids = published_map(pf)
    print(f"[=] Catalog already has {len(ids)} published item(s)")

    # 1. currencies
    currencies = [coin, bolt]
    put_item(pf, ids, coin, item_body("currency", coin, "Coins"))
    put_item(pf, ids, bolt, item_body("currency", bolt, "Bolts"))
    wait_for(pf, ids, currencies)
    coin_id = ids.get(coin)
    if not coin_id:
        raise PlayFabError(f"currency {coin} has no catalog id after publish")
    print(f"[+] Currencies ready: {coin}={coin_id} {bolt}={ids.get(bolt)}")

    # 2. items & bundle markers
    crate_price = {}
    for it in items:
        if it.get("table") and it.get("monster") and it.get("price"):
            crate_price[it["monster"]] = it["price"]

    plain = []
    bundles = [it for it in items if it.get("bundled") is not None]
    for it in items:
        if it.get("bundled") is not None or it.get("table"):
            continue  # bundles below; crates are not items in Economy v2
        price = it.get("price")
        if it["cls"] == "MonsterSkin" and it.get("monster") in crate_price:
            price = crate_price[it["monster"]]
        props = {"class": it["cls"]}
        if it.get("monster"):
            props["monster"] = it["monster"]
        if it.get("rarity"):
            props["rarity"] = it["rarity"]
        body = item_body("catalogItem", it["id"], it["name"], props)
        if price and price > 0:
            body["PriceOptions"] = price_body(coin_id, price)
        put_item(pf, ids, it["id"], body, quiet)
        plain.append(it["id"])

    for b in bundles:
        mark = b["id"] + MARK_SUFFIX
        props = {"class": "BundleMark", "bundleOf": b["id"]}
        put_item(pf, ids, mark, item_body("catalogItem", mark, b["name"] + " (OWNED)", props), quiet)
        plain.append(mark)

    print(f"[*] Uploaded {len(plain)} items/markers; waiting for PlayFab to publish...")
    wait_for(pf, ids, plain)

    # 3. bundles
    done = []
    for b in bundles:
        refs = []
        missing = []
        for n in b["bundled"]:
            if ids.get(n):
                refs.append({"Id": ids[n], "Amount": 1})
            else:
                missing.append(n)
        if b["bundleCoins"] > 0:
            refs.append({"Id": coin_id, "Amount": b["bundleCoins"]})
        mark_id = ids.get(b["id"] + MARK_SUFFIX)
        if not mark_id:
            raise PlayFabError(f"bundle marker {b['id']}{MARK_SUFFIX} is missing")
        refs.append({"Id": mark_id, "Amount": 1})
        if missing:
            print(f"    {b['id']}: not in catalog, left out of bundle: {', '.join(missing)}")
        body = item_body("bundle", b["id"], b["name"], {"class": "Bundle"})
        body["ItemReferences"] = refs
        if b.get("price") and b["price"] > 0:
            body["PriceOptions"] = price_body(coin_id, b["price"])
        put_item(pf, ids, b["id"], body, quiet)
        done.append(b["id"])

    wait_for(pf, ids, done)
    total = len(currencies) + len(plain) + len(done)
    print(f"[+] DONE: {total} Economy v2 items in the catalog of title {pf.title}")
    return total


# --------------------------------------------------------------------------- main

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    default_root = os.path.dirname(here)
    default_cs = os.path.join(default_root, "PlayFab", "CloudScript", "gilla_cloudscript.js")
    default_cat = os.path.join(default_root, "PlayFab", "GillaCatalog_Cosmetics.json")

    ap = argparse.ArgumentParser(description="Deploy Gilla's PlayFab backend to your own title.")
    ap.add_argument("--title-id", default=os.environ.get("PLAYFAB_TITLE_ID", ""))
    ap.add_argument("--secret-key", default=os.environ.get("PLAYFAB_SECRET_KEY", ""))
    ap.add_argument("--cloudscript", default=default_cs, help="path to gilla_cloudscript.js")
    ap.add_argument("--catalog", default=default_cat, help="path to GillaCatalog_Cosmetics.json")
    ap.add_argument("--owner-playfab-id", default=os.environ.get("GILLA_OWNER_PLAYFAB_ID", ""),
                    help="your PlayFab ID; makes you owner in GillaStaff")
    ap.add_argument("--coin", default="CO")
    ap.add_argument("--bolt", default="BO")
    ap.add_argument("--skip-cloudscript", action="store_true")
    ap.add_argument("--skip-catalog", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    title = a.title_id.strip().upper()
    secret = a.secret_key.strip()
    if not title or not secret:
        ap.error("--title-id and --secret-key are required (or set PLAYFAB_TITLE_ID / PLAYFAB_SECRET_KEY)")
    if not re.match(r"^[A-Z0-9]{1,16}$", title):
        ap.error(f"invalid Title ID: {title!r}")

    pf = PlayFab(title, secret)

    owner_id = a.owner_playfab_id.strip()
    if owner_id and not re.match(r"^[0-9A-Fa-f]{16}$", owner_id):
        print(f"WARNING: PlayFab ID is usually 16 hex chars; {owner_id!r} may be ignored by the CloudScript (isId check).",
              file=sys.stderr)

    if not a.skip_cloudscript:
        if not os.path.exists(a.cloudscript):
            ap.error(f"CloudScript not found: {a.cloudscript}")
        deploy_cloudscript(pf, a.cloudscript, a.owner_playfab_id.strip() or None)
    elif a.owner_playfab_id.strip():
        pf.sign_in()
        pf.admin("/Admin/SetTitleInternalData", {
            "Key": "GillaStaff", "Value": json.dumps({"owner": [a.owner_playfab_id.strip()]})})
        print(f"[+] GillaStaff owner = {a.owner_playfab_id.strip()}")

    if not a.skip_catalog:
        if not os.path.exists(a.catalog):
            ap.error(f"catalog not found: {a.catalog}")
        coin, bolt, items = load_legacy_catalog(a.catalog, a.coin, a.bolt)
        upload_economy_v2(pf, coin, bolt, items, quiet=a.quiet)

    print("\nPlayFab backend is ready.")
    print(f"  Title ID: {title}")
    print("  Next: put this Title ID into Assets/PlayFabSDK/Shared/Public/Resources/PlayFabSharedSettings.asset (TitleId)")
    print("        and check Game Manager > Title settings > API Features:")
    print("        untick 'Disable player creation using Client/LoginWithCustomId'.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except PlayFabError as e:
        print("ERROR:", e, file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nInterrupted", file=sys.stderr)
        sys.exit(130)
