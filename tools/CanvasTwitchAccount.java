package git.artdeell.skymodloader.auth;

import android.content.Context;
import android.content.SharedPreferences;

import com.tgc.sky.GameActivity;
import com.tgc.sky.accounts.SystemAccountClientInfo;
import com.tgc.sky.accounts.SystemAccountClientState;
import com.tgc.sky.accounts.SystemAccountInterface;
import com.tgc.sky.accounts.SystemAccountType;

/**
 * Carries the SkyLine launcher session into the game as an already signed-in
 * account, so the game does not ask the player to log in a second time.
 */
public class Twitch extends WebLogin {
    private static final String PREFS = "launcher_auth";
    private SystemAccountClientInfo clientInfo;

    public Twitch() {
        super("Launcher", SystemAccountType.kSystemAccountType_Twitch);
    }

    private static SharedPreferences prefs() {
        try {
            Context context = git.artdeell.skymodloader.SMLApplication.deez();
            return context == null ? null : context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static String value(String key) {
        SharedPreferences preferences = prefs();
        return preferences == null ? "" : preferences.getString(key, "");
    }

    private SystemAccountClientInfo buildInfo() {
        String token = value("token");
        SystemAccountClientInfo info = new SystemAccountClientInfo();
        info.accountType = SystemAccountType.kSystemAccountType_Twitch;
        info.accountId = value("user_id");
        info.alias = value("alias");
        info.signature = token;
        info.state = token.isEmpty()
                ? SystemAccountClientState.kSystemAccountClientState_SignedOut
                : SystemAccountClientState.kSystemAccountClientState_SignedIn;
        return info;
    }

    @Override
    public void Initialize(GameActivity gameActivity, SystemAccountInterface.UpdateClientInfoCallback callback) {
        super.Initialize(gameActivity, callback);
        clientInfo = buildInfo();
        callback.UpdateClientInfo(clientInfo);
    }

    @Override
    public SystemAccountClientInfo GetClientInfo() {
        return clientInfo != null ? clientInfo : buildInfo();
    }

    @Override
    public void SignIn() {
        clientInfo = buildInfo();
    }

    @Override
    public void SignOut() {
        SharedPreferences preferences = prefs();
        if (preferences != null) preferences.edit().clear().apply();
        clientInfo = buildInfo();
        super.SignOut();
    }
}
