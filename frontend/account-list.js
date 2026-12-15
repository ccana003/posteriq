(() => {
    const {ready, json, roles} = PosterAccount;
    const users = document.querySelector("main").dataset.access === "users";
    const list = document.getElementById("accountList");
    const status = document.getElementById("listStatus");
    const search = document.getElementById("accountSearch");
    let items = [], me;
    const element = (tag, text) => {
        const node = document.createElement(tag);
        node.textContent = text;
        return node;
    };

    function userRow(user) {
        const row = document.createElement("li");
        const info = document.createElement("div");
        const name = user.name || user.email || "Account " + user.id.slice(0, 10);
        info.append(element("strong", name), element("small", user.name && user.email || user.id.slice(0, 10)));
        row.append(info);
        if (user.role === "super_administrator" || (user.role === "administrator" && me.role !== "super_administrator")) {
            row.append(element("span", roles[user.role]));
            return row;
        }
        const select = document.createElement("select");
        select.setAttribute("aria-label", "Role for " + name);
        for (const role of ["researcher", "guidance_manager", ...(me.role === "super_administrator" ? ["administrator"] : [])]) {
            select.add(new Option(roles[role], role));
        }
        select.value = user.role;
        const save = element("button", "Save role");
        save.disabled = true;
        select.onchange = () => { save.disabled = select.value === user.role; };
        save.onclick = async () => {
            save.disabled = select.disabled = true;
            try {
                const updated = await json("/account/users/" + user.id, "PATCH", {role: select.value});
                user.role = updated.role;
                status.textContent = "Updated " + name + " to " + roles[user.role] + ".";
            } catch (error) {
                select.value = user.role;
                status.textContent = error.message;
            } finally { select.disabled = false; }
        };
        row.append(select, save);
        return row;
    }

    function posterRow(poster) {
        const row = document.createElement("li");
        const info = document.createElement("div");
        const open = element("a", poster.title);
        open.href = "builder.html?workspace=" + encodeURIComponent(poster.id);
        info.append(open, element("small", "Updated " + new Date(poster.modified_at).toLocaleString()));
        const remove = element("button", "Delete");
        remove.className = "delete-poster";
        remove.onclick = async () => {
            if (!confirm('Delete “' + poster.title + '” from My Posters?')) return;
            remove.disabled = true;
            try {
                await json("/account/posters/" + poster.id, "DELETE", undefined, poster.etag);
                items = items.filter(item => item.id !== poster.id);
                render();
                status.textContent = "Poster deleted from My Posters.";
            } catch (error) { status.textContent = error.message; remove.disabled = false; }
        };
        row.append(info, remove);
        return row;
    }

    function render() {
        const query = search.value.trim().toLowerCase();
        const found = items.filter(item => (users ? [item.name, item.email].join(" ") : item.title)
            .toLowerCase().includes(query));
        status.textContent = found.length ? "" : query ? "No matches." : users
            ? "No accounts found." : "No saved posters yet. In the Builder, choose Save to My Posters.";
        list.replaceChildren(...found.map(users ? userRow : posterRow));
    }

    ready.then(async user => {
        if (document.querySelector("main").hidden) return;
        me = user;
        try {
            const key = users ? "users" : "posters";
            items = (await json("/account/" + key))[key];
            search.oninput = render;
            render();
        } catch (error) { status.textContent = error.message; }
    });
})();
