/* Local-only development workspace; no authentication or cloud persistence. */
window.PosterWorkspace = (() => {
    async function run(mode, operation) {
        const db = await new Promise((resolve,reject)=>{
            const r=indexedDB.open("posteriq-workspace-preview",1);
            r.onupgradeneeded=()=>r.result.createObjectStore("posters",{keyPath:"id"});
            r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);
        });
        try { return await new Promise((resolve,reject)=>{
            const tx=db.transaction("posters",mode);
            const request=operation(tx.objectStore("posters"));
            tx.oncomplete=()=>resolve(request.result);
            tx.onabort=tx.onerror=()=>reject(tx.error||new Error("Workspace storage failed"));
        }); } finally {db.close();}
    }
    return {
        saveCopy: (draft,thumbnail)=>run("readwrite",s=>s.add({id:crypto.randomUUID(),title:draft.title||"Untitled poster",modified:new Date().toISOString(),draft,thumbnail})),
        get: id=>run("readonly",s=>s.get(id)),
        update: (id,draft,thumbnail)=>run("readwrite",s=>{
            const request=s.get(id);
            request.onsuccess=()=>{
                if(!request.result){s.transaction.abort();return;}
                s.put({id,title:draft.title||"Untitled poster",modified:new Date().toISOString(),draft,thumbnail:thumbnail ?? request.result.thumbnail});
            };
            return request;
        }),
        list: ()=>run("readonly",s=>s.getAll()),
        remove: id=>run("readwrite",s=>s.delete(id))
    };
})();