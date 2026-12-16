// The SWA session supplies a sign-in hint. Only the API verifies identity and roles.
window.PosterAccount = (() => {
    const base = ["localhost", "127.0.0.1"].includes(location.hostname)
        ? "http://localhost:7071/api"
        : "https://posteriq-api-dme7bwfug7azd9h3.westus3-01.azurewebsites.net/api";
    const $ = id => document.getElementById(id);
    const roles = {
        researcher: "Researcher", guidance_manager: "Guidance Manager",
        administrator: "Administrator", super_administrator: "Super Administrator"
    };
    const gate = $("accountGate"), status = $("accountStatus"), connect = $("accountConnect");
    const nav = document.querySelector(".header-actions");
    let client, config, account, principal, profile, resolveReady, signedOut = false;
    const ready = new Promise(resolve => { resolveReady = resolve; });
    const channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("posteriq-session") : null;

    function notice(text, action, handler) {
        gate.hidden = false;
        status.textContent = text;
        connect.hidden = !action;
        connect.textContent = action || "";
        connect.onclick = handler;
        connect.disabled = false;
    }

    async function logout(broadcast = true) {
        signedOut = true;
        if (broadcast) channel?.postMessage("logout");
        document.querySelector("main").hidden = true;
        nav.hidden = true;
        notice("Signing out…");
        try { await client?.clearCache(); }
        finally { location.replace(broadcast ? "/.auth/logout?post_logout_redirect_uri=/" : "/signed-out.html"); }
    }
    channel?.addEventListener("message", event => {
        if (event.data === "logout") logout(false);
    });
    window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });

    async function request(path, options = {}) {
        if (!path.startsWith("/") || signedOut || !account) throw new Error("Sign in to PosterIQ to continue.");
        const headers = new Headers(options.headers);
        for (const forceRefresh of [false, true]) {
            let result;
            try {
                result = await client.acquireTokenSilent({account, scopes: [config.scope], forceRefresh});
            } catch {
                break;
            }
            if (signedOut || !result.accessToken || !matchesSession(result.account)
                    || result.account.homeAccountId !== account.homeAccountId) break;
            headers.set("Authorization", "Bearer " + result.accessToken);
            const response = await fetch(base + path, {...options, headers, cache: "no-store",
                redirect: "error", credentials: "omit"});
            if (response.status !== 401) return response;
        }
        notice("Your session expired. Reconnect to keep editing.", "Reconnect", () => authenticate(true));
        throw new Error("Sign in again and retry. Your changes have not been saved.");
    }

    async function json(path, method = "GET", body, etag) {
        const headers = {};
        if (body !== undefined) headers["Content-Type"] = "application/json";
        if (etag) headers["If-Match"] = etag;
        const response = await request(path, {method, headers, body: JSON.stringify(body)});
        const data = await response.json();
        if (!response.ok) {
            if (response.status === 409) throw new Error("This poster has changed. Save a copy or reopen it from My Posters.");
            if (response.status === 404) throw new Error("This poster is no longer available.");
            throw new Error(data.error || "PosterIQ could not complete the request.");
        }
        return data;
    }

    function showProfile(user) {
        const admin = ["administrator", "super_administrator"].includes(user.role);
        const guidance = admin || user.role === "guidance_manager";
        $("guidanceLink").hidden = !guidance;
        $("usersLink").hidden = !admin;
        $("postersLink").hidden = false;
        $("accountName").textContent = user.name || user.email || "My account";
        $("accountDetails").textContent = [user.email, roles[user.role]].filter(Boolean).join(" · ");
        $("accountProfile").hidden = false;
        gate.hidden = true;
        const main = document.querySelector("main");
        const restricted = (main.dataset.access === "guidance" && !guidance)
            || (main.dataset.access === "users" && !admin);
        main.hidden = restricted;
        if (restricted) notice("Your PosterIQ role does not give you access to this page.");
        if (!profile) resolveReady(user);
        profile = user;
    }

    function sessionClaim(shortName, suffix) {
        return principal.claims?.find(c => c.typ === shortName || c.typ?.endsWith(suffix))?.val;
    }

    function matchesSession(candidate) {
        if (!candidate || candidate.tenantId !== config.tenant_id) return false;
        // Entra object IDs belong to a particular directory. Match both SWA claims
        // when present, even if the two accounts display the same sign-in name.
        const oid = sessionClaim("oid", "/objectidentifier");
        if (oid) return candidate.localAccountId?.toLowerCase() === oid.toLowerCase();
        const hint = principal.userDetails || "";
        return hint.includes("@") && candidate.username?.toLowerCase() === hint.toLowerCase();
    }

    function redirectProblem(error) {
        // Only show known codes. Microsoft messages may contain identity and request details.
        const details = [error?.errorCode, error?.errorMessage, error?.message].join(" ");
        const code = details.match(/\bAADSTS(50011|9002326)\b/i)?.[1];
        if (!code) return false;
        notice("Microsoft could not connect this site to PosterIQ (AADSTS" + code +
            "). Ask the site administrator to check the single-page application redirect for " +
            location.origin + "/account-auth.html.", "Retry", () => location.reload());
        return true;
    }

    async function authenticate(interactive) {
        connect.disabled = true;
        status.textContent = "Connecting your Microsoft account…";
        const loginHint = principal.userDetails;
        const options = {scopes: [config.scope], loginHint};
        try {
            const cached = client.getAllAccounts().filter(matchesSession);
            const selected = interactive
                ? (await client.acquireTokenPopup({...options, prompt: "select_account"})).account
                : cached.length === 1 ? cached[0] : (await client.ssoSilent(options)).account;
            if (!matchesSession(selected) || (account && selected.homeAccountId !== account.homeAccountId)) {
                notice("Choose the same Microsoft account you used to sign in to PosterIQ.",
                    "Choose account", () => authenticate(true));
                return;
            }
            account = selected;
            client.setActiveAccount(account);
        } catch (error) {
            if (redirectProblem(error)) return;
            const message = interactive
                ? "Microsoft sign-in did not finish. If the window showed AADSTS50011, the site administrator needs to check the sign-in redirect."
                : "Connect your Microsoft account to use PosterIQ.";
            notice(message, "Connect Microsoft account", () => authenticate(true));
            return;
        }
        try {
            const user = await json("/account/me");
            if (signedOut) return;
            if (profile && user.id !== profile.id) return logout();
            showProfile(user);
        } catch (error) {
            if (connect.disabled) notice("Could not load your PosterIQ profile. Check your connection or contact the administrator.",
                "Retry", () => authenticate(false));
        }
    }

    async function start() {
        $("accountLogout").onclick = () => logout();
        try {
            const session = await fetch("/.auth/me", {cache: "no-store"});
            principal = (await session.json()).clientPrincipal;
            if (!principal || principal.identityProvider !== "aad") {
                notice("Sign in with your Microsoft account to use PosterIQ.", "Sign in with Microsoft", () => {
                    const next = location.pathname + location.search;
                    location.assign("/.auth/login/aad?post_login_redirect_uri=" + encodeURIComponent(next));
                });
                return;
            }
            $("accountProfile").hidden = false;
            $("accountName").textContent = principal.userDetails || "Microsoft account";
            const response = await fetch(base + "/account/config", {cache: "no-store", redirect: "error"});
            if (!response.ok) throw new Error();
            config = await response.json();
            const directory = sessionClaim("tid", "/tenantid");
            if (directory && directory.toLowerCase() !== config.tenant_id) {
                notice("The website and API use different Microsoft directories. Contact your PosterIQ administrator.");
                return;
            }
            client = new msal.PublicClientApplication({
                auth: {clientId: config.client_id, authority: "https://login.microsoftonline.com/" + config.tenant_id,
                    redirectUri: location.origin + "/account-auth.html"},
                cache: {cacheLocation: "sessionStorage"}
            });
            await client.initialize();
            await authenticate(false);
        } catch {
            notice("Microsoft sign-in is unavailable. Check your connection or contact the administrator.",
                "Retry", () => location.reload());
        }
    }
    start();
    return {ready, request, json, roles};
})();
