#!/usr/bin/env python3
"""`npx cap add android` sonrasında Android projesini uygulamaya göre ayarlar.

Yapılanlar (hepsi tekrar çalıştırılabilir / idempotent):
  1. Manifest: izinler (titreşim + konum), dikey kilit
  2. Uygulama adı: "Kıble Pusulası" (strings.xml)
  3. Yerel eklenti + MainActivity'ye kayıt (mevcut MainActivity ezilmez, yamalanır)
  4. Tema: durum çubuğu / gezinme çubuğu / açılış ekranı rengi
  5. Simgeler: icons/ klasöründen mipmap-* (klasik, yuvarlak, adaptif)
Kullanım: python3 native/patch_android.py   (proje kökünden)
"""
import glob
import os
import re
import shutil
import sys

from PIL import Image, ImageDraw

BG_HEX = "#101C18"
BG_RGB = (16, 28, 24)
APP_NAME = "Kıble Pusulası"
ANDROID = "android"
RES = f"{ANDROID}/app/src/main/res"
MANIFEST = f"{ANDROID}/app/src/main/AndroidManifest.xml"


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def write(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(t)


def die(msg):
    print("HATA:", msg, file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------- 1. manifest
def patch_manifest():
    m = read(MANIFEST)
    perms = {
        "android.permission.VIBRATE": 'android:name="android.permission.VIBRATE"',
        "android.permission.ACCESS_FINE_LOCATION": 'android:name="android.permission.ACCESS_FINE_LOCATION"',
        "android.permission.ACCESS_COARSE_LOCATION": 'android:name="android.permission.ACCESS_COARSE_LOCATION"',
    }
    add = "".join(
        f'    <uses-permission {attr} />\n' for name, attr in perms.items() if name not in m
    )
    if add:
        i = m.index("<application")
        m = m[:i] + add.lstrip() + "    " + m[i:]
    if "android:screenOrientation" not in m:
        if m.count("<activity") != 1:
            die("Manifestte tek <activity> bekleniyordu")
        m = m.replace("<activity", '<activity android:screenOrientation="portrait"', 1)
    write(MANIFEST, m)
    print("manifest tamam")


# ---------------------------------------------------------------- 2. uygulama adı
def patch_strings():
    p = f"{RES}/values/strings.xml"
    t = read(p)
    for key in ("app_name", "title_activity_main"):
        pat = re.compile(rf'(<string name="{key}">)(.*?)(</string>)', re.S)
        if pat.search(t):
            t = pat.sub(lambda mo: mo.group(1) + APP_NAME + mo.group(3), t)
        else:
            t = t.replace("</resources>", f'    <string name="{key}">{APP_NAME}</string>\n</resources>')
    write(p, t)
    print("uygulama adi:", APP_NAME)


# ---------------------------------------------------------------- 3. eklenti + MainActivity
def patch_java():
    acts = glob.glob(f"{ANDROID}/app/src/main/java/**/MainActivity.java", recursive=True)
    if not acts:
        die("MainActivity.java bulunamadi (Kotlin sablon mu?)")
    act = acts[0]
    pkg = re.search(r"^package\s+([\w.]+);", read(act), re.M).group(1)
    plugin_src = read("native/KibleNativePlugin.java").replace("package com.kible.pusulasi;", f"package {pkg};")
    write(os.path.join(os.path.dirname(act), "KibleNativePlugin.java"), plugin_src)

    t = read(act)
    if "KibleNativePlugin" not in t:
        if "import android.os.Bundle;" not in t:
            t = re.sub(r"(package [\w.]+;\s*)", r"\1\nimport android.os.Bundle;\n", t, count=1)
        sup = re.search(r"super\.onCreate\(\s*savedInstanceState\s*\);", t)
        if sup:
            t = t[:sup.start()] + "registerPlugin(KibleNativePlugin.class);\n        " + t[sup.start():]
            sup = re.search(r"super\.onCreate\(\s*savedInstanceState\s*\);", t)
            t = t[:sup.end()] + "\n        KibleNativePlugin.setupWindow(this);" + t[sup.end():]
        else:
            body = re.search(r"class\s+MainActivity\s+extends\s+BridgeActivity\s*\{(.*)\}\s*$", t, re.S)
            if not body or body.group(1).strip():
                die("MainActivity beklenmedik bicimde; elle bakin")
            t = t[:body.start(1)] + (
                "\n    @Override\n    protected void onCreate(Bundle savedInstanceState) {\n"
                "        registerPlugin(KibleNativePlugin.class);\n"
                "        super.onCreate(savedInstanceState);\n"
                "        KibleNativePlugin.setupWindow(this);\n    }\n") + t[body.end(1):]
        write(act, t)
    print("MainActivity:\n" + read(act))


# ---------------------------------------------------------------- 4. tema
ITEMS_BAR = {
    "android:windowBackground": "@color/kible_bg",
    "android:statusBarColor": "@color/kible_bg",
    "android:navigationBarColor": "@color/kible_bg",
}
ITEMS_SPLASH = {
    "windowSplashScreenBackground": "@color/kible_bg",
    "windowSplashScreenAnimatedIcon": "@mipmap/ic_launcher_foreground",
}


def set_items(block, items):
    for name, val in items.items():
        block = re.sub(rf'\s*<item name="{re.escape(name)}">.*?</item>', "", block, flags=re.S)
        block = block.replace("</style>", f'    <item name="{name}">{val}</item>\n    </style>')
    return block


def patch_theme():
    write(f"{RES}/values/kible_colors.xml",
          f'<?xml version="1.0" encoding="utf-8"?>\n<resources>\n    <color name="kible_bg">{BG_HEX}</color>\n</resources>\n')
    write(f"{RES}/values/ic_launcher_background.xml",
          f'<?xml version="1.0" encoding="utf-8"?>\n<resources>\n    <color name="ic_launcher_background">{BG_HEX}</color>\n</resources>\n')

    p = f"{RES}/values/styles.xml"
    t = read(p)
    hit = 0

    def fix(mo):
        nonlocal hit
        name, block = mo.group(1), mo.group(0)
        if name not in ("AppTheme", "AppTheme.NoActionBar", "AppTheme.NoActionBarLaunch"):
            return block
        hit += 1
        block = set_items(block, ITEMS_BAR)
        if name.endswith("Launch"):
            block = set_items(block, {"android:background": "@color/kible_bg"})
            if "SplashScreen" in block.split(">")[0]:       # parent="Theme.SplashScreen"
                block = set_items(block, ITEMS_SPLASH)
        return block

    t = re.sub(r'<style name="([\w.]+)"[^>]*>.*?</style>', fix, t, flags=re.S)
    if not hit:
        die("styles.xml icinde AppTheme bulunamadi")
    write(p, t)
    print("tema tamam (", hit, "stil )")


# ---------------------------------------------------------------- 5. simgeler
DENS = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}


def round_icon(img, size):
    s = 4
    m = Image.new("L", (size * s, size * s), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size * s - 1, size * s - 1), fill=255)
    out = img.resize((size, size), Image.LANCZOS).convert("RGBA")
    out.putalpha(m.resize((size, size), Image.LANCZOS))
    return out


def patch_icons():
    for f in ("icons/512.png", "icons/maskable-512.png"):
        if not os.path.exists(f):
            die(f + " yok")
    anyi = Image.open("icons/512.png").convert("RGB")
    mask = Image.open("icons/maskable-512.png").convert("RGB")
    for d, k in DENS.items():
        base = f"{RES}/mipmap-{d}"
        os.makedirs(base, exist_ok=True)
        s = round(48 * k)
        anyi.resize((s, s), Image.LANCZOS).save(f"{base}/ic_launcher.png", optimize=True)
        round_icon(anyi, s).save(f"{base}/ic_launcher_round.png", optimize=True)
        # Adaptif ön plan: 108dp tuval, maskable içerik güvenli alana (≈%61) sığacak şekilde küçültülür.
        # Zemin tuvalle aynı düz renk olduğundan kenarlar görünmez.
        fs = round(108 * k)
        inner = round(fs * 0.85)
        fg = Image.new("RGB", (fs, fs), BG_RGB)
        fg.paste(mask.resize((inner, inner), Image.LANCZOS), ((fs - inner) // 2, (fs - inner) // 2))
        fg.save(f"{base}/ic_launcher_foreground.png", optimize=True)
    adaptive = ('<?xml version="1.0" encoding="utf-8"?>\n'
                '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
                '    <background android:drawable="@color/ic_launcher_background"/>\n'
                '    <foreground android:drawable="@mipmap/ic_launcher_foreground"/>\n'
                '</adaptive-icon>\n')
    for n in ("ic_launcher.xml", "ic_launcher_round.xml"):
        write(f"{RES}/mipmap-anydpi-v26/{n}", adaptive)
    print("simgeler tamam")


if __name__ == "__main__":
    if not os.path.isdir(ANDROID):
        die("android/ klasoru yok; once `npx cap add android` calistirin")
    patch_manifest()
    patch_strings()
    patch_java()
    patch_theme()
    patch_icons()
