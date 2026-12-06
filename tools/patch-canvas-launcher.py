#!/usr/bin/env python3
"""Patch a checked-out Canvas source tree for the Skyline launcher server."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANVAS = Path(__import__('sys').argv[1] if len(__import__('sys').argv) > 1 else '/tmp/canvas')

build_config = CANVAS / 'app/src/main/java/com/tgc/sky/BuildConfig.java'
web_login = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/auth/WebLogin.java'
twitch = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/auth/Twitch.java'
main_activity = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/MainActivity.java'
manager_activity = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/elfmod/ModManagerActivity.java'
manifest = CANVAS / 'app/src/main/AndroidManifest.xml'
strings_xml = CANVAS / 'app/src/main/res/values/strings.xml'
launcher_activity_source = ROOT / 'tools/CanvasLauncherLoginActivity.java'
launcher_activity_target = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/LauncherLoginActivity.java'
skyline_home_source = ROOT / 'tools/SkylineHomeActivity.java'
skyline_home_target = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/SkylineHomeActivity.java'
twitch_source = ROOT / 'tools/CanvasTwitchAccount.java'
bridge_source = ROOT / 'tools/CanvasLauncherBridge.java'
bridge_target = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/LauncherBridge.java'
system_accounts = CANVAS / 'app/src/main/java/com/tgc/sky/SystemAccounts_android.java'
canvas_gradle = CANVAS / 'app/build.gradle'

text = build_config.read_text()
text, count = text.replace(
    'public static String SKY_SERVER_HOSTNAME = "live.radiance.thatgamecompany.com";',
    'public static String SKY_SERVER_HOSTNAME = "yuhanghome.icu";',
), 1
assert count == 1
build_config.write_text(text)

text = web_login.read_text()
text, count = text.replace(
    'String.format("https://%s/account/auth/oauth_signin?type=%s&token=%s", host, webLoginType, token)',
    'String.format("https://%s/launcher/oauth_signin?type=%s&token=%s", host, webLoginType, token)',
), 1
assert count == 1
text, count = text.replace(
    'String.format("https://%s/account/auth/oauth_redirect", host)',
    'String.format("https://%s/launcher/oauth_redirect", host)',
), 1
assert count == 1
text, count = text.replace(
    'urlWithoutQuery.endsWith("/account/auth/oauth_redirect") || urlWithoutQuery.endsWith("/account/auth/oauth_redirect/") || urlWithoutQuery.equalsIgnoreCase(redirectUrl) || url.startsWith(redirectUrl + "?") || url.equals(redirectUrl)',
    'urlWithoutQuery.endsWith("/launcher/oauth_redirect") || urlWithoutQuery.endsWith("/launcher/oauth_redirect/") || urlWithoutQuery.equalsIgnoreCase(redirectUrl) || url.startsWith(redirectUrl + "?") || url.equals(redirectUrl)',
), 1
assert count == 1
web_login.write_text(text)

twitch.write_text(twitch_source.read_text())

main = main_activity.read_text()
package_line = '        SKY_PACKAGE_NAME = sharedPreferences.getString("sky_package_name", "com.tgc.sky.android");'
package_replacement = '''        SKY_PACKAGE_NAME = getSharedPreferences("launcher_auth", Context.MODE_PRIVATE)\n                .getString("package_name", sharedPreferences.getString("sky_package_name", "com.tgc.sky.android"));'''
assert package_line in main
main = main.replace(package_line, package_replacement, 1)

needle = '''    @Override\n    protected void onCreate(Bundle savedInstanceState) {\n'''
replacement = '''    private static final int LAUNCHER_LOGIN_REQUEST = 7311;\n\n    @Override\n    protected void onCreate(Bundle savedInstanceState) {\n'''
assert needle in main
main = main.replace(needle, replacement, 1)
needle = '''        try {\n            GameRuntime.initialize(this::initializeGame);\n            startActivity(new Intent(this, GameActivity.class));\n'''
replacement = '''        try {\n            if (!hasLauncherToken()) {\n                startActivityForResult(new Intent(this, LauncherLoginActivity.class), LAUNCHER_LOGIN_REQUEST);\n                return;\n            }\n            verifyLauncherToken();\n'''
assert needle in main
main = main.replace(needle, replacement, 1)
needle = '''    @Override\n    protected void onActivityResult(int requestCode, int resultCode, Intent data) {\n        super.onActivityResult(requestCode, resultCode, data);\n    }'''
replacement = '''    @Override\n    protected void onActivityResult(int requestCode, int resultCode, Intent data) {\n        super.onActivityResult(requestCode, resultCode, data);\n        if (requestCode == LAUNCHER_LOGIN_REQUEST && resultCode == RESULT_OK) recreate();\n    }'''
assert needle in main
main = main.replace(needle, replacement, 1)
needle = '''        } catch (PackageManager.NameNotFoundException e) {\n            alertDialog(getString(R.string.sky_not_installed));\n        } catch (Throwable e) {\n            alertDialog(e);\n        }'''
replacement = '''        } catch (Throwable e) {\n            alertDialog(e);\n        }'''
assert needle in main
main = main.replace(needle, replacement, 1)
helper = '''\n    private boolean hasLauncherToken() {\n        String token = getSharedPreferences("launcher_auth", Context.MODE_PRIVATE).getString("token", "");\n        long expiresAt = getSharedPreferences("launcher_auth", Context.MODE_PRIVATE).getLong("expires_at", 0L);\n        return !token.isEmpty() && (expiresAt <= 0L || expiresAt * 1000L > System.currentTimeMillis());\n    }\n\n    private void verifyLauncherToken() {\n        new Thread(() -> {\n            try {\n                String server = getSharedPreferences("launcher_auth", Context.MODE_PRIVATE).getString("server", "yuhanghome.icu");\n                String token = getSharedPreferences("launcher_auth", Context.MODE_PRIVATE).getString("token", "");\n                if (!LauncherLoginActivity.checkToken(server, token)) throw new Exception("会话无效");\n                runOnUiThread(() -> {\n                    try {\n                        GameRuntime.initialize(this::initializeGame);\n                        startActivity(new Intent(this, GameActivity.class));\n                    } catch (Throwable error) {\n                        alertDialog(error);\n                    }\n                });\n            } catch (Exception error) {\n                getSharedPreferences("launcher_auth", Context.MODE_PRIVATE).edit().clear().apply();\n                runOnUiThread(() -> {\n                    Toast.makeText(this, "启动器会话已失效，请重新登录", Toast.LENGTH_LONG).show();\n                    startActivityForResult(new Intent(this, LauncherLoginActivity.class), LAUNCHER_LOGIN_REQUEST);\n                });\n            }\n        }).start();\n    }\n\n'''
main = main.replace('    private void initializeGame() throws Exception {', helper + '    private void initializeGame() throws Exception {', 1)
server_block = '''        if (sharedPreferences.getBoolean("custom_server", false)) {\n            String customHost = sharedPreferences.getString("server_host", ServerManager.getDefaultHost());\n            if (customHost != null) {\n                customHost = ServerManager.sanitizeHost(customHost);\n                if (!customHost.isEmpty()) {\n                    BuildConfig.SKY_SERVER_HOSTNAME = customHost;\n                    Log.i("MainActivity", "Custom server hostname configured: " + BuildConfig.SKY_SERVER_HOSTNAME);\n                } else {\n                    Log.w("MainActivity", "Custom server is enabled but server_host is empty");\n                }\n            }\n            MainActivity.customServer(BuildConfig.SKY_SERVER_HOSTNAME);\n        }'''
server_replacement = '''        BuildConfig.SKY_SERVER_HOSTNAME = "yuhanghome.icu";\n        MainActivity.customServer(BuildConfig.SKY_SERVER_HOSTNAME);\n        Log.i("MainActivity", "Skyline launcher server forced: " + BuildConfig.SKY_SERVER_HOSTNAME);'''
assert server_block in main
main = main.replace(server_block, server_replacement, 1)
main = main.replace('    private static final int LAUNCHER_LOGIN_REQUEST = 7311;\n\n', '    private static final int LAUNCHER_LOGIN_REQUEST = 7311;\n\n', 1)
main_activity.write_text(main)

accounts = system_accounts.read_text()
helper = """    private boolean submitLauncherAccount() {
        if (!git.artdeell.skymodloader.LauncherBridge.hasToken()) return false;
        UpdateClientInfo(git.artdeell.skymodloader.LauncherBridge.clientInfo());
        return true;
    }

"""
marker = "    public void InitializeCredentials(int i) {\n"
assert marker in accounts
accounts = accounts.replace(marker, helper + marker, 1)
for sig in ("    public void InitializeCredentials(int i) {\n        if (i < 0 || i >= SystemAccountType.values().length) return;\n",
            "    public void SignIn(int i) {\n        if (i < 0 || i >= SystemAccountType.values().length) return;\n",
            "    public void RefreshCredentials(int i) {\n        if (i < 0 || i >= SystemAccountType.values().length) return;\n"):
    assert sig in accounts, sig
    accounts = accounts.replace(sig, sig + "        if (submitLauncherAccount()) return;\n", 1)
system_accounts.write_text(accounts)
bridge_target.write_text(bridge_source.read_text())

manager = manager_activity.read_text()
manager = manager.replace('        setContentView(R.layout.mod_manager);\n', '        setContentView(R.layout.mod_manager);\n        ensureLauncherLogin();\n', 1)
manager_marker = '    private void initializeInstanceManager() {\n'
manager_helper = '''    private boolean hasLauncherToken() {\n        String token = getSharedPreferences("launcher_auth", Context.MODE_PRIVATE).getString("token", "");\n        long expiresAt = getSharedPreferences("launcher_auth", Context.MODE_PRIVATE).getLong("expires_at", 0L);\n        return !token.isEmpty() && (expiresAt <= 0L || expiresAt * 1000L > System.currentTimeMillis());\n    }\n\n    private void ensureLauncherLogin() {\n        if (!hasLauncherToken()) {\n            startActivity(new Intent(this, git.artdeell.skymodloader.LauncherLoginActivity.class));\n        }\n    }\n\n'''
assert manager_marker in manager
manager = manager.replace(manager_marker, manager_helper + manager_marker, 1)
manager_activity.write_text(manager)

strings = strings_xml.read_text()
replacements = {
    '<string name="app_name" translatable="false">Canvas</string>': '<string name="app_name" translatable="false">SkyLine 启动器</string>',
    '<string name="mod_manager">Mod Manager</string>': '<string name="mod_manager">SkyLine 启动台</string>',
    '<string name="play">PLAY</string>': '<string name="play">启动游戏</string>',
    '<string name="mods">MODS</string>': '<string name="mods">高级功能</string>',
    '<string name="launch_google_play">GOOGLE PLAY STORE | GLOBAL VERSION\\nPLAY</string>': '<string name="launch_google_play">SkyLine 客户端\\n启动游戏</string>',
    '<string name="launch_huawei">APP GALLERY | HUAWEI VERSION\\nPLAY</string>': '<string name="launch_huawei">华为客户端\\n启动游戏</string>',
}
for old, new in replacements.items():
    if old in strings: strings = strings.replace(old, new, 1)
strings_xml.write_text(strings)

manifest_text = manifest.read_text()
needle = '''        <activity\n            android:name=".ModManagerActivity"'''
if needle not in manifest_text:
    needle = '''        <activity\n            android:name=".elfmod.ModManagerActivity"'''
assert needle in manifest_text
manifest_text = manifest_text.replace(needle, '''        <activity\n            android:name=".LauncherLoginActivity"\n            android:exported="false"\n            android:screenOrientation="portrait" />\n\n''' + needle, 1)

manager_block = '''        <activity\n            android:name=".elfmod.ModManagerActivity"\n            android:exported="true"\n            android:label="@string/app_name"\n            android:screenOrientation="portrait"\n            android:resizeableActivity="true"\n            android:theme="@style/AppTheme">\n            <intent-filter>\n                <action android:name="android.intent.action.MAIN" />\n                <category android:name="android.intent.category.LAUNCHER" />\n            </intent-filter>\n        </activity>'''
manager_replacement = '''        <activity\n            android:name=".SkylineHomeActivity"\n            android:exported="true"\n            android:label="@string/app_name"\n            android:screenOrientation="portrait"\n            android:theme="@style/AppTheme">\n            <intent-filter>\n                <action android:name="android.intent.action.MAIN" />\n                <category android:name="android.intent.category.LAUNCHER" />\n            </intent-filter>\n        </activity>\n\n        <activity\n            android:name=".elfmod.ModManagerActivity"\n            android:exported="false"\n            android:label="@string/app_name"\n            android:screenOrientation="portrait"\n            android:resizeableActivity="true"\n            android:theme="@style/AppTheme" />'''
assert manager_block in manifest_text
manifest_text = manifest_text.replace(manager_block, manager_replacement, 1)
manifest.write_text(manifest_text)

launcher_activity_target.write_text(launcher_activity_source.read_text())
skyline_home_target.write_text(skyline_home_source.read_text())

gradle_text = canvas_gradle.read_text()
if "androidx.databinding:databinding-runtime" not in gradle_text:
    marker = "    implementation 'androidx.constraintlayout:constraintlayout:2.1.4'\n"
    assert marker in gradle_text
    gradle_text = gradle_text.replace(marker, marker + "    implementation 'androidx.databinding:databinding-runtime:8.5.2'\n", 1)
    canvas_gradle.write_text(gradle_text)

print('patched Canvas launcher pre-authentication and token injection')
