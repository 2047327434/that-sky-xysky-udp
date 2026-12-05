#!/usr/bin/env python3
"""Patch a checked-out Canvas source tree for the Skyline launcher server."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANVAS = Path(__import__('sys').argv[1] if len(__import__('sys').argv) > 1 else '/tmp/canvas')

build_config = CANVAS / 'app/src/main/java/com/tgc/sky/BuildConfig.java'
web_login = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/auth/WebLogin.java'
twitch = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/auth/Twitch.java'
main_activity = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/MainActivity.java'
manifest = CANVAS / 'app/src/main/AndroidManifest.xml'
launcher_activity_source = ROOT / 'tools/CanvasLauncherLoginActivity.java'
launcher_activity_target = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/LauncherLoginActivity.java'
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

twitch.write_text('''package git.artdeell.skymodloader.auth;\n\nimport android.content.Context;\nimport android.content.SharedPreferences;\n\nimport com.tgc.sky.accounts.SystemAccountType;\n\npublic class Twitch extends WebLogin {\n    private static final String PREFS = "launcher_auth";\n\n    public Twitch() {\n        super("Launcher", loadToken(), SystemAccountType.kSystemAccountType_Twitch);\n    }\n\n    @Override\n    public void SignOut() {\n        try {\n            Context context = git.artdeell.skymodloader.SMLApplication.deez();\n            if (context != null) context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().clear().apply();\n        } catch (Throwable ignored) {}\n        super.SignOut();\n    }\n\n    private static String loadToken() {\n        try {\n            Context context = git.artdeell.skymodloader.SMLApplication.deez();\n            if (context == null) return "";\n            SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);\n            return prefs.getString("token", "");\n        } catch (Throwable ignored) {\n            return "";\n        }\n    }\n}\n''')

main = main_activity.read_text()
package_line = '        SKY_PACKAGE_NAME = sharedPreferences.getString("sky_package_name", "com.tgc.sky.android");'
package_replacement = '''        SKY_PACKAGE_NAME = sharedPreferences.getSharedPreferences("launcher_auth", Context.MODE_PRIVATE)\n                .getString("package_name", sharedPreferences.getString("sky_package_name", "com.tgc.sky.android"));'''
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
main_activity.write_text(main)

manifest_text = manifest.read_text()
needle = '''        <activity\n            android:name=".ModManagerActivity"'''
if needle not in manifest_text:
    needle = '''        <activity\n            android:name=".elfmod.ModManagerActivity"'''
assert needle in manifest_text
manifest_text = manifest_text.replace(needle, '''        <activity\n            android:name=".LauncherLoginActivity"\n            android:exported="false"\n            android:screenOrientation="portrait" />\n\n''' + needle, 1)
manifest.write_text(manifest_text)

launcher_activity_target.write_text(launcher_activity_source.read_text())

gradle_text = canvas_gradle.read_text()
if "androidx.databinding:databinding-runtime" not in gradle_text:
    marker = "    implementation 'androidx.constraintlayout:constraintlayout:2.1.4'\n"
    assert marker in gradle_text
    gradle_text = gradle_text.replace(marker, marker + "    implementation 'androidx.databinding:databinding-runtime:8.5.2'\n", 1)
    canvas_gradle.write_text(gradle_text)

print('patched Canvas launcher pre-authentication and token injection')
