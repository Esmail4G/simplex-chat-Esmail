#!/usr/bin/env python3
"""YemenChat v1.1 branding, APK size and call-audio patcher."""
import glob
import os
import re
from PIL import Image, ImageDraw

ROOT = os.getcwd()
MP = os.path.join(ROOT, "apps", "multiplatform")
APP_NAME = "يمن شات"
APP_ID = "com.esmail4g.yemenchat"
DEV_CREDIT = "برمجة وتطوير: إسماعيل فورجي"
NOTIFICATION_TITLE = "خدمة يمن شات"

URL_RE = re.compile(
    r"""(?ix)(?:https?://|wss?://|simplex:/|mailto:|tel:)[^\s<>"']+|(?:[a-z0-9-]+\.)*simplex\.(?:chat|im|app)\b[^\s<>"']*"""
)
BRAND_RE = re.compile(r"\bSimpleX(?:\s+Chat)?\b", re.I)
ARABIC_BRAND_RE = re.compile(r"سيمبلكس|سمبلكس")
XML_VALUE_RE = re.compile(r"(<(?:string|item)\b[^>]*>)(.*?)(</(?:string|item)\s*>)", re.I | re.S)
KOTLIN_LITERAL_RE = re.compile(r'"""[\s\S]*?"""|"(?:\\.|[^"\\])*"', re.S)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, value):
    with open(path, "w", encoding="utf-8") as f:
        f.write(value)


def replace_brand(value):
    masked = []

    def hide_url(match):
        token = "__YEMENCHAT_URL_%d__" % len(masked)
        masked.append((token, match.group(0)))
        return token

    value = URL_RE.sub(hide_url, value)
    value = BRAND_RE.sub(APP_NAME, value)
    value = ARABIC_BRAND_RE.sub(APP_NAME, value)
    for token, original in masked:
        value = value.replace(token, original)
    return value


def patch_gradle():
    path = os.path.join(MP, "android", "build.gradle.kts")
    txt = read(path)
    txt, n = re.subn(
        r'applicationId\s*=\s*"[^"]+"',
        'applicationId = "%s"' % APP_ID,
        txt,
        count=1,
    )
    if not n:
        raise RuntimeError("applicationId not found")

    txt, n_abi = re.subn(
        r'include\((?=[^)]*\b(?:armeabi-v7a|x86_64?|x86)\b)[^)]*\)',
        'include("arm64-v8a")',
        txt,
        flags=re.I,
    )
    txt, n_filters = re.subn(
        r'abiFilters\s*\([^)]*\)',
        'abiFilters("arm64-v8a")',
        txt,
        flags=re.I,
    )
    if not n_abi and not n_filters:
        raise RuntimeError("Android ABI declarations not found")

    locale_re = re.compile(
        r'(resourceConfigurations\s*\+=\s*listOf\s*\()[\s\S]*?(\))',
        re.I,
    )
    txt, locale_count = locale_re.subn(
        r'\1"ar", "en"\2',
        txt,
        count=1,
    )
    if not locale_count:
        marker = "    defaultConfig {\n"
        if marker not in txt:
            raise RuntimeError("Android defaultConfig block not found")
        txt = txt.replace(
            marker,
            marker + '        resourceConfigurations += listOf("ar", "en")\n',
            1,
        )

    if re.search(r'jniLibs\.useLegacyPackaging\s*=', txt):
        txt = re.sub(
            r'jniLibs\.useLegacyPackaging\s*=\s*[^\n]+',
            'jniLibs.useLegacyPackaging = true',
            txt,
        )
    else:
        marker = "    packaging {\n"
        if marker not in txt:
            raise RuntimeError("Android packaging block not found")
        txt = txt.replace(
            marker,
            marker + "        jniLibs.useLegacyPackaging = true\n",
            1,
        )

    if "abortOnError = false" not in txt:
        txt = txt.replace(
            "android {\n",
            "android {\n    lint { abortOnError = false; checkReleaseBuilds = false }\n",
            1,
        )
    write(path, txt)


def patch_manifest_and_properties():
    manifest = os.path.join(MP, "android", "src", "main", "AndroidManifest.xml")
    txt = read(manifest)
    txt = txt.replace("$" + "{extract_native_libs}", "true")
    txt = re.sub(r'android:label="[^"]*"', 'android:label="%s"' % APP_NAME, txt)
    if "android.permission.MODIFY_AUDIO_SETTINGS" not in txt:
        root_end = txt.find(">")
        if root_end < 0:
            raise RuntimeError("Malformed AndroidManifest.xml")
        txt = (
            txt[:root_end + 1]
            + '\n    <uses-permission android:name="android.permission.MODIFY_AUDIO_SETTINGS" />'
            + txt[root_end + 1:]
        )
    write(manifest, txt)

    prop_path = os.path.join(MP, "local.properties")
    lines = read(prop_path).splitlines() if os.path.exists(prop_path) else []
    lines = [
        line for line in lines
        if not line.startswith(("app.name=", "application_id", "compression.level="))
    ]
    lines.extend(["app.name=" + APP_NAME, "compression.level=6"])
    write(prop_path, "\n".join(lines) + "\n")


def patch_strings():
    paths = sorted(glob.glob(os.path.join(MP, "**", "strings.xml"), recursive=True))
    if not paths:
        raise RuntimeError("No strings.xml files found")

    title_count = 0
    changed = 0

    def rewrite_value(match):
        nonlocal title_count
        opening, value, closing = match.groups()
        if re.search(r'\bname\s*=\s*["\']simplex_service_notification_title["\']', opening):
            title_count += 1
            value = NOTIFICATION_TITLE
        else:
            value = replace_brand(value)
        return opening + value + closing

    for path in paths:
        before = read(path)
        after = XML_VALUE_RE.sub(rewrite_value, before)
        if after != before:
            write(path, after)
            changed += 1

    if title_count == 0:
        raise RuntimeError("Foreground-service notification title resource was not found")
    print("[STRINGS] scanned=%d changed=%d notification_title_resources=%d" % (
        len(paths), changed, title_count
    ))


def kotlin_ui_paths():
    roots = [
        os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "views"),
        os.path.join(MP, "common", "src", "androidMain", "kotlin", "chat", "simplex", "common", "views"),
    ]
    paths = set()
    for root in roots:
        paths.update(glob.glob(os.path.join(root, "**", "*.kt"), recursive=True))

    app_file = os.path.join(
        MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "App.kt"
    )
    if os.path.isfile(app_file):
        paths.add(app_file)

    android_java = os.path.join(MP, "android", "src", "main", "java")
    for pattern in ("**/*Service.kt", "**/*Ntf*.kt", "**/*Notification*.kt"):
        paths.update(glob.glob(os.path.join(android_java, pattern), recursive=True))
    return sorted(paths)


def patch_kotlin_ui_strings():
    paths = kotlin_ui_paths()
    changed = 0

    def rewrite_literal(match):
        literal = match.group(0)
        if literal.startswith('"""'):
            return '"""' + replace_brand(literal[3:-3]) + '"""'
        return '"' + replace_brand(literal[1:-1]) + '"'

    for path in paths:
        before = read(path)
        after = KOTLIN_LITERAL_RE.sub(rewrite_literal, before)
        if after != before:
            write(path, after)
            changed += 1
    print("[KOTLIN] scanned=%d UI/notification files changed=%d" % (len(paths), changed))


def patch_about_logo():
    path = os.path.join(
        MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common",
        "views", "onboarding", "SimpleXInfo.kt",
    )
    txt = read(path)
    pattern = re.compile(r"@Composable\s+fun SimpleXLogo\(\)\s*\{[\s\S]*?^\}", re.M)
    replacement = '''@Composable
fun SimpleXLogo() {
  Text(
    text = "يمن شات",
    style = MaterialTheme.typography.h4,
    color = MaterialTheme.colors.primary,
    modifier = Modifier.padding(vertical = 10.dp)
  )
}'''
    txt, count = pattern.subn(replacement, txt, count=1)
    if not count:
        raise RuntimeError("SimpleXLogo composable could not be safely replaced")
    write(path, txt)


def patch_main_screen_footer():
    path = os.path.join(
        MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "App.kt"
    )
    txt = read(path)
    if DEV_CREDIT in txt:
        return

    state_anchor = "        val fullscreenGallery = remember { chatModel.fullscreenGalleryVisible }\n"
    if state_anchor not in txt:
        raise RuntimeError("AppScreen fullscreen media state anchor not found")
    txt = txt.replace(
        state_anchor,
        state_anchor
        + "        val activeCall = remember { chatModel.activeCall }.value\n"
        + "        val callViewVisible = remember { chatModel.showCallView }.value\n",
        1,
    )

    box_anchor = """          }) {
            MainScreen()
          }
        }
      }
"""
    box_replacement = """          }) {
            MainScreen()
          }
        }
        if (appPlatform.isAndroid && activeCall == null && !callViewVisible && !fullscreenGallery.value) {
          Text(
            text = "برمجة وتطوير: إسماعيل فورجي",
            modifier = Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 3.dp),
            color = MaterialTheme.colors.onBackground.copy(alpha = 0.52f),
            style = MaterialTheme.typography.caption
          )
        }
      }
"""
    if box_anchor not in txt:
        raise RuntimeError("AppScreen overlay footer insertion point not found")
    txt = txt.replace(box_anchor, box_replacement, 1)
    write(path, txt)


def patch_settings_promotions():
    path = os.path.join(
        MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common",
        "views", "usersettings", "SettingsView.kt",
    )
    txt = read(path)

    start = txt.find("    val (badgeLabel, badgeBenefits) = when (")
    end = txt.find("    SectionView(stringResource(MR.strings.advanced_settings))", start)
    if start >= 0 and end > start:
        txt = txt[:start] + txt[end:]
    elif start >= 0:
        raise RuntimeError("Settings badge promotion block boundaries not found")

    txt, n_fund = re.subn(
        r'\n    if \(crowdfundingAvailable\(\)\) \{[\s\S]*?\n    \}\n(?=    SectionBottomSpacer\(\))',
        "\n",
        txt,
        count=1,
    )

    txt, n_support = re.subn(
        r'\n    SectionView\(stringResource\(MR\.strings\.settings_section_title_support_project\)\) \{[\s\S]*?\n    \}',
        "",
        txt,
        count=1,
    )

    txt, n_contacts = re.subn(
        r'\n      if \(!chatModel\.desktopNoUserNoRemote\) \{[\s\S]*?\n      \}',
        "",
        txt,
        count=1,
    )

    # Keep simplexTeamUri/simplexNewsUri constants: other internal screens use them.
    # The promotional entries are removed from Settings/Help UI above, not these shared link constants.
    txt, n_helpers = re.subn(
        r'\n@Composable fun (?:ContributeItem|RateAppItem|StarOnGithubItem)\([^\n]*\) \{[\s\S]*?^\}',
        "",
        txt,
        count=0,
        flags=re.M,
    )
    write(path, txt)
    print("[SETTINGS] removed fundraising=%d support_sections=%d contact_promos=%d helper_functions=%d" % (
        n_fund, n_support, n_contacts, n_helpers
    ))


def patch_webrtc_and_hardware_aec():
    ts_path = os.path.join(ROOT, "packages", "simplex-chat-webrtc", "src", "call.ts")
    ts = read(ts_path)
    if "echoCancellation: true" not in ts:
        anchor = "      audio: mic,\n"
        replacement = """      audio: mic
        ? {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          }
        : false,
"""
        if anchor not in ts:
            raise RuntimeError("WebRTC callMediaConstraints audio property not found")
        ts = ts.replace(anchor, replacement, 1)
        write(ts_path, ts)

    kt_path = os.path.join(
        MP, "common", "src", "androidMain", "kotlin", "chat", "simplex", "common",
        "views", "call", "CallAudioDeviceManager.kt",
    )
    kt = read(kt_path)
    if "class ActiveCallHardwareAec" not in kt:
        kt = kt.replace(
            "import android.os.Build\n",
            "import android.os.Build\n"
            "import android.os.Handler\n"
            "import android.os.Looper\n"
            "import android.media.audiofx.AcousticEchoCanceler\n",
            1,
        )
        helper = '''
// Best-effort hardware AEC attachment to the active WebView/WebRTC AudioRecord session.
private class ActiveCallHardwareAec(private val audioManager: AudioManager) {
  private val handler = Handler(Looper.getMainLooper())
  private var running = false
  private var attempts = 0
  private var effect: AcousticEchoCanceler? = null

  private val attachEffect = object : Runnable {
    override fun run() {
      if (!running || effect != null) return
      val sessionId = runCatching {
        audioManager.activeRecordingConfigurations
          .firstOrNull { it.clientAudioSessionId > 0 }
          ?.clientAudioSessionId
      }.getOrNull()

      if (sessionId != null && AcousticEchoCanceler.isAvailable()) {
        try {
          val created = AcousticEchoCanceler.create(sessionId)
          if (created != null) {
            created.enabled = true
            effect = created
            Log.d(TAG, "Hardware AcousticEchoCanceler attached to call audio session")
          }
        } catch (e: Exception) {
          Log.d(TAG, "Hardware AEC already managed by WebRTC or unavailable: " + (e.message ?: "unknown"))
        }
        return
      }
      if (attempts++ < 40) handler.postDelayed(this, 250)
    }
  }

  fun start() {
    running = true
    attempts = 0
    handler.post(attachEffect)
  }

  fun stop() {
    running = false
    handler.removeCallbacks(attachEffect)
    effect?.let { runCatching { it.release() } }
    effect = null
  }
}

'''
        marker = "interface CallAudioDeviceManagerInterface {"
        if marker not in kt:
            raise RuntimeError("CallAudioDeviceManager interface marker not found")
        kt = kt.replace(marker, helper + marker, 1)

        am_line = "  private val am = androidAppContext.getSystemService(Context.AUDIO_SERVICE) as AudioManager\n"
        if kt.count(am_line) != 2:
            raise RuntimeError("Expected two Android AudioManager call implementations")
        kt = kt.replace(am_line, am_line + "  private val hardwareAec = ActiveCallHardwareAec(am)\n")

        mode_line = "    am.mode = AudioManager.MODE_IN_COMMUNICATION\n"
        if kt.count(mode_line) != 2:
            raise RuntimeError("MODE_IN_COMMUNICATION missing from one call audio manager")
        kt = kt.replace(mode_line, mode_line + "    hardwareAec.start()\n")

        kt = kt.replace(
            "  override fun stop() {\n    try {\n",
            "  override fun stop() {\n    hardwareAec.stop()\n    try {\n",
            1,
        )
        kt = kt.replace(
            "  override fun stop() {\n    am.unregisterAudioDeviceCallback(audioCallback)\n",
            "  override fun stop() {\n    hardwareAec.stop()\n    am.unregisterAudioDeviceCallback(audioCallback)\n",
            1,
        )
        if kt.count("hardwareAec.start()") != 2 or kt.count("hardwareAec.stop()") != 2:
            raise RuntimeError("Hardware AEC lifecycle wiring incomplete")
        write(kt_path, kt)

    required = ("echoCancellation: true", "noiseSuppression: true", "autoGainControl: true")
    if not all(item in read(ts_path) for item in required):
        raise RuntimeError("WebRTC audio-processing constraints are incomplete")
    if read(kt_path).count("AudioManager.MODE_IN_COMMUNICATION") != 2:
        raise RuntimeError("Android communication mode is not set for both API paths")
    print("[AUDIO] WebRTC EC/NS/AGC constraints and hardware AEC lifecycle enabled")


def patch_icons():
    src = os.path.join(ROOT, "yemenchat_kit", "yemenchat_icon.png")
    if not os.path.isfile(src):
        print("[WARN] YemenChat icon missing; existing launcher icon retained")
        return
    image = Image.open(src).convert("RGBA")
    res = os.path.join(MP, "android", "src", "main", "res")
    sizes = {
        "mipmap-mdpi": 48,
        "mipmap-hdpi": 72,
        "mipmap-xhdpi": 96,
        "mipmap-xxhdpi": 144,
        "mipmap-xxxhdpi": 192,
    }
    for folder, size in sizes.items():
        directory = os.path.join(res, folder)
        if not os.path.isdir(directory):
            continue
        square = image.resize((size, size), Image.Resampling.LANCZOS)
        round_image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        round_image.paste(square, (0, 0), mask)
        for name in os.listdir(directory):
            if name.endswith((".png", ".webp")):
                (round_image if "round" in name else square).save(os.path.join(directory, name))


def verify_source_strings():
    xml_paths = glob.glob(os.path.join(MP, "**", "strings.xml"), recursive=True)
    xml_hits = []
    for path in xml_paths:
        for match in XML_VALUE_RE.finditer(read(path)):
            value = match.group(2)
            if replace_brand(value) != value:
                xml_hits.append(path)

    kotlin_hits = []
    paths = kotlin_ui_paths()
    for path in paths:
        for match in KOTLIN_LITERAL_RE.finditer(read(path)):
            literal = match.group(0)
            inner = literal[3:-3] if literal.startswith('"""') else literal[1:-1]
            if replace_brand(inner) != inner:
                kotlin_hits.append(path)

    if xml_hits or kotlin_hits:
        remaining = "\n".join(sorted(set(xml_hits + kotlin_hits))[:30])
        raise RuntimeError("Visible SimpleX text remains in XML/Kotlin source:\n" + remaining)
    print("[VERIFY] source branding clean: %d string resources and %d Kotlin UI files" % (
        len(xml_paths), len(paths)
    ))


if __name__ == "__main__":
    patch_gradle()
    patch_manifest_and_properties()
    patch_strings()
    patch_kotlin_ui_strings()
    patch_about_logo()
    patch_main_screen_footer()
    patch_settings_promotions()
    patch_webrtc_and_hardware_aec()
    patch_icons()
    verify_source_strings()
    print("[DONE] YemenChat v1.1 patch complete:", APP_ID, DEV_CREDIT)
