"""Refresh Java bootstrap classes in a locally supplied, single-DEX Android player."""

import argparse
from pathlib import Path
import subprocess
import tempfile
import zipfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("player", "dex", "output"):
        parser.add_argument(name, type=Path, help={
            "player": "Unity AndroidPlayer directory (SDK build-tools 30.0.2)",
            "dex": "previous private runtime classes.dex",
            "output": "new classes.dex; must not exist",
        }[name])
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output file")
    here = Path(__file__).resolve().parent
    source = here.parents[2] / "android/bootstrap/src/main/java/org/gosrecomp/bootstrap"
    sdk = args.player.resolve() / "SDK"
    api = sdk / "platforms/android-30/android.jar"
    d8 = ["java", "-cp", sdk / "build-tools/30.0.2/lib/d8.jar",
          "com.android.tools.r8.D8", "--min-api", "26"]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        split, classes, final = [root / name for name in ("split", "classes", "final")]
        for directory in (split, classes, final):
            directory.mkdir()
        subprocess.run([*d8, "--file-per-class", "--output", split, args.dex], check=True)
        original = split / "com/unity3d/player/UnityPlayerActivity.dex"
        if not original.is_file() or not (split / "org/gosrecomp/bootstrap/BootstrapActivity.dex").is_file():
            parser.error("expected a merged Unity and bootstrap runtime")
        # Compile against the SDK API. Keep the customized player and display policy in the input.
        import os
        javac = ["javac", "--release", "8", "-encoding", "UTF-8", "-classpath"]
        jar = args.player / "Variations/il2cpp/Release/Classes/classes.jar"
        cp = os.pathsep.join(map(str, (api, jar)))
        subprocess.run([*javac, cp, "-d", root,
                        args.player / "Source/com/unity3d/player/UnityPlayerActivity.java"], check=True)
        subprocess.run([*javac, cp + os.pathsep + str(root), "-d", classes,
                        *sorted(source.glob("*.java")), here / "GamePlayerActivity.java"], check=True)
        # A ZIP avoids the Windows command line limit. Keep all non-bootstrap classes.
        with zipfile.ZipFile(root / "player.zip", "w") as archive:
            for file in sorted(split.rglob("*.dex")):
                name = file.relative_to(split).as_posix()
                if not name.startswith("org/gosrecomp/bootstrap/"):
                    archive.write(file, name)
        with zipfile.ZipFile(root / "bootstrap.jar", "w") as archive:
            for file in sorted(classes.rglob("*.class")):
                archive.write(file, file.relative_to(classes))
        subprocess.run([*d8, "--lib", api, "--output", final,
                        root / "bootstrap.jar", root / "player.zip"], check=True)
        data = (final / "classes.dex").read_bytes()
        if len(list(final.glob("*.dex"))) != 1 or b"Lorg/gosrecomp/bootstrap/GamePlayerActivity;" not in data:
            raise ValueError("expected one DEX with the gamepad adapter")
        with args.output.open("xb") as out:
            out.write(data)


if __name__ == "__main__":
    main()
