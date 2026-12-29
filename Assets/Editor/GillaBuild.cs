// ORIGINAL PROJECT ATTRIBUTION
// Please preserve the original developer credits and attribution.
// This project contains substantial restoration, development,
// optimization, and implementation work by the credited developer.
// Future modifications and contributions should retain existing
// attribution and acknowledge the original work.

// Editor-only: builds the Quest APK (not part of the game).
// Menu: Gilla > Build Quest APK. Or from the command line: -executeMethod GillaBuild.Apk
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEngine;

public static class GillaBuild
{
    // in the project folder (GIllaAPK/ is git-ignored), so it works on any machine
    public const string Output = "GIllaAPK/Gilla.apk";

    [MenuItem("Gilla/Build Quest APK")]
    public static void Apk()
    {
        Directory.CreateDirectory(Path.GetDirectoryName(Output));
        if (EditorUserBuildSettings.activeBuildTarget != BuildTarget.Android)
        {
            Debug.Log("[GillaBuild] switching the project to Android (the first time re-imports assets and takes a while)");
            EditorUserBuildSettings.SwitchActiveBuildTarget(BuildTargetGroup.Android, BuildTarget.Android);
        }
        PlayerSettings.SetScriptingBackend(NamedBuildTarget.Android, ScriptingImplementation.IL2CPP);
        PlayerSettings.Android.targetArchitectures = AndroidArchitecture.ARM64;
        PlayerSettings.Android.minSdkVersion = AndroidSdkVersions.AndroidApiLevel29;
        // Grilla branding and package id (also set in Player settings, repeated here so a build always gets them).
        PlayerSettings.companyName = "Ladivso";
        PlayerSettings.productName = "Grilla";
        PlayerSettings.SetApplicationIdentifier(NamedBuildTarget.Android, "com.playgrilla.now");
        PlayerSettings.SetApplicationIdentifier(NamedBuildTarget.Standalone, "com.playgrilla.now");
        EditorUserBuildSettings.buildAppBundle = false;
        GillaXRSetup.Android();
        GillaLightmapSetup.Apply();
        int lookProblems = CheckLookAndShards();
        if (lookProblems > 0)
        {
            throw new BuildFailedException("[GillaBuild] " + lookProblems + " lighting/config problem(s): see the errors above; not building a broken APK");
        }

        var options = new BuildPlayerOptions
        {
            scenes = EditorBuildSettings.scenes.Where(s => s.enabled).Select(s => s.path).ToArray(),
            locationPathName = Output,
            target = BuildTarget.Android,
            targetGroup = BuildTargetGroup.Android,
            options = BuildOptions.None,
        };
        Debug.Log("[GillaBuild] building " + string.Join(", ", options.scenes) + " -> " + Output);
        BuildReport report = BuildPipeline.BuildPlayer(options);
        BuildSummary s = report.summary;
        Debug.Log("[GillaBuild] result=" + s.result + " errors=" + s.totalErrors + " warnings=" + s.totalWarnings
            + " size=" + (s.totalSize / (1024 * 1024)) + "MB time=" + s.totalTime);
        if (s.result != BuildResult.Succeeded)
        {
            foreach (var step in report.steps)
                foreach (var m in step.messages)
                    if (m.type == LogType.Error || m.type == LogType.Exception)
                        Debug.LogError("[GillaBuild] " + step.name + ": " + m.content);
        }
        else
        {
            if (!Application.isBatchMode) EditorUtility.RevealInFinder(Output);
        }
    }

    // Grilla: make sure the real 1:1 lighting data and the configured Fusion shards are in the build before
    // spending an Android build on it. The update's lighting is applied at runtime on Quest from Resources;
    // if its table, its 24 lightmaps or its probes are missing, the game would silently fall back to old
    // lighting, so fail the build here with a clear error instead.
    private static int CheckLookAndShards()
    {
        int problems = 0;
        if (!GillaUpdateLighting.On)
        {
            Debug.LogError("[GillaBuild] lighting: GillaUpdateLighting.On is false, the update's lighting won't be applied");
            problems++;
        }
        GillaUpdateLighting.Table table = GillaUpdateLighting.Table.Load();
        if (table == null)
        {
            Debug.LogError("[GillaBuild] lighting: table Resources/" + GillaUpdateLighting.Folder + "/GillaUpdateLighting.bytes is missing");
            problems++;
        }
        else
        {
            int missing = 0;
            for (int i = 0; i < table.Slots; i++)
            {
                if (Resources.Load<Texture2D>(GillaUpdateLighting.Folder + "/Lightmap-" + i + "_comp_light") == null) missing++;
                if (Resources.Load<Texture2D>(GillaUpdateLighting.Folder + "/Lightmap-" + i + "_comp_dir") == null) missing++;
            }
            if (missing > 0)
            {
                Debug.LogError("[GillaBuild] lighting: " + missing + " of " + (table.Slots * 2) + " update lightmap textures are missing from Resources");
                problems++;
            }
            if (Resources.Load<LightProbes>(GillaUpdateLighting.Folder + "/LightProbes") == null)
            {
                Debug.LogError("[GillaBuild] lighting: Resources/" + GillaUpdateLighting.Folder + "/LightProbes is missing");
                problems++;
            }
            Debug.Log("[GillaBuild] lighting preflight: " + table.RendererCount + " lightmapped objects, " + table.LightCount
                + " lamps, " + table.Slots + " directional/non-directional lightmaps, probes "
                + (Resources.Load<LightProbes>(GillaUpdateLighting.Folder + "/LightProbes") != null ? "ok" : "MISSING"));
        }
        int shards = GillaFusionShards.Count;
        Debug.Log("[GillaBuild] Fusion shards: " + shards + " app id(s)" + (shards < 5 ? " (CCU about " + (shards * 20) + "; set PHOTON_FUSION_APP_IDS to 5 ids for 100 CCU)" : " (CCU about " + (shards * 20) + ")"));
        if (shards < 1)
        {
            Debug.LogError("[GillaBuild] no Fusion app id found in PhotonAppSettings");
            problems++;
        }
        return problems;
    }
}
