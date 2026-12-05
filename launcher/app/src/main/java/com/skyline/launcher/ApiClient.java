package com.skyline.launcher;

import org.json.JSONException;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Talks to the Skyline admin launcher endpoints. */
public final class ApiClient {

    public static final class ApiException extends Exception {
        public ApiException(String message) {
            super(message);
        }
    }

    private static final Pattern NONCE = Pattern.compile("name=\"nonce\" value=\"([^\"]+)\"");

    private ApiClient() {
    }

    public static Account login(String server, String username, String password)
            throws IOException, ApiException {
        String host = normalizeHost(server);
        if (host.isEmpty()) throw new ApiException("服务器地址不能为空");
        if (username.isEmpty() || password.isEmpty()) throw new ApiException("账号和密码不能为空");

        String device = UUID.randomUUID().toString();
        String page = request(host + "/launcher/oauth_signin?type=Launcher&token=" + encode(device), null);
        Matcher matcher = NONCE.matcher(page);
        if (!matcher.find()) throw new ApiException("登录页缺少 nonce，请确认服务器地址正确");

        String body = "nonce=" + encode(matcher.group(1))
                + "&device=" + encode(device)
                + "&username=" + encode(username)
                + "&password=" + encode(password);
        String payload = request(host + "/launcher/oauth_signin", body);

        try {
            JSONObject json = new JSONObject(payload);
            if (json.has("error")) throw new ApiException(json.getString("error"));
            if (!json.has("id") || json.getString("id").isEmpty()) {
                throw new ApiException("登录响应缺少 id");
            }
            Account account = new Account();
            account.server = host;
            account.username = username;
            account.userId = json.getString("id");
            account.alias = json.optString("alias", "");
            account.token = json.has("token") ? json.getString("token") : json.optString("signature", "");
            account.expiresAt = json.optLong("expires_at", 0L);
            return account;
        } catch (JSONException error) {
            throw new ApiException("登录响应不是有效 JSON");
        }
    }

    private static String normalizeHost(String server) {
        String host = server == null ? "" : server.trim();
        host = host.replaceFirst("^https?://", "");
        host = host.replaceAll("/.*$", "");
        return host;
    }

    private static String encode(String value) {
        try {
            return URLEncoder.encode(value, StandardCharsets.UTF_8.name());
        } catch (Exception error) {
            return value;
        }
    }

    private static String request(String url, String body) throws IOException, ApiException {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setConnectTimeout(10000);
        connection.setReadTimeout(20000);
        connection.setInstanceFollowRedirects(true);
        connection.setRequestProperty("User-Agent", "SkylineLauncher/1.0");
        if (body == null) {
            connection.setRequestMethod("GET");
        } else {
            connection.setRequestMethod("POST");
            connection.setDoOutput(true);
            connection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
            try (OutputStream output = connection.getOutputStream()) {
                output.write(body.getBytes(StandardCharsets.UTF_8));
            }
        }
        int code = connection.getResponseCode();
        InputStream stream = code >= 200 && code < 300 ? connection.getInputStream() : connection.getErrorStream();
        String text = read(stream);
        connection.disconnect();
        if (code < 200 || code >= 300) {
            try {
                JSONObject json = new JSONObject(text);
                if (json.has("error")) throw new ApiException(json.getString("error"));
            } catch (JSONException ignored) {
                // fall through to the HTTP status message
            }
            throw new ApiException("服务器返回 HTTP " + code);
        }
        return text;
    }

    private static String read(InputStream stream) throws IOException {
        if (stream == null) return "";
        try (InputStream input = stream) {
            byte[] buffer = new byte[8192];
            StringBuilder builder = new StringBuilder();
            int length;
            while ((length = input.read(buffer)) > 0) {
                builder.append(new String(buffer, 0, length, StandardCharsets.UTF_8));
            }
            return builder.toString();
        }
    }
}
