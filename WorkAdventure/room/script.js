WA.onInit().then(() => {
    let action;
    const panels = new Set();
    let visit = 0;
    function leave() {
        visit++;
        action?.remove();
        action = undefined;
        for (const panel of panels) panel.close();
        panels.clear();
    }
    async function open(url, current) {
        const panel = await WA.nav.openCoWebSite(url.href, false, "fullscreen");
        if (visit === current) {
            panels.add(panel);
        } else {
            panel.close();
        }
    }
    for (let desk = 1; desk <= 21; desk++) {
        const layer = "user-" + desk;
        WA.room.onEnterLayer(layer).subscribe(() => {
            leave();
            if (!WA.player.tags.includes("hacking")) return;
            const current = visit;
            let opening = false;
            function prompt(message) {
                action = WA.ui.displayActionMessage({message, callback: connect});
            }
            async function connect() {
                if (opening || panels.size || visit !== current) return;
                opening = true;
                try {
                    const token = WA.player.userRoomToken;
                    const auth = new URL("/extensions/getNoVNCPassword/", window.location.origin);
                    auth.searchParams.set("token", token);
                    const reply = await fetch(auth, {cache: "no-store"});
                    if (!reply.ok) throw new Error("SUASecLab could not authorize this workstation");
                    const viewer = new URL("/websockify/index.html", auth);
                    viewer.search = new URLSearchParams({
                        path: WA.player.id,
                        password: await reply.text(),
                        service: "noVNC",
                        token
                    });
                    if (visit !== current) return;
                    const flags = new URL("/ctf/", auth);
                    flags.searchParams.set("token", token);
                    await open(flags, current);
                    if (visit === current) await open(viewer, current);
                } catch {
                    if (visit === current) {
                        for (const panel of panels) panel.close();
                        panels.clear();
                        action?.remove();
                        prompt("Workstation unavailable. Press SPACE to retry.");
                    }
                } finally {
                    opening = false;
                }
            }
            prompt("Press SPACE to open your UniDesk workstation");
        });
        WA.room.onLeaveLayer(layer).subscribe(leave);
    }
});
