# PosterIQ account integration and staging checklist

Use `feature/account-integration`. Keep the Static Web App (SWA) and the Linux Python 3.12 Function App separate. This version requires coordinated frontend and backend changes. Test against isolated resources with synthetic data before any main merge or production release.

## Start locally without Azure usage

Use Python 3.12 in a virtual environment and Node 22. Run these commands from the repository root. Setup downloads dependencies. The demo needs no Azure account, Microsoft sign-in or paid service.

```sh
python -m pip install -r requirements.txt playwright
python -m playwright install chromium
npm install --prefix deploy/test --ignore-scripts azurite@3.38.0 @azure/msal-browser@3.28.1
python tests/browser_integration.py --demo
```

1. In the Researcher window, enter a sample title, choose **Save to My Posters** and reopen it from **My Posters**.
2. In the Super Administrator window, assign the researcher **Guidance Manager** and save. Refresh the researcher window to see Guidance. Revoke the role and refresh to confirm access is gone.
3. Open **My Posters** as the administrator to confirm the researcher's draft is private. Close both windows to discard the temporary browser profiles and Blob data. Any manually downloaded files remain on your computer.

Use synthetic data only. The local demo intercepts browser requests, supplies test Microsoft identities and uses the packaged site, real account handlers and loopback Azurite. It blocks generation, article import and PDF processing. Simulated sign-in cannot validate tenant consent or production configuration. The demo lives under tests and is excluded from both deployment packages.

## What to confirm before using Azure

- Keep the existing Microsoft Web login, API registration and delegated permission. Successful SWA sign-in verifies the Web login only. The API needs a separate access token issued for its audience.
- The current backend uses Flex Consumption. [Deployment slots are unavailable for this plan](https://learn.microsoft.com/en-us/azure/azure-functions/functions-deployment-slots). For live testing use a separate, approved test Function App and private staging storage. Ask for existing, approved test resources with no additional cost. If none are available, stay local and keep live acceptance pending. Do not provision services or run metered tests without budget approval. A static preview alone does not provision these resources.
- The current Azure provider restricts browser client IDs. The approved browser application ID must match both the staging provider's allowed client and `POSTERIQ_WEB_CLIENT_ID`. Keep the API audience and issuer tenant restrictions in place. Use the existing authorized client with the separate SPA return URL. A different test client must be explicitly allowed in the test Function App.
- Do not save environment variables, change authentication, or upload a package on the live Function App to prepare a test. Plan the production transition only after a successful test using the approved registrations.

## 1. Preserve the working sign-in

Keep the SWA issuer, Web callback `/.auth/login/aad/callback`, `AZURE_CLIENT_ID` and `AZURE_CLIENT_SECRET` unchanged. For a separate staging site, configure the same tenant's SWA login for that host and register its exact Web callback with IT. Keep the existing employee access policy. Never put a client secret or Function key in static files.

The browser reads `/.auth/me` for the session and sign-in hint. MSAL obtains a separate delegated API access token, using a matching cached account or silent SSO first and an explicit popup if necessary. It checks the provider directory and object ID when present, including the full Microsoft claim names ending in `/tenantid` and `/objectidentifier`. A different directory or object blocks access even when the sign-in addresses match. The address is a browser matching hint when the SWA omits the object ID. Only the API's verified tenant and object ID establish ownership. If neither is available, check the SWA claim mapping. Sign out clears the app's MSAL cache, signals other tabs and goes through `/.auth/logout`. This signs out of PosterIQ. The organization's wider Microsoft session may remain active.

### Domain and redirect checks

For each approved hostname that will serve the account-enabled site, keep both entries on the authorized client. Check them as part of domain setup. DNS alone cannot authorize an OAuth return address.

| Platform | Exact HTTPS address | Purpose |
| --- | --- | --- |
| Web | `https://<host>/.auth/login/aad/callback` | Azure Static Web Apps sign-in |
| Single-page application | `https://<host>/account-auth.html` | Browser API authorization with PKCE |

Keep the Web callback in place. The SPA page is a separate static file at the site root. Keep the existing hostname registered while it is in service. Allow the new origin in Function App CORS before switching users. Use only validated hostnames. Browser recovery drafts are local to each hostname, so save them to My Posters or export JSON before changing domains.

If Microsoft reports **AADSTS50011**, compare the exact scheme, hostname and path in the error with the SPA entry for that client. The Microsoft error may remain in the popup and never reach the app. **AADSTS9002326** indicates an incompatible client platform for browser code redemption. Verify that the return URL is a SPA entry. Keep secrets out of the browser and leave token validation enabled. A successful return still requires an API token and a successful authenticated profile response.

## 2. Entra registrations and consent

- **API registration**. Use a single-tenant registration for the Function App. Keep the registered token version. The API validates v1 and v2 access tokens independently. In **Expose an API**, use `api://<API application client ID>` and enable the delegated scope `access_as_user`.
- **Browser registration**. Use a single-tenant browser client distinct from the API. Preserve any existing Web configuration on a shared client. Add the exact staging URL `https://<staging-site>/account-auth.html` under **Authentication → Single-page application**. Add each approved host separately. Keep the SWA Web callback in place. Use authorization code with PKCE for the SPA. Leave the working Web login settings intact. The SPA requires no secret.
- In **API permissions**, grant the browser client the API's delegated `access_as_user` permission and obtain tenant consent as required. Restrict the enterprise applications to the approved user population using IT's assignment policy. Tenant membership alone may include guest accounts. Prefer separate staging registrations and storage so test tokens and data cannot be used in production.
- The Function App must accept the bearer request at the host and pass the Authorization header to Python. The HTTP bindings use Anonymous so a shared Function key is unnecessary. Python validates Microsoft RS256 signatures, lifetime, issuer, version-specific audience, tenant, user object ID, authorized browser client and exact delegated scope. Only health and public client configuration are open. No identity headers or SWA roles authorize API calls.
- The Microsoft sign-in endpoint version does not determine the API access token version. For v1 require the tenant issuer `https://sts.windows.net/<tenant-id>/`, audience `api://<api-id>`, and the approved client in `appid`. For v2 require `https://login.microsoftonline.com/<tenant-id>/v2.0`, the bare API GUID, and `azp`. Each profile uses its own tenant signing keys and requires `access_as_user`. In the host provider allow only the API's own audience values, keep the approved client and tenant restrictions, and test the issued version before cutover.

## 3. Staging Function App settings

Use **Settings → Environment variables → App settings** on the test Function App. Leave production settings untouched. For account-only testing, omit OpenAI and Document Intelligence credentials on the isolated test host. Use synthetic knowledge records. Enter values privately using Azure settings or Key Vault references.

| Setting | Value |
| --- | --- |
| `POSTERIQ_TENANT_ID` | Directory (tenant) ID matching the SWA issuer |
| `POSTERIQ_API_CLIENT_ID` | API application (client) ID, GUID only |
| `POSTERIQ_WEB_CLIENT_ID` | SPA application (client) ID |
| `POSTERIQ_STORAGE_CONNECTION_STRING` | Private staging storage connection, ideally a Key Vault reference |
| `POSTERIQ_BOOTSTRAP_PROVIDER` | `aad:<lowercase-tenant-guid>` |
| `POSTERIQ_BOOTSTRAP_SUBJECT` | Intended administrator's lowercase **user Object ID** from Entra Users in this tenant. Do not use the application ID, SWA userId or pairwise sub claim |
| `POSTERIQ_BOOTSTRAP_EMAIL` | Same user's verified sign-in address matching the token's preferred_username, falling back to upn, email and unique_name |

If the administrator cannot open Entra Users, they can confirm their own directory and object identifiers through the [authenticated SWA profile](https://learn.microsoft.com/en-us/azure/static-web-apps/user-information) after signing in. In `/.auth/me`, confirm `identityProvider` is `aad`, the correct signed-in account and tenant, and the claim whose type ends in `/objectidentifier`. Use its value privately in the bootstrap settings. Do not post the full profile response. This check aids configuration only. The API never accepts a browser-supplied profile as proof of identity.

Use private containers `posters` and `knowledge` in staging. With all three bootstrap settings present, the matching administrator’s first verified sign-in checks `posteriq-user-posters` and `posteriq-users` and creates either missing container privately using the existing application storage connection. If that connection is limited to blob operations, provision both private containers before signing in. Other identities cannot initialize missing containers. Remove the bootstrap settings after verifying the role, then confirm it persists. The existing `posters` and `knowledge` container names can be overridden with `POSTERIQ_POSTERS_CONTAINER` and `POSTERIQ_KNOWLEDGE_CONTAINER`. Use the existing curated JSON format. Disable public blob access and restrict storage credentials. Remove obsolete `POSTERIQ_KNOWLEDGE_ALLOW_ANONYMOUS_WRITES` and old knowledge-only auth settings. They have no effect.

In **Function App → CORS**, allow the exact staging site origin (scheme and host, no trailing slash). Do not use a wildcard. Allow preflight for GET, POST, PATCH, PUT and DELETE with Authorization, Content-Type and If-Match. Cross-origin cookies are unnecessary. Ensure outbound HTTPS to the Microsoft tenant's signing key endpoint. A new preview needs its own exact origin even when older previews are listed. Do not link the Function App as a managed SWA API.

## 4. Package and stage

For routine checks use the local commands below. Feature branch pushes do not start the packaging workflow. Pull requests to main, main pushes and manual runs still run packaging checks without deploying. If the manual workflow with staging inputs is available on GitHub, choose **Actions → Build Azure Functions deployment ZIP → Run workflow**, select **feature/account-integration**, and enter the test Function App HTTPS origin (no path or trailing slash). This is a public address. Never enter a token or other secret. A successful manual run provides separate **posteriq-azure-deployment** and **posteriq-staging-frontend** artifacts. Extract each outer artifact once. When the origin is omitted, only the backend is published as an artifact. The workflow still tests a disposable static bundle locally.

The backend ZIP includes the Python modules, schema, host.json and Linux dependencies. To reproduce on Linux with Python 3.12 from the repository root, run the commands below. Replace the example origin with the staging Function App's HTTPS origin before using the static bundle. The script changes only the packaged copy and rejects the existing production Function App URL. Verify the supplied origin belongs to the staging API. The source frontend retains the existing production API origin, so a bare PR preview is insufficient for isolated testing.

```bash
python scripts/build_deployment_zip.py --output deploy/posteriq-api-deploy.zip
python scripts/build_frontend_zip.py --api-origin https://staging-api.example.invalid --output deploy/posteriq-static.zip
```

Upload only the API ZIP to the staging Function App. Extract the static ZIP and publish its contents to the staging SWA with no API location. Never upload the repository ZIP. For backout, keep the previous matched frontend and Function App packages and settings, and preserve the private containers. Do not point an old anonymous backend at the new account data.

## 5. Verify bootstrap and acceptance

1. Check `GET /api/health` and `GET /api/account/config`. The latter exposes only tenant, SPA client and scope. An unauthenticated `GET /api/account/me` must return 401 with configuration in place.
2. Sign in as the intended administrator. Confirm the profile, **Super Administrator** role and **Users** link. If that identity already registered as Researcher, reload after configuring bootstrap. All three settings must match and there can be only one bootstrap administrator. After confirmation, **remove the three bootstrap settings** and verify the role persists after a restart. Switching the values cannot replace an existing Super Administrator. Recover a lost administrator through a reviewed registry recovery with a backup.
3. Sign in separately as a second test user. Verify the default Researcher cannot list users or read or modify Guidance, including direct API requests. Assign Guidance Manager, reload and exercise add, edit and delete on test records. Revoke and verify 403. Administrators may switch Researcher and Guidance Manager roles. Only the Super Administrator can assign or remove Administrator. Nobody can assign or demote a Super Administrator through the API.
4. Test manual poster saves and reopening first. Reserve live generation, article import and PDF analysis for a separate cost-approved check with test service settings. For that check, create a poster from scratch and from an article, approve text, change layouts, include a figure, run consistency review, export PNG and JSON, then save to My Posters. Reopen from another browser, update, save a copy and delete it. Try simultaneous edits. A stale version must return 409. Repeat PDF upload, review, preview and download with a synthetic file. Verify logout and a second account cannot see the first account's data even with a known poster ID.
5. Confirm the live model output, employee access policy and data retention rules before approving any later release. Never include raw tokens, keys or personal identifiers in issue reports.

## Production release

1. Confirm both parts were built from the same tested application source. Record the previous working API and website versions and preserve their separate recovery packages. Keep live credentials, directory users and registry contents out of the repository.
2. Deploy the API to the existing Function App. For manual upload, select the complete Linux build ZIP with dependencies. For [Azure Flex OneDeploy](https://learn.microsoft.com/azure/azure-functions/functions-infrastructure-as-code#deployment-package), an alternative is a source-only `released-package.zip` with a locked `requirements.txt` and remote build enabled. Check the package uses the same backend file list as `scripts/build_deployment_zip.py` and an immutable commit URL. Review the incremental template for exactly one existing app’s `/onedeploy` extension. Never deploy a source-only ZIP with remote build disabled.
3. Confirm the health and configuration responses and check the protected profile denies unsigned requests. Publish the matching Static Web App through the existing main-branch workflow. Keep the API location empty. Users with an older open tab should refresh before continuing.
4. Verify the signed-in administrator profile, Users, Guidance and My Posters using the acceptance checks above. Remove only the three temporary bootstrap settings and repeat after the configuration restart. Verify deployment and role persistence independently. A successful health response alone does not prove either.
5. If a release fails before activation, check the live API version and deployment logs before retrying. If the new UI fails after activation, keep protected routes closed while repairing or restoring a matched secure release. Preserve account containers, role audit data and drafts. Never restore anonymous access to private data.

## Data boundaries and API

- The server hashes the verified tenant-qualified provider and Entra object ID into the account key. Names and sign-in addresses are display fields. The one-time bootstrap also requires the configured address as a cross-check. Profile registration and role changes share an ETag-protected registry and audit trail at `posteriq-users/registry.json`. Protect it as personal data.
- `GET /api/account/me` registers or refreshes the profile. Administrators use `GET /api/account/users` and `PATCH /api/account/users/{id}` with a role. Manager access to `/api/knowledge` is checked against the stored role on each request. Ordinary poster generation can still use curated standards internally.
- `GET/POST /api/account/posters` lists summaries or creates an editable draft with title and draft. `GET/PUT/DELETE /api/account/posters/{id}` opens, updates or deletes. PUT and DELETE require the exact returned ETag in If-Match. Only the verified owner has access, including when the caller is an administrator. Drafts have a 25 MiB storage limit. The Builder revalidates content on open and keeps transient review results out of saved drafts.
- My Posters holds explicitly saved Builder drafts including selected figures, source notes and excerpts. Browser recovery is separate, per account in IndexedDB, and remains on the device after logout or deletion of a cloud copy. Use separate browser profiles on shared computers. Download important legacy drafts before switching versions and import the JSON under the correct account. Existing unowned browser data and older root-level PDF files are never automatically attributed to anyone.
- PDF review stores the PDF and PNG under the verified owner's prefix. These files are separate from My Posters. Article import processes the original PDF transiently. Set a storage lifecycle policy for uploaded research material according to institutional requirements.

## Local validation

Use the setup at the top of this page. Omit `--demo` for unattended browser testing. The emulator suite generates a disposable account on loopback. The integrated browser test uses the actual MSAL library with synthetic SWA and identity provider responses, signed test JWTs, the packaged site and the Function handlers. It checks PKCE, silent and popup sign-in, redirect failures before registration, token renewal, separate browser profiles, access revocation and administrator isolation. It does not run the Azure Functions host or live Entra, CORS or model services. Other browser suites use deterministic UI fixtures. No Azure secrets are needed.

```bash
python -m unittest discover -s tests -v
node --test tests/*.test.cjs
python tests/azurite_accounts.py -v
python tests/browser_integration.py -v
python tests/browser_accounts.py
python tests/browser_knowledge.py
python tests/browser_builder.py
python tests/browser_mockup.py
```

Microsoft references include [claims validation](https://learn.microsoft.com/en-us/entra/identity-platform/claims-validation), [exposing an API](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-configure-app-expose-web-apis), [MSAL single sign-on](https://learn.microsoft.com/en-us/entra/msal/javascript/browser/single-sign-on) and [Static Web Apps authentication](https://learn.microsoft.com/en-us/azure/static-web-apps/authentication-authorization).
