package com.skyline.launcher;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** Stores launcher sessions per server in SharedPreferences. */
public final class AccountStore {

    private static final String PREFS = "sky_launcher";
    private static final String KEY_ACCOUNTS = "accounts";

    private AccountStore() {
    }

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    public static List<Account> load(Context context) {
        List<Account> accounts = new ArrayList<>();
        String raw = prefs(context).getString(KEY_ACCOUNTS, "[]");
        try {
            JSONArray array = new JSONArray(raw);
            for (int index = 0; index < array.length(); index++) {
                accounts.add(Account.fromJson(array.getJSONObject(index)));
            }
        } catch (JSONException ignored) {
            // corrupted store, start clean
        }
        return accounts;
    }

    public static void save(Context context, List<Account> accounts) {
        JSONArray array = new JSONArray();
        for (Account account : accounts) array.put(account.toJson());
        prefs(context).edit().putString(KEY_ACCOUNTS, array.toString()).apply();
    }

    /** Adds or replaces the entry for the same server + username. */
    public static void upsert(Context context, Account account) {
        List<Account> accounts = load(context);
        for (int index = 0; index < accounts.size(); index++) {
            Account current = accounts.get(index);
            if (current.server.equals(account.server) && current.username.equals(account.username)) {
                accounts.set(index, account);
                save(context, accounts);
                return;
            }
        }
        accounts.add(account);
        save(context, accounts);
    }

    public static void remove(Context context, Account account) {
        List<Account> accounts = load(context);
        for (int index = 0; index < accounts.size(); index++) {
            Account current = accounts.get(index);
            boolean sameToken = account.token != null && account.token.equals(current.token);
            if (sameToken || (current.server.equals(account.server) && current.username.equals(account.username))) {
                accounts.remove(index);
                break;
            }
        }
        save(context, accounts);
    }
}
