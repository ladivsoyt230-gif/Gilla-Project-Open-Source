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
  PHOTON_FUSION_APP_ID   Fusion app id (GUID), or comma-separated list of ids
  PHOTON_VOICE_APP_ID    Voice app id (GUID), or comma-separated list of ids
  PHOTON_FUSION_APP_IDS  optional extra Fusion ids, comma/space/newline separated (takes priority; any number of shards, optional)
  PHOTON_VOICE_APP_IDS   optional Voice ids matching PHOTON_FUSION_APP_IDS (comma/space/newline separated)
  PLAYFAB_TITLE_ID       PlayFab title id (e.g. 1A2B3C)
  PHOTON_REGION          usw / us / eu / asia / jp / au / in / ru (optional)

Extra Fusion shards are written to Assets/Resources/fusion_shards.txt (one "fusionGuid,voiceGuid" per line).

Empty values leave the current value untouched, so you can configure only
one server at a time. Run from the repository root (or pass --project-dir).
"""
import argparse
import os
import re
import sys

PHOTON_FILE = "Assets/Resources/PhotonAppSettings.asset"
PLAYFAB_FILE = "Assets/PlayFabSDK/Shared/Public/Resources/PlayFabSharedSettings.asset"
SHARDS_FILE = "Assets/Resources/fusion_shards.txt"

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
    ap.add_argument("--photon-fusion-ids", default=os.environ.get("PHOTON_FUSION_APP_IDS", ""))
    ap.add_argument("--photon-voice-ids", default=os.environ.get("PHOTON_VOICE_APP_IDS", ""))
    ap.add_argument("--playfab-title", default=os.environ.get("PLAYFAB_TITLE_ID", ""))
    ap.add_argument("--region", default=os.environ.get("PHOTON_REGION", ""))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    def split_ids(value):
        # Accept commas, semicolons, spaces and newlines (GitHub secret textarea may wrap lines).
        return [x.strip().strip('"').strip("'") for x in re.split(r"[\s,;]+", value or "") if x.strip()]

    fusion_list = split_ids(a.photon_fusion_ids) or split_ids(a.photon_fusion)
    voice_list = split_ids(a.photon_voice_ids) or split_ids(a.photon_voice)
    fusion = fusion_list[0] if fusion_list else ""
    voice = voice_list[0] if voice_list else ""
    title = a.playfab_title.strip()
    region = a.region.strip().lower()

    changed = 0

    if fusion or voice or region:
        path = os.path.join(a.project_dir, PHOTON_FILE)
        if not os.path.exists(path):
            sys.exit(f"ERROR: file not found: {path} (run from the repo root or pass --project-dir)")
        with open(path, "r", encoding="utf-8", newline="") as f:
            text = f.read()
        for fid in fusion_list:
            if not GUID_RE.match(fid):
                sys.exit(f"ERROR: Fusion App ID is not a GUID: {fid!r}")
        for vid in voice_list:
            if not GUID_RE.match(vid):
                sys.exit(f"ERROR: Voice App ID is not a GUID: {vid!r}")
        if fusion:
            text = patch_field(text, "AppIdFusion", fusion, path)
            print(f"[+] Fusion App ID -> {fusion}" + (f" (+{len(fusion_list)-1} more shard(s))" if len(fusion_list) > 1 else ""))
            changed += 1
        if voice:
            text = patch_field(text, "AppIdVoice", voice, path)
            print(f"[+] Voice App ID  -> {voice}" + (f" (+{len(voice_list)-1} more)" if len(voice_list) > 1 else ""))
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

    if fusion_list:
        shards_path = os.path.join(a.project_dir, SHARDS_FILE)
        pairs = []
        for i, fid in enumerate(fusion_list):
            vid = voice_list[i] if i < len(voice_list) else ""
            pairs.append(f"{fid},{vid}")
        if not a.dry_run:
            os.makedirs(os.path.dirname(shards_path), exist_ok=True)
            with open(shards_path, "w", encoding="utf-8", newline="\n") as f:
                f.write("# fusionGuid,voiceGuid per shard (generated by scripts/configure_servers.py)\n")
                f.write("\n".join(pairs) + "\n")
        print(f"[+] Fusion shards -> {len(pairs)} app id pair(s) in {SHARDS_FILE}")
        changed += 1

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
