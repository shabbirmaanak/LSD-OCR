package com.lisanly.keyboard;

import android.os.Handler;
import android.os.Looper;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Asks the Lisanly server about the one word being typed. The word list stays on the server.
 * Uses /api/lisanly/suggest (completions, fixes, English to Lisan) and falls back to
 * /api/lisanly/check (fixes only) if the server does not have /api/lisanly/suggest yet.
 */
final class Suggest {

    static final class Item {
        final String text, kind, en; // kind: fix, complete, english
        Item(String text, String kind, String en) { this.text = text; this.kind = kind; this.en = en; }
    }

    static final class Result {
        final String word; final boolean done; final String status; final List<Item> items;
        Result(String word, boolean done, String status, List<Item> items) {
            this.word = word; this.done = done; this.status = status; this.items = items;
        }
    }

    interface Callback { void onResult(Result r); }

    /** A Quran ayat, Qasida bayt or other Lisanly quote matching what was just typed. */
    static final class QuoteMatch {
        final String text, ref, insert, src;
        QuoteMatch(String text, String ref, String insert, String src) {
            this.text = text; this.ref = ref; this.insert = insert; this.src = src;
        }
    }

    static final class QuoteResult {
        final int start, end; final String typed; final List<QuoteMatch> matches; final int more;
        QuoteResult(int start, int end, String typed, List<QuoteMatch> matches, int more) {
            this.start = start; this.end = end; this.typed = typed; this.matches = matches; this.more = more;
        }
    }

    interface QuoteCallback { void onQuote(QuoteResult r); }

    private final ExecutorService pool = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Map<String, Result> cache = new LinkedHashMap<String, Result>(64, 0.75f, true) {
        @Override protected boolean removeEldestEntry(Map.Entry<String, Result> e) { return size() > 300; }
    };
    private volatile int generation = 0;
    private volatile boolean noSuggestEndpoint = false;

    private final ExecutorService quotePool = Executors.newSingleThreadExecutor();
    private volatile int quoteGen = 0;

    void cancel() { generation++; checkGen++; quoteGen++; }

    /** Finds the Quran ayat / Qasida bayt / other Lisanly quote being typed, from the text before the cursor. */
    void quote(final String base, final String snippet, final QuoteCallback cb) {
        final int gen = ++quoteGen;
        if (snippet == null || snippet.trim().length() < 8) { cb.onQuote(null); return; }
        quotePool.execute(() -> {
            if (gen != quoteGen) return;
            try {
                int[] code = new int[1];
                String res = post(base + "/api/lisanly/quote", new JSONObject().put("text", snippet).toString(), code);
                if (code[0] != 200) { main.post(() -> { if (gen == quoteGen) cb.onQuote(null); }); return; }
                JSONObject j = new JSONObject(res);
                JSONArray a = j.optJSONArray("matches");
                final QuoteResult r;
                if (a == null || a.length() == 0) r = null;
                else {
                    List<QuoteMatch> ms = new ArrayList<>();
                    for (int i = 0; i < a.length(); i++) {
                        JSONObject o = a.getJSONObject(i);
                        ms.add(new QuoteMatch(o.optString("text"), o.optString("ref"), o.optString("insert"), o.optString("src")));
                    }
                    r = new QuoteResult(j.optInt("start"), j.optInt("end"), j.optString("typed"), ms, j.optInt("more"));
                }
                main.post(() -> { if (gen == quoteGen) cb.onQuote(r); });
            } catch (Exception e) {
                main.post(() -> { if (gen == quoteGen) cb.onQuote(null); }); // offline: no quote suggestions
            }
        });
    }

    /** Problems in a line of text, for the preview underlines: {start, end, kind} with kind 0 = wrong, 1 = English. */
    interface IssuesCallback { void onIssues(String text, List<int[]> issues); }

    private final ExecutorService checkPool = Executors.newSingleThreadExecutor();
    private volatile int checkGen = 0;
    private final Map<String, List<int[]>> checkCache = new LinkedHashMap<String, List<int[]>>(16, 0.75f, true) {
        @Override protected boolean removeEldestEntry(Map.Entry<String, List<int[]>> e) { return size() > 40; }
    };

    void check(final String base, final String text, final IssuesCallback cb) {
        final int gen = ++checkGen;
        synchronized (checkCache) {
            List<int[]> hit = checkCache.get(text);
            if (hit != null) { cb.onIssues(text, hit); return; }
        }
        checkPool.execute(() -> {
            if (gen != checkGen) return;
            try {
                int[] code = new int[1];
                String res = post(base + "/api/lisanly/check", new JSONObject().put("text", text).toString(), code);
                if (code[0] != 200) return;
                JSONArray a = new JSONObject(res).optJSONArray("issues");
                List<int[]> out = new ArrayList<>();
                for (int i = 0; a != null && i < a.length(); i++) {
                    JSONObject o = a.getJSONObject(i);
                    out.add(new int[] { o.getInt("start"), o.getInt("end"), "english".equals(o.optString("type")) ? 1 : 0 });
                }
                synchronized (checkCache) { checkCache.put(text, out); }
                main.post(() -> { if (gen == checkGen) cb.onIssues(text, out); });
            } catch (Exception e) {
                // offline: no underlines
            }
        });
    }

    void lookup(final String base, final String word, final boolean done, final Callback cb) {
        final int gen = ++generation;
        final String key = (done ? "1|" : "0|") + word;
        synchronized (cache) {
            Result hit = cache.get(key);
            if (hit != null) { cb.onResult(hit); return; }
        }
        pool.execute(() -> {
            if (gen != generation) return; // a newer word is already waiting
            Result r = fetch(base, word, done);
            if (r == null) return;
            synchronized (cache) { cache.put(key, r); }
            main.post(() -> { if (gen == generation) cb.onResult(r); });
        });
    }

    private Result fetch(String base, String word, boolean done) {
        try {
            if (!noSuggestEndpoint) {
                JSONObject body = new JSONObject().put("word", word).put("done", done);
                int[] code = new int[1];
                String res = post(base + "/api/lisanly/suggest", body.toString(), code);
                if (code[0] == 404) noSuggestEndpoint = true;
                else if (code[0] == 200) {
                    JSONObject j = new JSONObject(res);
                    List<Item> items = new ArrayList<>();
                    JSONArray a = j.optJSONArray("suggestions");
                    for (int i = 0; a != null && i < a.length(); i++) {
                        JSONObject o = a.getJSONObject(i);
                        items.add(new Item(o.optString("text"), o.optString("kind", "complete"), o.optString("en", null)));
                    }
                    return new Result(word, done, j.optString("status", "ok"), items);
                } else return null;
            }
            // older server: /api/lisanly/check tells us if the word is wrong and how to fix it
            int[] code = new int[1];
            String res = post(base + "/api/lisanly/check", new JSONObject().put("text", word).toString(), code);
            if (code[0] != 200) return null;
            JSONObject j = new JSONObject(res);
            JSONArray issues = j.optJSONArray("issues");
            List<Item> items = new ArrayList<>();
            String status = "ok";
            if (issues != null && issues.length() > 0) {
                JSONObject is = issues.getJSONObject(0);
                status = is.optString("type", "spelling");
                boolean eng = "english".equals(status);
                if (done || eng || "style".equals(status) || "form".equals(status)) {
                    JSONArray s = is.optJSONArray("suggestions");
                    for (int i = 0; s != null && i < s.length() && items.size() < 3; i++)
                        items.add(new Item(s.getString(i), eng ? "english" : "fix", eng ? word : null));
                }
            }
            return new Result(word, done, status, items);
        } catch (Exception e) {
            return null; // offline or the server is locked: just show no suggestions
        }
    }

    private static String post(String url, String json, int[] code) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setConnectTimeout(3000);
            c.setReadTimeout(4000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setInstanceFollowRedirects(false); // a login page is not an answer
            c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            try (OutputStream os = c.getOutputStream()) { os.write(json.getBytes(StandardCharsets.UTF_8)); }
            code[0] = c.getResponseCode();
            if (code[0] != 200) return null;
            try (InputStream in = c.getInputStream()) {
                ByteArrayOutputStream b = new ByteArrayOutputStream();
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) > 0) b.write(buf, 0, n);
                return b.toString("UTF-8");
            }
        } finally {
            c.disconnect();
        }
    }
}
