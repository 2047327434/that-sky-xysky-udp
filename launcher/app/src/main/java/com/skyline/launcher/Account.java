package com.skyline.launcher;

import org.json.JSONException;
import org.json.JSONObject;

/** One launcher session bound to a player on a server. */
public final class Account {

    public String server = "";
    public String username = "";
    public String userId = "";
    public String alias = "";
    public String token = "";
    public long expiresAt = 0L;

    public String displayName() {
        String name = alias == null || alias.isEmpty() ? username : alias;
        return name + " · " + username + " @" + server;
    }

    public boolean expired() {
        return expiresAt > 0 && expiresAt * 1000L < System.currentTimeMillis();
    }

    public JSONObject toJson() {
        JSONObject json = new JSONObject();
        try {
            json.put("server", server);
            json.put("username", username);
            json.put("userId", userId);
            json.put("alias", alias);
            json.put("token", token);
            json.put("expiresAt", expiresAt);
        } catch (JSONException ignored) {
            // fields above are always serialisable
        }
        return json;
    }

    public static Account fromJson(JSONObject json) {
        Account account = new Account();
        account.server = json.optString("server", "");
        account.username = json.optString("username", "");
        account.userId = json.optString("userId", "");
        account.alias = json.optString("alias", "");
        account.token = json.optString("token", "");
        account.expiresAt = json.optLong("expiresAt", 0L);
        return account;
    }
}
