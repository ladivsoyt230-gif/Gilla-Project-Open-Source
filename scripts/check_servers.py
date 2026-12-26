#!/usr/bin/env python3
"""
Health check for a configured Gilla project: verifies that
  * the Unity assets point at valid Photon / PlayFab settings,
  * the PlayFab title is reachable with the secret key and has:
      - a deployed CloudScript revision,
      - Economy v2 enabled with the 'gameitem' content type,
      - currencies CO and BO plus the expected number of catalog items.

Usage:
  python3 scripts/check_servers.py --project-dir /path/to/Gilla \
      --title-id <TITLE_ID> --secret-key <SECRET_KEY> [--expect-items 180]
Or env: PLAYFAB_TITLE_ID, PLAYFAB_SECRET_KEY.

Exit code 0 = all checks passed, 1 = something is wrong.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import setup_playfab as sp  # noqa: E402

GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def read_field(text, field):
    m = re.search(rf"^\s*{re.escape(field)}:\s*(.*?)\s*$", text, re.MULTILINE)
    return m.group(1) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project-dir", default=".")
    ap.add_argument("--title-id", default=os.environ.get("PLAYFAB_TITLE_ID", ""))
    ap.add_argument("--secret-key", default=os.environ.get("PLAYFAB_SECRET_KEY", ""))
    ap.add_argument("--expect-items", type=int, default=0)
    a = ap.parse_args()

    ok = True
    failures = []

    # --- local project files
    photon_file = os.path.join(a.project_dir, "Assets/Resources/PhotonAppSettings.asset")
    playfab_file = os.path.join(a.project_dir, "Assets/PlayFabSDK/Shared/Public/Resources/PlayFabSharedSettings.asset")
    for path in (photon_file, playfab_file):
        if not os.path.exists(path):
            failures.append(f"missing file {path}")
            ok = False

    fusion = voice = title_in_asset = None
    if os.path.exists(photon_file):
        with open(photon_file, encoding="utf-8") as f:
            txt = f.read()
        fusion = read_field(txt, "AppIdFusion")
        voice = read_field(txt, "AppIdVoice")
        for name, val in (("AppIdFusion", fusion), ("AppIdVoice", voice)):
            if not val or not GUID_RE.match(val):
                failures.append(f"PhotonAppSettings.asset: {name} is not a valid GUID ({val!r})")
                ok = False
    if os.path.exists(playfab_file):
        with open(playfab_file, encoding="utf-8") as f:
            title_in_asset = read_field(f.read(), "TitleId")
        if not title_in_asset:
            failures.append("PlayFabSharedSettings.asset: TitleId is empty")
            ok = False

    if title_in_asset:
        print(f"[i] Project PlayFab TitleId: {title_in_asset}")

    # --- PlayFab live checks (only if credentials provided)
    title = (a.title_id or title_in_asset or "").strip().upper()
    secret = a.secret_key.strip()
    if title and secret:
        pf = sp.PlayFab(title, secret)
        try:
            pf.sign_in()
            print(f"[ok] PlayFab sign-in works for title {title}")
        except sp.PlayFabError as e:
            failures.append(f"PlayFab sign-in failed: {e}")
            ok = False
            pf = None

        if pf:
            try:
                rev = pf.admin("/Admin/GetCloudScriptRevision", {})
                version = rev.get("Version")
                revision = rev.get("Revision")
                files = list(rev.get("Files") or [])
                print(f"[i] CloudScript latest: Version={version} Revision={revision} "
                      f"IsPublished={rev.get('IsPublished')} files={len(files)}")
                if rev.get("IsPublished") is not True:
                    failures.append("latest CloudScript revision is NOT published (Admin/UpdateCloudScript with Publish=true)")
                    ok = False
                else:
                    print(f"[ok] CloudScript published: Version={version} Revision={revision}")
                if not any((f.get("Filename") or "") == "gilla_cloudscript.js" for f in files):
                    failures.append(f"CloudScript has no gilla_cloudscript.js (files: {[f.get('Filename') for f in files]})")
                    ok = False
            except sp.PlayFabError as e:
                failures.append(f"CloudScript check failed: {e}")
                ok = False

            try:
                cfg = pf.post("/Catalog/GetCatalogConfig", {})
                conf = cfg.get("Config") or {}
                types = (conf.get("Catalog") or {}).get("ContentTypes") or []
                enabled = bool(conf.get("IsCatalogEnabled")) and sp.CONTENT_TYPE in types
                if enabled:
                    print(f"[ok] Economy v2 enabled, content types: {types}")
                else:
                    failures.append(f"Economy v2 not fully enabled: IsCatalogEnabled={conf.get('IsCatalogEnabled')} types={types}")
                    ok = False
            except sp.PlayFabError as e:
                failures.append(f"Economy v2 config check failed: {e}")
                ok = False

            try:
                items = sp.published_map(pf)
                print(f"[i] Published Economy v2 items: {len(items)}")
                for need in ("CO", "BO"):
                    if need not in items:
                        failures.append(f"currency {need} missing from Economy v2 catalog")
                        ok = False
                if a.expect_items and len(items) < a.expect_items:
                    failures.append(f"expected at least {a.expect_items} catalog items, found {len(items)}")
                    ok = False
            except sp.PlayFabError as e:
                failures.append(f"Catalog check failed: {e}")
                ok = False
    else:
        print("[i] PlayFab credentials not provided — skipped live server checks (asset checks only).")

    if ok:
        print("\nRESULT: OK")
        return 0
    print("\nRESULT: FAILED")
    for f in failures:
        print("  -", f)
    return 1


if __name__ == "__main__":
    sys.exit(main())
