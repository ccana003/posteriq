"""End-to-end account navigation, recovery isolation and versioned Builder saves."""
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
import shutil
import threading

from playwright.sync_api import sync_playwright, expect

from browser_builder import QuietHandler
from browser_session import signed_in


def main():
    frontend = Path(__file__).resolve().parents[1] / 'frontend'
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(frontend)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, executable_path=shutil.which('chromium'))
            page = browser.new_page()
            errors, records = [], {}
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('dialog', lambda dialog: dialog.accept())
            session = signed_in(page)
            user = {"id": "b"*64, "email": "other@example.invalid", "role": "researcher"}
            me = {"id": session.id, "email": session.login, "role": "super_administrator"}
            session.login = None
            page.goto(base + "/builder.html")
            expect(page.locator("#accountConnect")).to_have_text("Sign in with Microsoft")
            assert page.locator("main").is_hidden()
            session.login = me["email"]
            page.evaluate("sessionStorage.interactive = '1'")
            page.reload()
            page.get_by_role('button', name="Connect Microsoft account").click()
            expect(page.locator("#accountName")).to_have_text("Sample Author")
            assert page.evaluate("window.popupOptions.prompt") == "select_account"
            assert page.evaluate("window.tokenOptions.scopes") == ["api://api/access_as_user"]
            assert page.evaluate("window.clientConfig.auth.redirectUri").endswith("/account-auth.html")
            page.evaluate("delete sessionStorage.interactive")
            assert page.locator("#usersLink").is_hidden()

            def posters(route):
                request = route.request
                assert request.headers.get("authorization") == "Bearer fixture-token"
                last = request.url.split("/")[-1]
                if request.method == "GET":
                    route.fulfill(json={"posters": list(records.values())} if last == "posters" else records[last])
                    return
                if request.method != "POST":
                    if request.headers["if-match"] != records[last]["etag"]:
                        return route.fulfill(status=409, json={})
                    if request.method == "DELETE":
                        records.pop(last)
                        return route.fulfill(json={"deleted":True})
                else:
                    last = str(len(records)+1)
                records[last] = dict(request.post_data_json, id=last,
                                     etag='"v1"' if request.method == 'POST' else '"v2"',
                                     modified_at="2026-01-01T00:00:00Z")
                route.fulfill(json=records[last])

            def users(route):
                request = route.request
                assert request.headers.get("authorization") == "Bearer fixture-token"
                if request.method == "GET":
                    return route.fulfill(json={"users":[me,user]})
                assert request.method == "PATCH" and request.url.endswith(user["id"])
                user.update(request.post_data_json)
                route.fulfill(json=user)

            page.route("**/api/account/posters**", posters)
            page.route("**/api/account/users**", users)
            title = page.locator("#posterTitle")
            page.wait_for_function("!document.querySelector('main').inert")
            title.fill("Research <example>")
            page.locator("#saveWorkspaceCopy").click()
            expect(page.locator("#builderMessage")).to_have_text("Saved to My Posters.")
            expect(page.locator("#saveStatus")).to_have_text("Saved on this browser and device")
            page.locator("#postersLink").click()
            page.get_by_role("link", name="Research <example>").click()
            expect(title).to_have_value("Research <example>")
            title.fill("Revised poster")
            page.locator("#updateWorkspace").click()
            expect(page.locator("#builderMessage")).to_have_text("Saved to My Posters.")
            assert records["1"]["draft"]["title"] == "Revised poster"
            records["1"]["etag"] = '"v3"'
            page.locator("#updateWorkspace").click()
            expect(page.locator("#builderMessage")).to_contain_text("has changed")
            page.locator("#saveWorkspaceCopy").click()
            expect(page.locator("#builderMessage")).to_have_text("Saved to My Posters.")
            assert len(records) == 2
            expect(page.locator("#saveStatus")).to_have_text("Saved on this browser and device")
            page.locator("#postersLink").click()
            page.get_by_role("button", name="Delete").first.click()
            expect(page.locator("#accountList li")).to_have_count(1)
            session.id = user["id"]
            session.login = user["email"]
            page.goto(base + "/builder.html")
            page.wait_for_function("!document.querySelector('main').inert")
            expect(title).to_have_value("")
            assert page.locator("#updateWorkspace").is_hidden()
            page.goto(base + "/users.html")
            expect(page.locator("#accountStatus")).to_contain_text("does not give you access")
            session.id, session.login, session.role = me["id"], me["email"], me["role"]
            page.reload()
            expect(page.locator("#accountList select")).to_have_count(1)
            page.locator("#accountList select").select_option("administrator")
            page.get_by_role("button", name="Save role").click()
            expect(page.locator("#listStatus")).to_contain_text("Administrator")
            assert user["role"] == "administrator"
            page.route("**/.auth/logout**", lambda route: route.fulfill(body="Signed out", content_type="text/html"))
            page.locator("#accountName").click()
            page.locator("#accountLogout").click()
            page.wait_for_url("**/.auth/logout**")
            assert page.evaluate("sessionStorage.cleared") == "true"
            assert not errors, errors
            browser.close()
            print("Account sign-in, profile, logout, role changes, cloud CRUD, conflict and recovery isolation passed.")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
