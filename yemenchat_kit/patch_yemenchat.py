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

    # Remove the separate 32-bit artifact mapping too; ABI filters alone do not
    # clean this downstream APK-copy map in upstream Gradle.
    txt, n_arm_map = re.subn(
        r',\s*"armeabi-v7a"\s+to\s*"[^"]+"',
        "",
        txt,
        count=1,
    )
    if n_arm_map != 1:
        raise RuntimeError("Expected the armeabi-v7a release artifact map entry exactly once")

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
    lines.extend(["app.name=" + APP_NAME, "compression.level=9"])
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



# YemenChat v1.2 strict UI and locale corrections. These functions deliberately fail
# the build when a required upstream source anchor changes instead of silently skipping it.
def patch_remove_old_footer_v12():
    path = os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "App.kt")
    txt = read(path)
    pattern = re.compile(
        r'(?m)^[ \t]*if\s*\([^\n]*\)\s*\{\s*\n'
        r'[ \t]*Text\(\s*\n'
        r'[ \t]*text\s*=\s*"' + re.escape(DEV_CREDIT) + r'",[\s\S]*?\n'
        r'[ \t]*\)\s*\n[ \t]*\}'
    )
    txt, removed = pattern.subn("", txt)
    if DEV_CREDIT in txt:
        raise RuntimeError("Developer credit remains in App.kt; refusing the Bottom AppBar overlay")
    if removed:
        write(path, txt)
    print("[v1.2] removed legacy Bottom AppBar footer blocks:", removed)


def _add_credit_before_bottom_spacer(txt, signature, label):
    start = txt.find(signature)
    if start < 0:
        raise RuntimeError("Missing " + label + " composable")
    end = txt.find("SectionBottomSpacer()", start)
    if end < 0:
        raise RuntimeError("Missing scrollable bottom spacer in " + label)
    if DEV_CREDIT not in txt[start:end]:
        txt = txt[:end] + 'SectionTextFooter("' + DEV_CREDIT + '")\n    ' + txt[end:]
    return txt


def patch_settings_help_v12():
    path = os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "views", "usersettings", "SettingsView.kt")
    txt = read(path)

    network = re.compile(
        r'^\s*SettingsActionItem\(painterResource\(MR\.images\.ic_wifi_tethering\),\s*'
        r'stringResource\(MR\.strings\.network_and_servers\),\s*'
        r'showCustomModal\s*\{\s*_,\s*close\s*->\s*NetworkAndServersView\(close\)\s*\},\s*disabled\s*=\s*stopped\)\s*\n',
        re.M
    )
    txt, n_network = network.subn("", txt, count=1)
    if n_network != 1:
        raise RuntimeError("Expected exactly one Network & Servers settings item; found " + str(n_network))

    # Remove the complete Help/Support contact panel, including chat@simplex.chat.
    help_start = txt.find("fun HelpAndSupportView(")
    if help_start < 0:
        raise RuntimeError("HelpAndSupportView not found")
    contact = re.compile(
        r'\n    SectionDividerSpaced\(\)\n\n'
        r'    SectionView\(stringResource\(MR\.strings\.settings_section_title_contact\)\) \{[\s\S]*?\n    \}'
    )
    before = txt[:help_start]
    help_region = txt[help_start:]
    help_region, n_contact = contact.subn("", help_region, count=1)
    if n_contact != 1:
        raise RuntimeError("Could not remove the Help/Support contact panel")
    help_region = re.sub(r'\n    SectionDividerSpaced\(\)\n(?=    SectionBottomSpacer\(\))', "\n", help_region, count=1)
    txt = before + help_region

    help_end = txt.find("@Composable\nexpect fun AdvancedSettingsAppSection", help_start)
    if help_end < 0:
        raise RuntimeError("Could not isolate HelpAndSupportView for verification")
    help_region = txt[help_start:help_end]
    if any(term in help_region for term in ("chat@simplex.chat", "simplexNewsUri", "simplexTeamUri", "settings_section_title_contact", "settings_section_title_support_project")):
        raise RuntimeError("An upstream email/contact/promotion remains in HelpAndSupportView")

    txt = _add_credit_before_bottom_spacer(txt, "fun SettingsLayout(", "SettingsLayout")
    txt = _add_credit_before_bottom_spacer(txt, "fun HelpAndSupportView(", "HelpAndSupportView")

    txt = re.sub(r'^import .*NetworkAndServersView.*\n', "", txt, flags=re.M)
    write(path, txt)
    print("[v1.2] hid Network & Servers; removed Help email/promotions; added credits only to Settings and Help")


def patch_version_v12():
    path = os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "views", "usersettings", "VersionInfoView.kt")
    txt = read(path)
    mq = re.compile(
        r'\n          val simplexmqCommit = if \(info\.simplexmqCommit\.length >= 7\) '
        r'info\.simplexmqCommit\.substring\(startIndex = 0, endIndex = 7\) else info\.simplexmqCommit\n'
        r'          Text\(String\.format\(stringResource\(MR\.strings\.core_simplexmq_version\), '
        r'info\.simplexmqVersion, simplexmqCommit\)\)'
    )
    txt, n_mq = mq.subn("", txt, count=1)
    if n_mq != 1:
        raise RuntimeError("Could not remove the simplexmq version line")
    dev = re.compile(
        r'    SectionDividerSpaced\(\)\n\n'
        r'    AdvancedSettingsAppSection\(showSettingsModal, withAuth\)\n'
    )
    txt, n_dev = dev.subn("", txt, count=1)
    if n_dev != 1:
        raise RuntimeError("Could not remove the Developer tools section from VersionInfoView")
    if "simplexmqCommit" in txt or "core_simplexmq_version" in txt or "AdvancedSettingsAppSection(" in txt:
        raise RuntimeError("VersionInfoView still exposes simplexmq or Developer tools")
    write(path, txt)
    print("[v1.2] removed simplexmq and Developer tools from App Version")


def patch_chatlist_banner_v12():
    path = os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "views", "chatlist", "ChatListView.kt")
    txt = read(path)
    banner = re.compile(
        r'\n    \} else if \(chatModel\.bannerSlotFree\(ChatListBanner\.GetStake\)[\s\S]*?\n'
        r'    \}\n(?=    itemsIndexed\(chats)'
    )
    txt, n = banner.subn("\n    }\n", txt, count=1)
    if n != 1:
        raise RuntimeError("Could not remove the Wefunder/GetStake banner branch from ChatListView")
    for line in (
        "  val getStakeBannerTapped = remember { appPrefs.getStakeBannerTapped.state }\n",
        "  val getStakeBannerDismissed = remember { appPrefs.getStakeBannerDismissed.state }\n",
        "  val crowdfunding = crowdfundingAvailable()\n",
    ):
        txt = txt.replace(line, "", 1)
    txt = re.sub(r'^import .*crowdfundingAvailable.*\n', "", txt, flags=re.M)
    if any(term in txt for term in ("GetStakeBanner(", "bannerSlotFree(ChatListBanner.GetStake)", "crowdfundingAvailable()")):
        raise RuntimeError("A GetStake/Wefunder banner call remains in ChatListView")
    write(path, txt)

    # Suppress the shared banner composable as a second guard for any future call site.
    stake_path = os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "views", "chatlist", "GetStakeBanner.kt")
    stake = read(stake_path)
    body = re.compile(r'(@Composable\s*\nfun GetStakeBanner\([^\n]*\)\s*\{\n)[\s\S]*?^\}', re.M)
    stake, n = body.subn(r'\1  // Hidden in YemenChat v1.2: no crowdfunding banner.\n}', stake, count=1)
    if n != 1 or "invest_banner_title" in stake or "invest_banner_subtitle" in stake:
        raise RuntimeError("Could not fully suppress the Wefunder banner composable")
    write(stake_path, stake)
    print("[v1.2] removed Wefunder banner rendering and call site")


def patch_service_channel_v12():
    path = os.path.join(MP, "android", "src", "main", "java", "chat", "simplex", "app", "SimplexService.kt")
    txt = read(path)
    pattern = re.compile(r'const val NOTIFICATION_CHANNEL_NAME\s*=\s*"[^"]+"')
    txt, n = pattern.subn('const val NOTIFICATION_CHANNEL_NAME = "خدمة يمن شات"', txt, count=1)
    if n != 1:
        raise RuntimeError("Could not set the foreground service notification channel name")
    write(path, txt)
    print("[v1.2] foreground service channel title set to خدمة يمن شات")


def prune_non_ar_en_locales_v12():
    root = os.path.join(MP, "common", "src", "commonMain", "moko-resources")
    # Upstream common/build.gradle.kts explicitly requires lv/strings.xml as a build-time check input.
    # It is retained in source only; Android resourceConfigurations below packages ar/en only.
    keep = {"base", "ar", "en", "lv"}
    if not os.path.isdir(root):
        raise RuntimeError("Moko resources folder not found")
    removed = []
    for name in os.listdir(root):
        folder = os.path.join(root, name)
        if os.path.isdir(folder) and os.path.isfile(os.path.join(folder, "strings.xml")) and name not in keep:
            import shutil
            shutil.rmtree(folder)
            removed.append(name)
    remaining = sorted(name for name in os.listdir(root)
                       if os.path.isfile(os.path.join(root, name, "strings.xml")))
    if not os.path.isfile(os.path.join(root, "base", "strings.xml")) or not os.path.isfile(os.path.join(root, "ar", "strings.xml")):
        raise RuntimeError("English base and Arabic locale resources must remain")
    if set(remaining) - keep:
        raise RuntimeError("Non-Arabic/English translations remain: " + repr(remaining))
    print("[v1.2] retained English base + Arabic (+ upstream lv validation file excluded from APK); removed locales:", len(removed))


def verify_yemenchat_v12():
    settings_path = os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "views", "usersettings", "SettingsView.kt")
    settings = read(settings_path)
    app = read(os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "App.kt"))
    help_start = settings.find("fun HelpAndSupportView(")
    help_end = settings.find("@Composable\nexpect fun AdvancedSettingsAppSection", help_start)
    help = settings[help_start:help_end]
    version = read(os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "views", "usersettings", "VersionInfoView.kt"))
    chat = read(os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "views", "chatlist", "ChatListView.kt"))
    stake = read(os.path.join(MP, "common", "src", "commonMain", "kotlin", "chat", "simplex", "common", "views", "chatlist", "GetStakeBanner.kt"))
    service = read(os.path.join(MP, "android", "src", "main", "java", "chat", "simplex", "app", "SimplexService.kt"))
    gradle = read(os.path.join(MP, "android", "build.gradle.kts"))
    if "NetworkAndServersView" in settings or "network_and_servers" in settings:
        raise RuntimeError("Network & Servers remains visible in Settings")
    if settings.count(DEV_CREDIT) != 2 or DEV_CREDIT in app:
        raise RuntimeError("Developer credit must be in Settings and Help only, never App.kt")
    if any(x in help for x in ("chat@simplex.chat", "simplexNewsUri", "simplexTeamUri", "settings_section_title_contact")):
        raise RuntimeError("Help/Support contains an upstream email or promo")
    if any(x in version for x in ("simplexmqCommit", "core_simplexmq_version", "AdvancedSettingsAppSection(")):
        raise RuntimeError("App Version still exposes simplexmq or Developer tools")
    if any(x in chat for x in ("GetStakeBanner(", "bannerSlotFree(ChatListBanner.GetStake)", "crowdfundingAvailable()")):
        raise RuntimeError("Wefunder banner call remains in chat UI")
    if "invest_banner_title" in stake or "invest_banner_subtitle" in stake:
        raise RuntimeError("Wefunder banner composable still includes promotional content")
    if 'NOTIFICATION_CHANNEL_NAME = "خدمة يمن شات"' not in service:
        raise RuntimeError("Foreground service channel is not named خدمة يمن شات")
    if 'resourceConfigurations += listOf("ar", "en")' not in gradle and 'resourceConfigurations += listOf("en", "ar")' not in gradle:
        raise RuntimeError("Android locale configuration is not ar/en only")
    if "armeabi-v7a" in gradle or "x86_64" in gradle or "x86" in gradle:
        raise RuntimeError("A non-arm64 ABI remains in Gradle")
    if "jniLibs.useLegacyPackaging = true" not in gradle:
        raise RuntimeError("Native .so compression is not enabled")
    locales = os.path.join(MP, "common", "src", "commonMain", "moko-resources")
    remain = [x for x in os.listdir(locales) if os.path.isfile(os.path.join(locales, x, "strings.xml"))]
    if set(remain) - {"base", "ar", "en", "lv"}:
        raise RuntimeError("Unexpected language source resources remain: " + repr(remain))
    print("[VERIFY] YemenChat v1.2: footer, Wefunder, settings, Help, Version, notification, locales, ABI and compression all checked")



if __name__ == "__main__":
    patch_gradle()
    patch_manifest_and_properties()
    patch_strings()
    patch_kotlin_ui_strings()
    patch_about_logo()
    patch_remove_old_footer_v12()
    patch_settings_promotions()
    patch_settings_help_v12()
    patch_version_v12()
    patch_chatlist_banner_v12()
    patch_service_channel_v12()
    prune_non_ar_en_locales_v12()
    patch_webrtc_and_hardware_aec()
    patch_icons()
    verify_source_strings()
    verify_yemenchat_v12()
    print("[DONE] YemenChat v1.2 patch complete:", APP_ID, DEV_CREDIT)
