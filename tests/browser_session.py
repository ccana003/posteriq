"""A deterministic SWA session and MSAL double for browser regression tests."""
from types import SimpleNamespace


def signed_in(page, role="researcher"):
    session = SimpleNamespace(role=role, id='a'*64, login="author@example.invalid")
    page.set_default_timeout(8500)
    page.route("**/msal-browser.min.js", lambda route: route.abort())
    page.add_init_script("""
        window.msal = {PublicClientApplication: class {
            constructor(config) {window.clientConfig = config;}
            async initialize() {}
            getAllAccounts() {return [{username:'unrelated@example.invalid', tenantId:'tenant'}];}
            async ssoSilent(options) {
                if (sessionStorage.interactive) throw Error('interaction required');
                return this.acquireTokenPopup(options);
            }
            async acquireTokenPopup(options) {
                window.popupOptions = options;
                return {account: {username: options.loginHint, tenantId:'tenant', homeAccountId:options.loginHint}};
            }
            setActiveAccount(account) {window.activeAccount = account;}
            async acquireTokenSilent(options) {
                window.tokenOptions = options;
                return {account:options.account, accessToken:'fixture-token'};
            }
            async clearCache() {sessionStorage.cleared = 'true';}
        }};
    """)
    page.route("**/.auth/me", lambda route: route.fulfill(json={"clientPrincipal": {
        "identityProvider":"aad", "userDetails":session.login} if session.login else None}))
    page.route("**/api/account/config", lambda route: route.fulfill(json={
        "tenant_id":"tenant", "client_id":"spa", "scope":"api://api/access_as_user"}))

    def profile(route):
        assert route.request.headers.get('authorization') == 'Bearer fixture-token'
        route.fulfill(json={"id":session.id, "email":session.login, "name":"Sample Author", "role":session.role})
    page.route("**/api/account/me", profile)
    return session
