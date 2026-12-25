#!/usr/bin/env python3
"""Prepare a new source launcher manifest or verify the actual merged manifest.

This preserves the host Application, Unity metadata and permissions. It does not
modify an APK, replace the tested launcher or change any device installation.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from xml.dom import Node, minidom

ANDROID = "http://schemas.android.com/apk/res/android"
UNITY = "com.unity3d.player.UnityPlayerActivity"
BOOTSTRAP = "org.gosrecomp.bootstrap.BootstrapActivity"
MAIN = "android.intent.action.MAIN"
LAUNCHER = "android.intent.category.LAUNCHER"


def children(node, tag):
    return [child for child in node.childNodes if child.nodeType == Node.ELEMENT_NODE and child.tagName == tag]


def attribute(node, name):
    return node.getAttributeNS(ANDROID, name)


def set_attribute(node, name, value):
    node.setAttributeNS(ANDROID, "android:" + name, value)


def parse(data):
    if len(data) > 1024 * 1024:
        raise ValueError("Manifest exceeds the supported size")
    text = data.decode("utf-8-sig")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("Oversized manifests, DTDs and entities are not supported")
    doc = minidom.parseString(data)
    root = doc.documentElement
    if root.tagName != "manifest" or root.getAttribute("xmlns:android") != ANDROID:
        raise ValueError("Expected an Android XML source manifest")
    apps = children(root, "application")
    if len(apps) != 1:
        raise ValueError("Expected exactly one application")
    app = apps[0]
    if attribute(app, "enabled") == "false" or attribute(app, "hasCode") == "false":
        raise ValueError("Application code and launch must be enabled")
    return doc, root, app


def resolved_name(root, node, field="name"):
    name = attribute(node, field)
    package = root.getAttribute("package")
    if name.startswith("."):
        return package + name
    if name and "." not in name and package:
        return package + "." + name
    return name


def names(node, tag):
    return [attribute(child, "name") for child in children(node, tag)]


def launcher_filters(app):
    return [
        (activity, intent)
        for kind in ("activity", "activity-alias")
        for activity in children(app, kind)
        for intent in children(activity, "intent-filter")
        if MAIN in names(intent, "action") and LAUNCHER in names(intent, "category")
    ]


def supported_sdk(root, *, required):
    sdks = children(root, "uses-sdk")
    if len(sdks) > 1 or (required and len(sdks) != 1):
        raise ValueError("The merged manifest must declare one supported minSdkVersion")
    if sdks:
        value = attribute(sdks[0], "minSdkVersion")
        if not value.isdecimal() or int(value) < 26:
            raise ValueError("Bootstrap requires Android API 26 or newer")


def validate(data: bytes, *, require_sdk=False):
    _, root, app = parse(data)
    supported_sdk(root, required=require_sdk)
    if attribute(app, "appCategory") != "game" or attribute(app, "isGame") != "true":
        raise ValueError("The game host must retain its Android game classification")
    unity = [a for a in children(app, "activity") if resolved_name(root, a) == UNITY]
    bootstrap = [a for a in children(app, "activity") if resolved_name(root, a) == BOOTSTRAP]
    launchers = launcher_filters(app)
    if len(unity) != 1 or len(bootstrap) != 1 or len(launchers) != 1 or launchers[0][0] is not bootstrap[0]:
        raise ValueError("Expected one bootstrap launcher and one internal Unity activity")
    if attribute(unity[0], "exported") != "false" or attribute(bootstrap[0], "exported") != "true":
        raise ValueError("Unity must be internal and bootstrap must be the public launcher")
    if children(unity[0], "intent-filter"):
        raise ValueError("Additional Unity launch filters need explicit review")
    for activity in unity + bootstrap:
        if attribute(activity, "enabled") == "false" or attribute(activity, "permission") or attribute(activity, "process"):
            raise ValueError("Separate processes, disabled activities and permission gates need explicit review")
    for alias in children(app, "activity-alias"):
        if resolved_name(root, alias, "targetActivity") == UNITY:
            raise ValueError("An alias can bypass the bootstrap launcher")
    return True


CONFIG_CHANGES = "mcc|mnc|locale|touchscreen|keyboard|keyboardHidden|navigation|orientation|screenLayout|uiMode|screenSize|smallestScreenSize|layoutDirection|density|fontScale"


def prepare(data: bytes) -> bytes:
    doc, root, app = parse(data)
    supported_sdk(root, required=False)
    set_attribute(app, "appCategory", "game")
    set_attribute(app, "isGame", "true")
    if any(resolved_name(root, node) == BOOTSTRAP for kind in ("activity", "activity-alias") for node in children(app, kind)):
        raise ValueError("Bootstrap is already declared; verify the existing integration")
    unity = [node for node in children(app, "activity") if resolved_name(root, node) == UNITY]
    launchers = launcher_filters(app)
    if len(unity) != 1 or len(launchers) != 1 or launchers[0][0] is not unity[0]:
        raise ValueError("Expected exactly one direct Unity launcher")
    set_attribute(app, "largeHeap", "true")
    if not any(attribute(node, "name") == "android.game_mode_config" for node in children(app, "meta-data")):
        mode = doc.createElement("meta-data")
        set_attribute(mode, "name", "android.game_mode_config")
        set_attribute(mode, "resource", "@xml/game_mode_config")
        app.appendChild(mode)
    source = unity[0]
    set_attribute(source, "configChanges", CONFIG_CHANGES)
    intent = launchers[0][1]
    if names(intent, "action") != [MAIN] or names(intent, "category") != [LAUNCHER] or children(intent, "data") or intent.attributes.length:
        raise ValueError("Complex launcher intent filters require manual integration")
    if len(children(source, "intent-filter")) != 1:
        raise ValueError("Additional Unity launch filters require explicit review")
    bootstrap = doc.createElement("activity")
    set_attribute(bootstrap, "name", BOOTSTRAP)
    set_attribute(bootstrap, "configChanges", CONFIG_CHANGES)
    set_attribute(bootstrap, "exported", "true")
    set_attribute(bootstrap, "theme", "@android:style/Theme.Material.NoActionBar.Fullscreen")
    orientation = attribute(source, "screenOrientation")
    if orientation:
        set_attribute(bootstrap, "screenOrientation", orientation)
    source.removeChild(intent)
    bootstrap.appendChild(intent)
    set_attribute(source, "exported", "false")
    app.appendChild(bootstrap)
    result = doc.toxml(encoding="utf-8")
    validate(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    build = modes.add_parser("prepare")
    build.add_argument("input", type=Path)
    build.add_argument("output", type=Path)
    verify = modes.add_parser("verify-merged")
    verify.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "prepare":
            prepared = prepare(args.input.read_bytes())
            resource = args.output.parent / "res/xml/game_mode_config.xml"
            if not resource.exists() and not args.output.exists():
                resource.parent.mkdir(parents=True, exist_ok=True)
                with resource.open("x", encoding="utf-8") as xml:
                    xml.write("<game-mode-config/>")
            with args.output.open("xb") as output:
                output.write(prepared)
            print("Prepared a new source manifest. Verify the merged manifest after the Android build.")
        else:
            validate(args.input.read_bytes(), require_sdk=True)
            print("Merged bootstrap launcher and Android API checks passed.")
    except (OSError, ValueError) as error:
        parser.exit(2, str(error) + "\n")


if __name__ == "__main__":
    main()
