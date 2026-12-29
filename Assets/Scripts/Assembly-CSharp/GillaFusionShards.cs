// Grilla: several Photon Fusion app ids so more players can be online at once (one free app id stops at 20 CCU).
// The primary app id stays in PhotonAppSettings.asset; extra ids come from Resources/fusion_shards.txt, written by
// scripts/configure_servers.py from build secrets (one "fusionGuid,voiceGuid" per line). Public room codes and
// private room codes pick the same shard on every headset, so players who share a code always meet.
using System;
using System.Collections.Generic;
using System.IO;
using Fusion;
using Fusion.Photon.Realtime;
using UnityEngine;

public static class GillaFusionShards
{
    private const string FileName = "fusion_shards";
    private static string[] fusion;
    private static string[] voice;
    private static bool loaded;

    private static bool IsGuid(string s)
    {
        if (string.IsNullOrEmpty(s) || s.Length != 36) return false;
        for (int i = 0; i < s.Length; i++)
        {
            char c = s[i];
            if (i == 8 || i == 13 || i == 18 || i == 23) { if (c != '-') return false; }
            else if (!Uri.IsHexDigit(c)) return false;
        }
        return true;
    }

    private static void Add(List<string> f, List<string> v, string fId, string vId)
    {
        fId = (fId ?? "").Trim();
        vId = (vId ?? "").Trim();
        if (!IsGuid(fId) || f.IndexOf(fId) >= 0) return;
        f.Add(fId);
        v.Add(IsGuid(vId) ? vId : "");
    }

    private static void Load()
    {
        if (loaded) return;
        loaded = true;
        var f = new List<string>();
        var v = new List<string>();
        string primary = "";
        string primaryVoice = "";
        try
        {
            PhotonAppSettings global = PhotonAppSettings.Global;
            if (global != null && global.AppSettings != null)
            {
                primary = global.AppSettings.AppIdFusion ?? "";
                primaryVoice = global.AppSettings.AppIdVoice ?? "";
            }
        }
        catch (Exception) { }
        // The primary app first, so a build with no shard file behaves exactly as before.
        Add(f, v, primary, primaryVoice);
        try
        {
            TextAsset asset = Resources.Load<TextAsset>(FileName);
            if (asset != null)
            {
                using (StringReader r = new StringReader(asset.text ?? ""))
                {
                    string line;
                    while ((line = r.ReadLine()) != null)
                    {
                        line = line.Trim();
                        if (line.Length == 0 || line.StartsWith("#")) continue;
                        string[] p = line.Split(',');
                        string vId = p.Length > 1 ? p[1] : primaryVoice;
                        Add(f, v, p[0], vId);
                    }
                }
            }
        }
        catch (Exception e)
        {
            Debug.LogWarning("[GillaFusionShards] couldn't read " + FileName + ": " + e.Message);
        }
        if (f.Count == 0)
        {
            fusion = new string[0];
            voice = new string[0];
        }
        else
        {
            fusion = f.ToArray();
            voice = v.ToArray();
        }
        Debug.Log("[GillaFusionShards] " + fusion.Length + " Fusion app id(s) available");
    }

    public static int Count
    {
        get { Load(); return fusion.Length; }
    }

    public static string FusionId(int shard)
    {
        Load();
        if (fusion.Length == 0) return "";
        if (shard < 0 || shard >= fusion.Length) shard = 0;
        return fusion[shard];
    }

    // Stable across sessions and builds: a room code (prefix + code) or a public lobby key picks one shard.
    public static int ShardFor(string key)
    {
        Load();
        if (fusion.Length <= 1) return 0;
        uint h = 2166136261u;
        string s = key ?? "";
        for (int i = 0; i < s.Length; i++)
        {
            h = unchecked((h ^ s[i]) * 16777619u);
        }
        return (int)(h % (uint)fusion.Length);
    }

    public static FusionAppSettings SettingsFor(int shard)
    {
        Load();
        FusionAppSettings settings = PhotonAppSettings.Global.AppSettings.GetCopy();
        string id = FusionId(shard);
        if (!string.IsNullOrEmpty(id))
        {
            settings.AppIdFusion = id;
            settings.AppIdRealtime = id;
        }
        return settings;
    }

    // Photon Voice follows the runner and reads its app id from PhotonAppSettings at connect time.
    public static void ApplyVoice(int shard)
    {
        Load();
        if (voice == null || voice.Length == 0) return;
        if (shard < 0 || shard >= voice.Length) shard = 0;
        string id = voice[shard];
        if (string.IsNullOrEmpty(id)) return;
        try
        {
            PhotonAppSettings global = PhotonAppSettings.Global;
            if (global != null && global.AppSettings != null)
            {
                global.AppSettings.AppIdVoice = id;
            }
        }
        catch (Exception) { }
    }
}
