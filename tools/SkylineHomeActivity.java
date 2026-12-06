package git.artdeell.skymodloader;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

public class SkylineHomeActivity extends Activity {
    private static final int LOGIN_REQUEST = 7411;
    private EditText packageInput;
    private TextView accountText;
    private TextView packageText;
    private TextView statusText;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(buildView());
        refreshState();
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshState();
    }

    private View buildView() {
        int pad = dp(20);
        ScrollView scroll = new ScrollView(this);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(pad, pad, pad, pad);
        root.setBackgroundColor(Color.rgb(247, 251, 248));
        scroll.addView(root);

        TextView brand = text("SkyLine", 32, Color.rgb(31, 82, 58));
        brand.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        root.addView(brand);
        TextView subtitle = text("天空客户端 · 安全启动台", 14, Color.rgb(88, 111, 98));
        root.addView(subtitle, margin(0, 2, 0, 20));

        root.addView(cardTitle("当前账号"));
        accountText = text("未登录", 16, Color.rgb(35, 59, 46));
        root.addView(accountText, margin(0, 8, 0, 4));
        Button login = button("登录 / 切换账号");
        login.setOnClickListener(view -> startActivityForResult(
                new Intent(this, LauncherLoginActivity.class), LOGIN_REQUEST));
        root.addView(login, margin(0, 4, 0, 18));

        root.addView(cardTitle("游戏客户端"));
        packageInput = new EditText(this);
        packageInput.setSingleLine(true);
        packageInput.setHint("客户端包名，例如 com.tgc.sky.android");
        packageInput.setText(getSharedPreferences("launcher_auth", MODE_PRIVATE)
                .getString("package_name", "com.tgc.sky.android"));
        root.addView(packageInput, margin(0, 8, 0, 4));
        packageText = text("正在检查…", 13, Color.rgb(88, 111, 98));
        root.addView(packageText, margin(0, 0, 0, 8));
        Button detect = button("检查客户端");
        detect.setOnClickListener(view -> refreshPackage());
        root.addView(detect, margin(0, 0, 0, 18));

        root.addView(cardTitle("服务器"));
        TextView server = text("yuhanghome.icu · HTTPS", 15, Color.rgb(35, 59, 46));
        root.addView(server, margin(0, 8, 0, 4));
        statusText = text("正在检查会话…", 13, Color.rgb(88, 111, 98));
        root.addView(statusText, margin(0, 0, 0, 16));

        Button start = button("启动游戏");
        start.setTextSize(17);
        start.setOnClickListener(view -> startGame());
        root.addView(start, margin(0, 4, 0, 8));

        Button advanced = button("高级功能（Canvas Mod / 实例 / 日志）");
        advanced.setOnClickListener(view -> startActivity(new Intent(this,
                git.artdeell.skymodloader.elfmod.ModManagerActivity.class)));
        root.addView(advanced, margin(0, 0, 0, 20));

        TextView note = text("启动器会在进入游戏前验证账号会话；客户端请求始终连接 SkyLine 服务端。", 12, Color.rgb(108, 130, 116));
        root.addView(note);
        return scroll;
    }

    private void startGame() {
        String packageName = packageInput.getText().toString().trim();
        if (packageName.isEmpty()) {
            status("请输入客户端包名");
            return;
        }
        getSharedPreferences("launcher_auth", MODE_PRIVATE).edit()
                .putString("package_name", packageName).apply();
        if (!hasToken()) {
            startActivityForResult(new Intent(this, LauncherLoginActivity.class), LOGIN_REQUEST);
            return;
        }
        startActivity(GameRuntime.launchIntent(this));
    }

    private boolean hasToken() {
        String token = getSharedPreferences("launcher_auth", MODE_PRIVATE).getString("token", "");
        return !token.isEmpty();
    }

    private void refreshState() {
        String token = getSharedPreferences("launcher_auth", MODE_PRIVATE).getString("token", "");
        String alias = getSharedPreferences("launcher_auth", MODE_PRIVATE).getString("alias", "");
        String userId = getSharedPreferences("launcher_auth", MODE_PRIVATE).getString("user_id", "");
        if (token.isEmpty()) {
            accountText.setText("未登录");
            statusText.setText("请先登录启动器账号");
        } else {
            accountText.setText((alias.isEmpty() ? "已登录" : alias) + "\n玩家 ID：" + userId);
            statusText.setText("会话将在启动游戏前验证");
        }
        refreshPackage();
    }

    private void refreshPackage() {
        if (packageInput == null || packageText == null) return;
        String packageName = packageInput.getText().toString().trim();
        try {
            PackageInfo info = getPackageManager().getPackageInfo(packageName, PackageManager.GET_SIGNING_CERTIFICATES);
            packageText.setText("已安装 · " + info.versionName + " · " + packageName);
        } catch (PackageManager.NameNotFoundException error) {
            packageText.setText("未找到已安装客户端 · " + packageName);
        }
    }

    private void status(String value) {
        if (statusText != null) statusText.setText(value);
    }

    private TextView cardTitle(String value) {
        TextView title = text(value, 13, Color.rgb(47, 110, 77));
        title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return title;
    }

    private Button button(String value) {
        Button button = new Button(this);
        button.setText(value);
        return button;
    }

    private TextView text(String value, float size, int color) {
        TextView view = new TextView(this);
        view.setText(value);
        view.setTextSize(size);
        view.setTextColor(color);
        return view;
    }

    private LinearLayout.LayoutParams margin(int left, int top, int right, int bottom) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        params.setMargins(dp(left), dp(top), dp(right), dp(bottom));
        return params;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
