// Temporary release check. No credentials or personal details are displayed or sent to the API.
(async () => {
    const message = document.getElementById("status");
    const button = document.getElementById("connect");
    const api = "4f9b48b9-4f83-408e-b6ce-6d0fd147d47f";
    try {
        const { clientPrincipal: user } = await (await fetch("/.auth/me", {cache: "no-store"})).json();
        if (user?.identityProvider !== "aad" || !user.userRoles.includes("authenticated")) {
            message.textContent = "Sign in to PosterIQ before running the check.";
            button.textContent = "Sign in";
            button.onclick = () => location.assign("/.auth/login/aad?post_login_redirect_uri=/account-check.html");
            button.hidden = false;
            return;
        }
        const claim = name => user.claims.find(c => c.typ === name || c.typ.endsWith("/" + name))?.val;
        const tenant = claim("tenantid") || claim("tid");
        const oid = claim("objectidentifier") || claim("oid");
        const clientId = claim("aud");
        if (![tenant, oid, clientId].every(v => /^[a-f0-9-]{36}$/i.test(v))) throw Error();
        const authority = "https://login.microsoftonline.com/" + tenant;
        const client = new msal.PublicClientApplication({
            auth: {clientId, authority, redirectUri: location.origin + "/account-auth.html"},
            cache: {cacheLocation: "memoryStorage"}
        });
        await client.initialize();
        const options = {scopes: ["api://" + api + "/access_as_user"], loginHint: user.userDetails};
        async function run(interactive) {
            button.hidden = true;
            message.textContent = "Checking Microsoft access…";
            try {
                const result = interactive ? await client.acquireTokenPopup(options) : await client.ssoSilent(options);
                if (!result.accessToken || result.account?.localAccountId !== oid || result.account.tenantId !== tenant) {
                    message.textContent = "The Microsoft account or directory did not match the website session.";
                    return;
                }
                // Diagnostic only. The Function App independently verifies the signature and claims.
                const part = result.accessToken.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
                const {ver, tid, aud, iss, scp, azp, appid} = JSON.parse(atob(part));
                const version = ver === "2.0" ? "v2" : ver === "1.0" ? "v1" : "unknown";
                const matches = tid === tenant && scp?.split(" ").includes("access_as_user") &&
                    ((ver === "2.0" && azp === clientId && aud === api && iss === authority + "/v2.0") ||
                     (ver === "1.0" && appid === clientId && aud === "api://" + api && iss === "https://sts.windows.net/" + tenant + "/"));
                message.textContent = matches ? "Microsoft issued a matching " + version + " delegated access token. Server verification is still required." :
                    "Microsoft returned a " + version + " token with unexpected claims.";
            } catch (error) {
                const code = error.message?.match(/AADSTS\d+/)?.[0];
                message.textContent = code || (interactive ? "Microsoft access could not be confirmed." : "Continue with Microsoft to finish the check.");
                button.hidden = false;
            }
        }
        button.onclick = () => run(true);
        await run(false);
    } catch {
        message.textContent = "Cannot initialize the Microsoft sign-in check.";
    }
})();
