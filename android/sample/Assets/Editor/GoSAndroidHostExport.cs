#if UNITY_EDITOR
using System;
using System.IO;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

// Execute with a licensed Unity 2020.3.30f1 editor:
// -batchmode -quit -nographics -projectPath android/sample
// -executeMethod GoSAndroidHostExport.Export -logFile <log>
// This exports a minimal Android Unity bridge host; NOT Castlevania.
public static class GoSAndroidHostExport
{
    public static void Export()
    {
        if (Application.unityVersion != "2020.3.30f1")
            throw new InvalidOperationException("Unity 2020.3.30f1 required. Found " + Application.unityVersion);

        string project = Directory.GetParent(Application.dataPath).FullName;
        string pluginPath = Path.Combine(project, "Assets/Plugins/Android/libs/GoSUnityBridge.aar");
        if (!File.Exists(pluginPath))
            throw new FileNotFoundException("Run tools/prepare_unity_host.py with a CI-built AAR first", pluginPath);

        // Batchmode platform selection must occur before script execution via -buildTarget Android.
        if (EditorUserBuildSettings.activeBuildTarget != BuildTarget.Android)
            throw new InvalidOperationException("Launch Unity with -buildTarget Android");
        EditorUserBuildSettings.exportAsGoogleAndroidProject = true;
        PlayerSettings.SetScriptingBackend(BuildTargetGroup.Android, ScriptingImplementation.IL2CPP);
        PlayerSettings.Android.targetArchitectures = AndroidArchitecture.ARM64;
        PlayerSettings.Android.minSdkVersion = AndroidSdkVersions.AndroidApiLevel26;
        PlayerSettings.SetApplicationIdentifier(BuildTargetGroup.Android, "org.gosrecomp.unityhostprobe");
        PlayerSettings.bundleVersion = "0.1-unity-probe";
        PlayerSettings.Android.bundleVersionCode = 1;
        PlayerSettings.productName = "GoS Bridge Unity Host Probe";

        AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
        var importer = AssetImporter.GetAtPath("Assets/Plugins/Android/libs/GoSUnityBridge.aar") as PluginImporter;
        if (importer == null)
            throw new InvalidOperationException("Unity did not recognize the Android AAR plug-in");
        importer.SetCompatibleWithAnyPlatform(false);
        importer.SetCompatibleWithPlatform(BuildTarget.Android, true);
        importer.SaveAndReimport();
        const string scenePath = "Assets/Scenes/GoSBridgeHost.unity";
        if (!AssetDatabase.IsValidFolder("Assets/Scenes"))
            AssetDatabase.CreateFolder("Assets", "Scenes");
        Scene scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);
        GameObject go = new GameObject("GoSBridgeHostProbe");
        go.AddComponent<GoSBridgeProbe>();
        if (!EditorSceneManager.SaveScene(scene, scenePath))
            throw new InvalidOperationException("Could not save the bridge-only scene");

        string exportPath = Environment.GetEnvironmentVariable("GOS_UNITY_EXPORT");
        if (string.IsNullOrEmpty(exportPath))
            exportPath = Path.Combine(project, "Builds/AndroidExport");
        exportPath = Path.GetFullPath(exportPath);
        Directory.CreateDirectory(exportPath);
        var options = new BuildPlayerOptions {
            scenes = new[] { scenePath },
            locationPathName = exportPath,
            target = BuildTarget.Android,
            options = BuildOptions.None
        };
        BuildReport report = BuildPipeline.BuildPlayer(options);
        if (report.summary.result != BuildResult.Succeeded)
            throw new InvalidOperationException("Unity Android export failed: " + report.summary.result);
        Debug.Log("GOS_UNITY_ANDROID_EXPORT_SUCCESS (bridge-only project): " + exportPath);
    }
}
#endif
