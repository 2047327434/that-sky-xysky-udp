package com.skyline.launcher;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;

import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;

public class MainActivity extends Activity {

    private final List<Account> accounts = new ArrayList<>();
    private ArrayAdapter<String> adapter;
    private ListView list;
    private EditText serverInput;
    private EditText usernameInput;
    private EditText passwordInput;
    private EditText packageInput;
    private TextView statusView;
    private int selected = -1;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(buildLayout());
        accounts.addAll(AccountStore.load(this));
        refreshList();
    }

    private View buildLayout() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(16);
        root.setPadding(pad, pad, pad, pad);

        root.addView(title("Skyline 启动器"));
        root.addView(hint("账号由后台「启动器账号」页发放；登录后会话保存 7 天。"));

        serverInput = field("服务器", "yuhanghome.icu");
        root.addView(serverInput);
        usernameInput = field("启动器账号", "");
        root.addView(usernameInput);
        passwordInput = field("密码", "");
        passwordInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        root.addView(passwordInput);

        Button login = button("登录并保存账号");
        login.setOnClickListener(view -> doLogin());
        root.addView(login);

        list = new ListView(this);
        LinearLayout.LayoutParams listParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        listParams.topMargin = dp(12);
        root.addView(list, listParams);
        list.setOnItemClickListener((parent, view, position, id) -> {
            selected = position;
            status("已选择：" + accounts.get(position).displayName());
        });

        packageInput = field("客户端包名", "com.tgc.sky.android");
        root.addView(packageInput);

        LinearLayout actions = new LinearLayout(this);
        actions.setOrientation(LinearLayout.HORIZONTAL);
        Button launch = button("启动游戏");
        launch.setOnClickListener(view -> launchGame());
        Button copy = button("复制令牌");
        copy.setOnClickListener(view -> copyToken());
        Button remove = button("删除账号");
        remove.setOnClickListener(view -> removeAccount());
        actions.addView(launch);
        actions.addView(copy);
        actions.addView(remove);
        root.addView(actions);

        statusView = new TextView(this);
        statusView.setTextSize(12);
        statusView.setPadding(0, dp(12), 0, 0);
        root.addView(statusView);
        return root;
    }

    private void doLogin() {
        String server = serverInput.getText().toString();
        String username = usernameInput.getText().toString();
        String password = passwordInput.getText().toString();
        status("登录中…");
        new Thread(() -> {
            try {
                Account account = ApiClient.login(server, username, password);
                runOnUiThread(() -> {
                    AccountStore.upsert(this, account);
                    accounts.clear();
                    accounts.addAll(AccountStore.load(this));
                    refreshList();
                    passwordInput.setText("");
                    selected = accounts.size() - 1;
                    status("登录成功：" + account.displayName()
                            + "\n玩家 ID " + account.userId
                            + "\n令牌有效期至 " + formatExpiry(account.expiresAt));
                });
            } catch (Exception error) {
                runOnUiThread(() -> status("登录失败：" + error.getMessage()));
            }
        }).start();
    }

    private void launchGame() {
        Account account = currentAccount();
        if (account == null) {
            status("请先在下方列表里选择要启动的账号");
            return;
        }
        if (account.expired()) {
            status("该账号令牌已过期，请重新登录");
            return;
        }
        String packageName = packageInput.getText().toString().trim();
        PackageManager manager = getPackageManager();
        try {
            PackageInfo info = manager.getPackageInfo(packageName,
                    PackageManager.GET_SIGNING_CERTIFICATES);
            String signature = info.signingInfo == null ? "unknown"
                    : sha256(info.signingInfo.getApkContentsSigners()[0].toByteArray());
            Intent intent = manager.getLaunchIntentForPackage(packageName);
            if (intent == null) {
                status("找不到启动入口：" + packageName);
                return;
            }
            intent.putExtra("skyline.server", account.server);
            intent.putExtra("skyline.token", account.token);
            intent.putExtra("skyline.user_id", account.userId);
            intent.putExtra("skyline.alias", account.alias);
            startActivity(intent);
            status("已启动 " + packageName
                    + "\n版本 " + info.versionName + " (" + info.versionCode + ")"
                    + "\n签名 " + signature.substring(0, 16) + "…"
                    + "\n账号 " + account.alias + " / " + account.userId
                    + "\n注意：官方客户端不会读取这些参数，账号绑定需要配套客户端壳。");
        } catch (PackageManager.NameNotFoundException error) {
            status("未安装该包名：" + packageName);
        } catch (Exception error) {
            status("启动失败：" + error.getMessage());
        }
    }

    private void copyToken() {
        Account account = currentAccount();
        if (account == null) {
            status("请先选择账号");
            return;
        }
        ClipboardManager clipboard = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        clipboard.setPrimaryClip(ClipData.newPlainText("skyline token", account.token));
        status("令牌已复制到剪贴板");
    }

    private void removeAccount() {
        Account account = currentAccount();
        if (account == null) {
            status("请先选择账号");
            return;
        }
        AccountStore.remove(this, account);
        accounts.clear();
        accounts.addAll(AccountStore.load(this));
        refreshList();
        selected = -1;
        status("已删除：" + account.username);
    }

    private Account currentAccount() {
        return selected >= 0 && selected < accounts.size() ? accounts.get(selected) : null;
    }

    private void refreshList() {
        List<String> labels = new ArrayList<>();
        for (Account account : accounts) {
            labels.add(account.displayName() + (account.expired() ? "（已过期）" : ""));
        }
        adapter = new ArrayAdapter<>(this, android.R.layout.simple_list_item_1, labels);
        list.setAdapter(adapter);
    }

    private void status(String message) {
        statusView.setText(message);
    }

    private String formatExpiry(long epochSeconds) {
        if (epochSeconds <= 0) return "未知";
        return new java.text.SimpleDateFormat("yyyy-MM-dd HH:mm", java.util.Locale.CHINA)
                .format(new java.util.Date(epochSeconds * 1000L));
    }

    private String sha256(byte[] data) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        byte[] bytes = digest.digest(data);
        StringBuilder builder = new StringBuilder();
        for (byte value : bytes) builder.append(String.format("%02x", value));
        return builder.toString();
    }

    private TextView title(String text) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(20);
        view.setGravity(Gravity.START);
        return view;
    }

    private TextView hint(String text) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(12);
        view.setPadding(0, dp(6), 0, dp(6));
        return view;
    }

    private EditText field(String label, String value) {
        EditText input = new EditText(this);
        input.setHint(label);
        input.setText(value);
        input.setSingleLine(true);
        return input;
    }

    private Button button(String text) {
        Button button = new Button(this);
        button.setText(text);
        return button;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
