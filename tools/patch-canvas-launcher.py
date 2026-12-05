#!/usr/bin/env python3
"""Patch a checked-out Canvas source tree for the Skyline launcher server."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANVAS = Path(__import__('sys').argv[1] if len(__import__('sys').argv) > 1 else '/tmp/canvas')

build_config = CANVAS / 'app/src/main/java/com/tgc/sky/BuildConfig.java'
web_login = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/auth/WebLogin.java'
twitch = CANVAS / 'app/src/main/java/git/artdeell/skymodloader/auth/Twitch.java'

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

twitch.write_text('''package git.artdeell.skymodloader.auth;\n\nimport com.tgc.sky.accounts.SystemAccountType;\n\npublic class Twitch extends WebLogin {\n    public Twitch() {\n        super("Launcher", SystemAccountType.kSystemAccountType_Twitch);\n    }\n}\n''')

print('patched Canvas for yuhanghome.icu launcher OAuth and Twitch transport type')
