/// <reference path="../node_modules/@workadventure/iframe-api-typings/iframe_api.d.ts" />

// Walking near the TCM desk  shows a "Press SPACE" text that
// opens ALL THREE UniDesk stations at once (help desk + CTF + terminal).
const UNIDESK_APP  = "http://localhost:18773/"; // Help desk  (VM :8001)
const UNIDESK_CTF  = "http://localhost:18779/"; // Capture the flag (VM :8002)
const UNIDESK_TERM = "http://localhost:6080/vnc.html?autoconnect=true&resize=scale&reconnect=true"; // VM console (noVNC)

let unideskMsg;

WA.room.onEnterZone("unidesk", () => {
    unideskMsg = WA.ui.displayActionMessage({
        message: "Press SPACE to open UniDesk ",
        callback: () => {
            WA.nav.openCoWebSite(UNIDESK_APP, false, "");
            WA.nav.openCoWebSite(UNIDESK_CTF, false, "");
            WA.nav.openCoWebSite(UNIDESK_TERM, false, "");
        },
    });
});

WA.room.onLeaveZone("unidesk", () => {
    if (unideskMsg) {
        unideskMsg.remove();
        unideskMsg = undefined;
    }
});
