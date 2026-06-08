from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from aiva import AivaLive, AivaUI, AivaTerminal, create_image
import threading, time, os, asyncio
from pystray import Icon, MenuItem, Menu
from PIL import Image, ImageDraw
import base64
from typing import Dict, Any

app = FastAPI(title="AI Brain Server")
AIVA: AivaLive | Any = None


def create_image():
    image = Image.open("assets/images/aira_logo.png")
    return image

def main():
    global AIVA
    ui = AivaUI("assets/images/aira_logo.png")
    AIVA = AivaLive(ui)
    ui.AIVA = AIVA

    # ui.root.withdraw()
    
    def show_window(icon, item):
        ui.root.after(0, ui.root.deiconify)

    def hide_window(icon, item):
        ui.root.after(0, ui.root.withdraw)

    def quit_app(icon, item):
        icon.stop()
        ui.root.quit()
        os._exit(0)
    
    def open_terminal(icon, item):
        if AIVA.terminal is None:
            def create():
                terminal = AivaTerminal(ui.root, ui.AIVA)
                terminal.win.protocol("WM_DELETE_WINDOW", on_terminal_close)
                AIVA.terminal = terminal
            ui.root.after(0, create)

    # 🟢 TRAY ICON
    def run_tray():
        def get_menu():
            return Menu(
                MenuItem(lambda item: f"Status: {AIVA.connection_status}", None, enabled=False),
                Menu.SEPARATOR,
                MenuItem("Open AIVA", show_window),
                MenuItem("Hide AIVA", hide_window),
                MenuItem("Terminal", open_terminal),
                MenuItem("Exit", quit_app),
            )

        icon = Icon(
            "AIVA",
            create_image(),
            menu=get_menu()
        )

        # auto refresh menu periodically
        def refresh():
            while True:
                icon.title = f"AIVA - {AIVA.connection_status}"
                icon.update_menu()
                time.sleep(1)  # update every 1 second

        threading.Thread(target=refresh, daemon=True).start()
        icon.run()
    
    def on_close():
        ui.root.withdraw()
    
    def on_terminal_close():
        print("CLOSING TERMINAL")
        AIVA.terminal.win.destroy()
        AIVA.terminal = None
    
    
    def runner():
        ui.wait_for_api_key()
        
        try:
            asyncio.run(AIVA.run())
        except KeyboardInterrupt:
            print("\n🔴 Shutting down...")

    ui.root.protocol("WM_DELETE_WINDOW", on_close)

    threading.Thread(target=runner, daemon=True).start()
    threading.Thread(target=run_tray, daemon=True).start()

    open_terminal(None, None)
    ui.root.mainloop()
# main()

threading.Thread(target=main, daemon=True).start()
@app.websocket("/aiva/api")
async def websocket_endpoint(websocket: WebSocket):
    global AIVA
    print("STARTING....")
    await websocket.accept()
    print("CONNECTED.")
    AIVA.websocket = websocket
    try:
        while True:
            # Receive data from client
            data: Dict[str, Any] = await websocket.receive_json()
            AIVA.device = "MOBILE"
            msg_type = data.get("type")

            if msg_type == "text":
                text = data["text"]
                await AIVA.send_text(text)

            elif msg_type == "audio":
                audio_chunk = base64.b64decode(data["data"])
                if audio_chunk:
                    # print(data["data"])
                    try:
                        await AIVA.out_queue.put({"data": audio_chunk, "mime_type": "audio/pcm"})
                        # AIVA.audio_in_queue.put_nowait(audio_chunk)
                    except:
                        pass
                

    except WebSocketDisconnect:
        print("Client disconnected")

# ui.root.mainloop()