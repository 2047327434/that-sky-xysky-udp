package git.artdeell.skymodloader;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class LauncherLoginActivity extends Activity {
    private static final String PREFS = "launcher_auth";
    private static final Pattern NONCE = Pattern.compile("name=\"nonce\" value=\"([^\"]+)\"");
    private EditText server;
    private EditText username;
    private EditText password;
    private TextView status;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (16 * getResources().getDisplayMetrics().density);
        root.setPadding(pad, pad, pad, pad);
        TextView title = new TextView(this);
        title.setText("Skyline 账号登录");
        title.setTextSize(22);
        root.addView(title);
        server = field("服务器", "yuhanghome.icu");
        username = field("启动器账号", "");
        password = field("密码", "");
        password.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        root.addView(server);
        root.addView(username);
        root.addView(password);
        Button login = new Button(this);
        login.setText("登录并启动游戏");
        login.setOnClickListener(view -> login());
        root.addView(login);
        status = new TextView(this);
        root.addView(status);
        setContentView(root);
    }

    private EditText field(String hint, String value) {
        EditText input = new EditText(this);
        input.setHint(hint);
        input.setText(value);
        input.setSingleLine(true);
        return input;
    }

    private void login() {
        String host = server.getText().toString().trim().replaceFirst("^https?://", "").replaceAll("/.*$", "");
        String user = username.getText().toString().trim();
        String pass = password.getText().toString();
        status.setText("登录中…");
        new Thread(() -> {
            try {
                String device = android.provider.Settings.Secure.getString(getContentResolver(), android.provider.Settings.Secure.ANDROID_ID);
                String page = request("https://" + host + "/launcher/oauth_signin?type=Launcher&token=" + encode(device), null);
                Matcher match = NONCE.matcher(page);
                if (!match.find()) throw new Exception("登录页缺少 nonce");
                String form = "nonce=" + encode(match.group(1)) + "&device=" + encode(device)
                        + "&username=" + encode(user) + "&password=" + encode(pass);
                JSONObject result = new JSONObject(request("https://" + host + "/launcher/oauth_signin", form));
                if (result.has("error")) throw new Exception(result.getString("error"));
                String id = result.optString("id", "");
                String token = result.optString("token", result.optString("signature", ""));
                if (id.isEmpty() || token.isEmpty()) throw new Exception("登录响应缺少账号或令牌");
                getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                        .putString("server", host).putString("user_id", id).putString("alias", result.optString("alias", ""))
                        .putString("token", token).putLong("expires_at", result.optLong("expires_at", 0)).apply();
                runOnUiThread(() -> { setResult(RESULT_OK); finish(); });
            } catch (Exception error) {
                runOnUiThread(() -> status.setText("登录失败：" + error.getMessage()));
            }
        }).start();
    }

    public static boolean checkToken(String server, String token) throws Exception {
        String host = server == null ? "" : server.trim().replaceFirst("^https?://", "").replaceAll("/.*$", "");
        if (host.isEmpty() || token == null || token.isEmpty()) return false;
        String escaped = JSONObject.quote(token);
        JSONObject result = new JSONObject(requestJson("https://" + host + "/launcher/session/check", "{\"token\":" + escaped + "}"));
        return result.optBoolean("valid", false);
    }

    private static String requestJson(String url, String body) throws Exception {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setConnectTimeout(10000);
        connection.setReadTimeout(10000);
        connection.setRequestMethod("POST");
        connection.setDoOutput(true);
        connection.setRequestProperty("Content-Type", "application/json");
        try (OutputStream output = connection.getOutputStream()) { output.write(body.getBytes(StandardCharsets.UTF_8)); }
        int code = connection.getResponseCode();
        InputStream input = code >= 200 && code < 300 ? connection.getInputStream() : connection.getErrorStream();
        java.io.ByteArrayOutputStream buffer = new java.io.ByteArrayOutputStream();
        if (input != null) {
            byte[] chunk = new byte[4096]; int count;
            while ((count = input.read(chunk)) != -1) buffer.write(chunk, 0, count);
            input.close();
        }
        connection.disconnect();
        if (code < 200 || code >= 300) throw new Exception("服务器 HTTP " + code);
        return new String(buffer.toByteArray(), StandardCharsets.UTF_8);
    }

    private static String encode(String value) throws Exception {
        return URLEncoder.encode(value, StandardCharsets.UTF_8.name());
    }

    private static String request(String url, String body) throws Exception {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setConnectTimeout(10000);
        connection.setReadTimeout(20000);
        connection.setInstanceFollowRedirects(true);
        if (body == null) {
            connection.setRequestMethod("GET");
        } else {
            connection.setRequestMethod("POST");
            connection.setDoOutput(true);
            connection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
            try (OutputStream output = connection.getOutputStream()) { output.write(body.getBytes(StandardCharsets.UTF_8)); }
        }
        int code = connection.getResponseCode();
        InputStream input = code >= 200 && code < 300 ? connection.getInputStream() : connection.getErrorStream();
        byte[] bytes;
        if (input == null) {
            bytes = new byte[0];
        } else {
            java.io.ByteArrayOutputStream buffer = new java.io.ByteArrayOutputStream();
            byte[] chunk = new byte[4096];
            int count;
            while ((count = input.read(chunk)) != -1) buffer.write(chunk, 0, count);
            input.close();
            bytes = buffer.toByteArray();
        }
        connection.disconnect();
        String text = new String(bytes, StandardCharsets.UTF_8);
        if (code < 200 || code >= 300) throw new Exception("服务器 HTTP " + code + "：" + text);
        return text;
    }
}
