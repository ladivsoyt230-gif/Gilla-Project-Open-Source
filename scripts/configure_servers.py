#!/usr/bin/env python3
"""
Configure the Gilla Unity project to use your own Photon Fusion, Photon Voice
and PlayFab title.

Patches:
  Assets/Resources/PhotonAppSettings.asset
      AppIdFusion, AppIdVoice, FixedRegion
  Assets/PlayFabSDK/Shared/Public/Resources/PlayFabSharedSettings.asset
      TitleId

Values come from CLI flags or environment variables (flags win):
  PHOTON_FUSION_APP_ID   Fusion app id (GUID)
  PHOTON_VOICE_APP_ID    Voice app id (GUID)
  PLAYFAB_TITLE_ID       PlayFab title id (e.g. 1A2B3C)
  PHOTON_REGION          usw / us / eu / asia / jp / au / in / ru (optional)

Empty values leave the current value untouched, so you can configure only
one server at a time. Run from the repository root (or pass --project-dir).
"""
import argparse
import os
import re
import sys

PHOTON_FILE = "Assets/Resources/PhotonAppSettings.asset"
PLAYFAB_FILE = "Assets/PlayFabSDK/Shared/Public/Resources/PlayFabSharedSettings.asset"

GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
TITLE_RE = re.compile(r"^[A-Z0-9]{1,16}$")
REGIONS = {"usw", "us", "usw2", "eu", "asia", "jp", "au", "in", "ru", "sa", "kr", "cn"}


def patch_field(text, field, value, path):
    """Replace `  <field>: <old>` exactly once, keeping indentation."""
    if value is None:
        return text
    pattern = re.compile(rf"^(\s*{re.escape(field)}:\s*).*$", re.MULTILINE)
    matches = pattern.findall(text)
    if len(matches) != 1:
        sys.exit(f"ERROR: {path}: expected exactly one '{field}:' line, found {len(matches)}")
    return pattern.sub(lambda m: m.group(1) + value, text, count=1)


def main():
    ap = argparse.ArgumentParser(description="Point the Gilla Unity project at your own Photon + PlayFab servers.")
    ap.add_argument("--project-dir", default=".", help="Unity project root (default: current directory)")
    ap.add_argument("--photon-fusion", default=os.environ.get("PHOTON_FUSION_APP_ID", ""))
    ap.add_argument("--photon-voice", default=os.environ.get("PHOTON_VOICE_APP_ID", ""))
    ap.add_argument("--playfab-title", default=os.environ.get("PLAYFAB_TITLE_ID", ""))
    ap.add_argument("--region", default=os.environ.get("PHOTON_REGION", ""))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    fusion = a.photon_fusion.strip()
    voice = a.photon_voice.strip()
    title = a.playfab_title.strip()
    region = a.region.strip().lower()

    changed = 0

    if fusion or voice or region:
        path = os.path.join(a.project_dir, PHOTON_FILE)
        if not os.path.exists(path):
            sys.exit(f"ERROR: file not found: {path} (run from the repo root or pass --project-dir)")
        with open(path, "r", encoding="utf-8", newline="") as f:
            text = f.read()
        if fusion:
            if not GUID_RE.match(fusion):
                sys.exit(f"ERROR: PHOTON_FUSION_APP_ID is not a GUID: {fusion!r}")
            text = patch_field(text, "AppIdFusion", fusion, path)
            print(f"[+] Fusion App ID -> {fusion}")
            changed += 1
        if voice:
            if not GUID_RE.match(voice):
                sys.exit(f"ERROR: PHOTON_VOICE_APP_ID is not a GUID: {voice!r}")
            text = patch_field(text, "AppIdVoice", voice, path)
            print(f"[+] Voice App ID  -> {voice}")
            changed += 1
        if region:
            if region not in REGIONS:
                sys.exit(f"ERROR: unknown Photon region {region!r}; expected one of: {', '.join(sorted(REGIONS))}")
            text = patch_field(text, "FixedRegion", region, path)
            print(f"[+] Fixed region  -> {region}")
            changed += 1
        if not a.dry_run:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)

    if title:
        if not TITLE_RE.match(title):
            sys.exit(f"ERROR: PLAYFAB_TITLE_ID must be 1-16 uppercase hex chars (e.g. 1C9B1A), got {title!r}")
        path = os.path.join(a.project_dir, PLAYFAB_FILE)
        if not os.path.exists(path):
            sys.exit(f"ERROR: file not found: {path} (run from the repo root or pass --project-dir)")
        with open(path, "r", encoding="utf-8", newline="") as f:
            text = f.read()
        text = patch_field(text, "TitleId", title, path)
        print(f"[+] PlayFab Title -> {title}")
        if not a.dry_run:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        changed += 1

    if changed == 0:
        print("Nothing to do: pass --photon-fusion/--photon-voice/--playfab-title/--region or set the env vars.")
        print("Refusing to guess values. The game stays on the original author's servers until configured.")
        return 2

    print("DRY RUN: no files written." if a.dry_run else f"Done: patched {changed} setting(s) on your own servers.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
