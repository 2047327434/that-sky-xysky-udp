package git.artdeell.skymodloader;

import android.content.Context;
import android.content.SharedPreferences;

import com.tgc.sky.accounts.SystemAccountClientInfo;
import com.tgc.sky.accounts.SystemAccountClientState;
import com.tgc.sky.accounts.SystemAccountType;

/** Exposes the SkyLine launcher session to the game account layer. */
public final class LauncherBridge {
    private static final String PREFS = "launcher_auth";

    private LauncherBridge() {
    }

    private static SharedPreferences prefs() {
        try {
            Context context = SMLApplication.deez();
            return context == null ? null : context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        } catch (Throwable ignored) {
            return null;
        }
    }

    public static String token() {
        SharedPreferences preferences = prefs();
        return preferences == null ? "" : preferences.getString("token", "");
    }

    public static boolean hasToken() {
        String token = token();
        if (token.isEmpty()) return false;
        SharedPreferences preferences = prefs();
        long expiresAt = preferences == null ? 0L : preferences.getLong("expires_at", 0L);
        return expiresAt <= 0L || expiresAt * 1000L > System.currentTimeMillis();
    }

    public static SystemAccountClientInfo clientInfo() {
        SharedPreferences preferences = prefs();
        SystemAccountClientInfo info = new SystemAccountClientInfo();
        info.accountType = SystemAccountType.kSystemAccountType_Twitch;
        info.accountId = preferences == null ? "" : preferences.getString("user_id", "");
        info.alias = preferences == null ? "" : preferences.getString("alias", "");
        info.signature = token();
        info.state = info.signature.isEmpty()
                ? SystemAccountClientState.kSystemAccountClientState_SignedOut
                : SystemAccountClientState.kSystemAccountClientState_SignedIn;
        return info;
    }
}
