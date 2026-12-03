#!/usr/bin/env python3
"""YemenChat branding/build patcher for the official SimpleX multiplatform source."""
import glob, os, re
from PIL import Image, ImageDraw

ROOT = os.getcwd()
MP = os.path.join(ROOT, "apps", "multiplatform")
APP_NAME = "يمن شات"
APP_ID = "com.esmail4g.yemenchat"
DEV_CREDIT = "برمجة وتطوير: إسماعيل فورجي"

def read(path):
    with open(path, encoding="utf-8") as f: return f.read()

def write(path, value):
    with open(path, "w", encoding="utf-8") as f: f.write(value)

def patch_gradle():
    path = os.path.join(MP, "android", "build.gradle.kts")
    txt = read(path)
    txt, n = re.subn(r'applicationId\s*=\s*"[^"]+"', f'applicationId = "{APP_ID}"', txt, count=1)
    if not n: raise RuntimeError("applicationId not found in android/build.gradle.kts")
    txt, n = re.subn(r'include\(([^\n)]*?"armeabi-v7a"[^\n)]*?)\)', 'include("arm64-v8a")', txt)
    if not n: raise RuntimeError("ABI include block not found; refusing a non-arm64 build")
    txt = re.sub(r'jniLibs\.useLegacyPackaging\s*=\s*[^\n]+', 'jniLibs.useLegacyPackaging = true', txt)
    if "abortOnError = false" not in txt:
        txt = txt.replace("android {", "android {\n    lint { abortOnError = false; checkReleaseBuilds = false }", 1)
    write(path, txt)
    common = os.path.join(MP, "common", "build.gradle.kts")
    if os.path.exists(common):
        c = read(common)
        c = re.sub(r'dependsOn\([^)]*cmake[^)]*\)', '// prebuilt arm64 native libraries', c)
        write(common, c)

def patch_manifest_and_properties():
    manifest = os.path.join(MP, "android", "src", "main", "AndroidManifest.xml")
    t = read(manifest)
    t = t.replace('${extract_native_libs}', 'true')
    t = re.sub(r'android:label="[^"]*"', f'android:label="{APP_NAME}"', t)
    write(manifest, t)
    lp = os.path.join(MP, "local.properties")
    lines = [x for x in read(lp).splitlines() if not x.startswith(("app.name=", "application_id"))] if os.path.exists(lp) else []
    lines.append(f"app.name={APP_NAME}")
    write(lp, "\n".join(lines) + "\n")

def patch_strings():
    for path in glob.glob(os.path.join(MP, "**", "strings.xml"), recursive=True):
        old = read(path)
        lines = []
        for line in old.splitlines():
            low = line.lower()
            if any(x in low for x in ("http://", "https://", "simplex.chat", "@")):
                lines.append(line); continue
            line = re.sub(r">(SimpleX\s+Chat|SimpleX)<", f">{APP_NAME}<", line, flags=re.I)
            line = line.replace("سيمبلكس", APP_NAME).replace("سمبلكس", APP_NAME)
            lines.append(line)
        new = "\n".join(lines) + ("\n" if old.endswith("\n") else "")
        if new != old: write(path, new)

def patch_about_credit():
    # Settings > Help & Support > About calls SimpleXInfo(..., onboarding=False).
    path = os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "views", "onboarding", "SimpleXInfo.kt")
    if not os.path.isfile(path): raise FileNotFoundError("Compose About view missing: " + path)
    txt = read(path)
    if DEV_CREDIT in txt: return
    anchor = '''        TextButtonBelowOnboardingButton(stringResource(MR.strings.why_simplex_is_built), icon = painterResource(MR.images.ic_info), onClick = {
          ModalManager.fullscreen.showModal { HowItWorks(user, onboardingStage) }
        })'''
    if anchor not in txt:
        raise RuntimeError("SimpleXInfo.kt About footer changed; cannot safely insert developer credit")
    credit = anchor + '''

        if (onboardingStage == null) {
          Text(
            text = "برمجة وتطوير: إسماعيل فورجي",
            modifier = Modifier.padding(top = 8.dp, bottom = 8.dp),
            style = MaterialTheme.typography.caption,
            color = MaterialTheme.colors.secondary,
            textAlign = TextAlign.Center
          )
        }'''
    write(path, txt.replace(anchor, credit, 1))

def patch_icons():
    src = os.path.join(ROOT, "yemenchat_kit", "yemenchat_icon.png")
    if not os.path.isfile(src):
        print("[WARN] yemenchat_icon.png missing; launcher icon unchanged")
        return
    image = Image.open(src).convert("RGBA")
    res = os.path.join(MP, "android", "src", "main", "res")
    sizes = {"mipmap-mdpi":48,"mipmap-hdpi":72,"mipmap-xhdpi":96,"mipmap-xxhdpi":144,"mipmap-xxxhdpi":192}
    for folder, size in sizes.items():
        d = os.path.join(res, folder)
        if not os.path.isdir(d): continue
        square = image.resize((size,size), Image.Resampling.LANCZOS)
        round_img = Image.new("RGBA",(size,size),(0,0,0,0))
        mask = Image.new("L",(size,size),0)
        ImageDraw.Draw(mask).ellipse((0,0,size-1,size-1),fill=255)
        round_img.paste(square,(0,0),mask)
        for name in os.listdir(d):
            if name.endswith((".png",".webp")):
                (round_img if "round" in name else square).save(os.path.join(d,name))

if __name__ == "__main__":
    patch_gradle()
    patch_manifest_and_properties()
    patch_strings()
    patch_about_credit()
    patch_icons()
    print("[DONE] YemenChat branding applied:", APP_ID, DEV_CREDIT)
