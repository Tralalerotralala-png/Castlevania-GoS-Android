"""Static consistency checks for the Java <-> JNI <-> release-verifier surface of the Unity bridge.

A mismatch here would otherwise surface as UnsatisfiedLinkError on a phone. No Android toolchain needed.
"""
import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "android/bridge/src/main/java/org/gosrecomp/unitybridge/NativeBridge.java"
CPP_DIR = ROOT / "android/bridge/src/main/cpp"
PREFIX = "Java_org_gosrecomp_unitybridge_NativeBridge_"
JAVA_TO_JNI = {"int": "jint", "float": "jfloat", "boolean": "jboolean", "long[]": "jlongArray", "String": "jstring"}

def java_natives():
    text = JAVA.read_text()
    found = {}
    for ret, name, params in re.findall(r"public static native\s+([\w\[\]]+)\s+(\w+)\(([^)]*)\)\s*;", text):
        types = [p.strip().rsplit(" ", 1)[0] for p in params.split(",") if p.strip()]
        found[name] = (JAVA_TO_JNI[ret], [JAVA_TO_JNI[t] for t in types])
    return found

def cpp_exports():
    found = {}
    pattern = r"GOS_EXPORT\s+JNIEXPORT\s+(\w+)\s+JNICALL\s+" + PREFIX + r"(\w+)\(\s*JNIEnv\*\s*\w*\s*,\s*jclass\s*\w*\s*((?:,[^)]*)?)\)"
    for source in sorted(CPP_DIR.glob("*.cpp")):
        for ret, name, rest in re.findall(pattern, source.read_text()):
            if name in found:
                raise ValueError("duplicate JNI export: " + name)
            types = [p.strip().rsplit(" ", 1)[0] for p in rest.split(",") if p.strip()]
            found[name] = (ret, types)
    return found

def required_symbols():
    spec = importlib.util.spec_from_file_location("verify_release", ROOT / "tools/verify_release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(module.EXPECTED_APK_LIBS["lib/arm64-v8a/libgos_unity_bridge.so"])

class JniSurfaceTests(unittest.TestCase):
    def test_parsers_find_the_bridge(self):
        # Guards against the regexes silently matching nothing.
        self.assertGreaterEqual(len(java_natives()), 9)
        self.assertGreaterEqual(len(cpp_exports()), 9)

    def test_every_java_native_has_a_jni_export_with_matching_types(self):
        java, cpp = java_natives(), cpp_exports()
        self.assertEqual(sorted(java), sorted(cpp))
        for name, signature in java.items():
            self.assertEqual(signature, cpp[name], name)

    def test_release_verifier_requires_every_jni_export(self):
        required = {s[len(PREFIX):] for s in required_symbols() if s.startswith(PREFIX)}
        self.assertEqual(required, set(cpp_exports()))

    def test_release_verifier_requires_the_c_version_exports(self):
        required = required_symbols()
        symbols = {
            "gos_unity_bridge_abi_version": "unity_bridge.cpp",
            "gos_unity_bridge_game_ready": "unity_bridge.cpp",
            "gos_unity_bridge_touch_contract_version": "unity_bridge.cpp",
            "gos_unity_bridge_multitouch_contract_version": "unity_bridge.cpp",
            "gos_unity_bridge_g3_input_contract_version": "g3_button_jni.cpp",
            "gos_unity_bridge_g3_named_lifecycle_version": "g3_button_jni.cpp",
        }
        for symbol, source in symbols.items():
            self.assertIn(symbol, required)
            self.assertIn(symbol, (CPP_DIR / source).read_text())

    def test_g3_diagnostic_surface_is_additive(self):
        java = java_natives()
        self.assertEqual(java["nativeG3InputVersion"], ("jint", []))
        self.assertEqual(java["nativeG3RegisterButton"], ("jint", ["jstring"]))
        self.assertEqual(java["nativeG3BeginFrame"], ("jboolean", ["jint", "jfloat"]))
        self.assertEqual(java["nativeG3ButtonDown"], ("jboolean", ["jint"]))
        self.assertEqual(java["nativeG3ButtonUp"], ("jboolean", ["jint"]))
        self.assertEqual(java["nativeG3NamedLifecycleVersion"], ("jint", []))
        for name in ("nativeG3NamedButtonDown", "nativeG3NamedButtonUp", "nativeG3NamedButtonExit"):
            self.assertEqual(java[name], ("jboolean", ["jstring"]))
        self.assertEqual(java["nativeG3CancelButtons"], ("jint", []))
        self.assertEqual(java["nativeG3ResetButtons"], ("jboolean", []))
        self.assertEqual(java["nativeG3ButtonSnapshot"], ("jlongArray", ["jint"]))

    def test_v1_single_touch_surface_is_unchanged(self):
        # The device-verified single-pointer contract must keep its names, signatures and version.
        java = java_natives()
        self.assertEqual(java["nativeAbiVersion"], ("jint", []))
        self.assertEqual(java["nativeGameReady"], ("jboolean", []))
        self.assertEqual(java["nativeTouchContractVersion"], ("jint", []))
        self.assertEqual(java["nativeRecordTouch"], ("jboolean", ["jint", "jint", "jfloat", "jfloat"]))
        self.assertEqual(java["nativeTouchSnapshot"], ("jlongArray", []))
        source = (CPP_DIR / "unity_bridge.cpp").read_text()
        self.assertRegex(source, r"gos_unity_bridge_abi_version\(\) noexcept \{ return 1; \}")
        self.assertRegex(source, r"gos_unity_bridge_touch_contract_version\(\) noexcept \{ return 1; \}")
        self.assertRegex(source, r"gos_unity_bridge_game_ready\(\) noexcept \{ return 0; \}")

    def test_cmake_builds_every_cpp_file_in_the_plugin(self):
        cmake = (CPP_DIR / "CMakeLists.txt").read_text()
        for source in sorted(CPP_DIR.glob("*.cpp")):
            self.assertIn(source.name, cmake, source.name + " is not built into libgos_unity_bridge.so")

    def test_host_cmake_registers_every_cpp_test(self):
        cmake = (ROOT / "tests/CMakeLists.txt").read_text()
        for test in sorted((ROOT / "tests").glob("*_test.cpp")):
            self.assertIn(test.name, cmake, test.name + " is not registered with CTest")

if __name__ == "__main__":
    unittest.main()
