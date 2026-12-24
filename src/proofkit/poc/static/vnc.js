// Klien noVNC: WebSocket same-origin ke /websockify (Nginx → websockify → x11vnc lokal).
export function connectScreen(target, onStatus) {
  let rfb = null;

  async function connect() {
    let RFB;
    try {
      ({ default: RFB } = await import("/novnc/core/rfb.js"));
    } catch {
      onStatus("noVNC tidak tersedia (hanya di container)", false);
      return;
    }
    rfb?.disconnect();
    target.replaceChildren();
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    rfb = new RFB(target, `${scheme}://${location.host}/websockify`);
    rfb.scaleViewport = true;
    rfb.resizeSession = false;
    rfb.addEventListener("connect", () => onStatus("terhubung", true));
    rfb.addEventListener("disconnect", (event) =>
      onStatus(event.detail.clean ? "terputus" : "koneksi gagal", false),
    );
    onStatus("menghubungkan…", false);
  }

  connect();
  return { reconnect: connect };
}
