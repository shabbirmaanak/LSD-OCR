/**
 * A random, persistent, anonymous ID - no account, no login, no name or
 * email - used only so the usage dashboard can tell "one returning visitor"
 * from "several different visitors" more reliably than hashing IP address
 * alone, which miscounts a single mobile visitor as many distinct people
 * every time their carrier reassigns their phone a new IP (common on
 * cellular networks, which rotate IPs far more often than home wifi).
 *
 * Stored in localStorage only, never sent anywhere except this site's own
 * /api/ endpoints, and only ever used server-side as input to a salted,
 * one-way hash (see backend/app.py's _user_hash) - the raw ID itself is
 * never stored in the database.
 */
(function () {
    const STORAGE_KEY = "lsd_anon_id";

    function generateId() {
        if (window.crypto && typeof window.crypto.randomUUID === "function") {
            return window.crypto.randomUUID();
        }
        let id = "";
        for (let i = 0; i < 32; i++) {
            id += Math.floor(Math.random() * 16).toString(16);
        }
        return id;
    }

    let anonId;
    try {
        anonId = window.localStorage.getItem(STORAGE_KEY);
        if (!anonId) {
            anonId = generateId();
            window.localStorage.setItem(STORAGE_KEY, anonId);
        }
    } catch (e) {
        // Private/incognito browsing can make localStorage throw instead of
        // just being unavailable - fall back to a per-page-load id rather
        // than breaking the page. No worse than before this change (that
        // visit is still counted via the IP-hash fallback server-side).
        anonId = generateId();
    }

    window.LSD_ANON_ID = anonId;

    const originalFetch = window.fetch.bind(window);
    window.fetch = function (input, init) {
        const url = typeof input === "string" ? input : (input && input.url) || "";
        if (url.startsWith("/api/")) {
            init = init || {};
            init.headers = new Headers(init.headers || (typeof input !== "string" ? input.headers : undefined));
            init.headers.set("X-Anon-Id", anonId);
        }
        return originalFetch(input, init);
    };
})();
