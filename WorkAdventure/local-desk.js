WA.onInit().then(() => {
    let action;
    let visit = 0;
    const panels = new Set();
    function leave() {
        visit++;
        action?.remove();
        action = undefined;
        for (const panel of panels) panel.close();
        panels.clear();
    }
    async function open(url, current) {
        const panel = await WA.nav.openCoWebSite(url, false, "fullscreen");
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
            const current = visit;
            let opening = false;
            action = WA.ui.displayActionMessage({
                message: "Press SPACE to open UniDesk",
                callback: async () => {
                    if (opening || panels.size || visit !== current) return;
                    opening = true;
                    try {
                        await open("http://localhost:18773/", current);
                        if (visit === current) await open("http://localhost:18774/vnc.html?autoconnect=1&resize=scale", current);
                        if (visit === current) await open("http://localhost:18778/", current);
                    } finally {
                        opening = false;
                    }
                }
            });
        });
        WA.room.onLeaveLayer(layer).subscribe(leave);
    }
});
