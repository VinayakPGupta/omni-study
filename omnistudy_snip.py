import os
import json
import base64
import ctypes
import threading
import tkinter as tk
from io import BytesIO
from pathlib import Path
from datetime import datetime

import keyboard
import requests
from PIL import ImageGrab
from dotenv import load_dotenv

# Fix Windows DPI scaling so the snip rectangle matches the actual pixels
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# ---------------- CONFIG ----------------
HOTKEY = "ctrl+shift+s"
MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
]
BANK_FILE = Path("omnistudy_bank.json")
DEBUG_SNIP = Path("last_snip.png")   # Lets you verify the exact image sent
THEME_RED = "#ff2a2a"
BG_BLACK = "#000000"
SURFACE = "#0a0a0a"
# ----------------------------------------

load_dotenv()
API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

def ask_gemini(png_bytes: bytes) -> str:
    if not API_KEY:
        return "Error: GEMINI_API_KEY not found in .env file."

    b64 = base64.b64encode(png_bytes).decode("utf-8")
    prompt = (
        "Read the exact question shown in this image and solve it accurately.\n"
        "Format strictly as:\n"
        "TOPIC: [Exact Subject & Topic, e.g., Math - Trigonometry]\n"
        "CONCEPTS: [2-4 comma-separated key concepts]\n"
        "ANSWER: [Short direct final answer]\n"
        "STEPS:\n[Clean step-by-step explanation using plain math symbols like →, ², ₃, √ instead of raw LaTeX]"
    )
    payload = {
        "contents": [{
            "parts": [
                {"inline_data": {"mime_type": "image/png", "data": b64}},
                {"text": prompt}
            ]
        }]
    }

    last_err = ""
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={API_KEY}"
        try:
            print(f"[OmniStudy] Trying {model}...")
            res = requests.post(url, json=payload, timeout=15)
            data = res.json()
            if "error" in data:
                last_err = f"{model}: {data['error'].get('message', data['error'])}"
                print(f"[OmniStudy] {last_err}")
                continue
            print(f"[OmniStudy] Answered by {model}")
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except Exception as e:
            last_err = f"{model}: {e}"
            print(f"[OmniStudy] {last_err}")
            continue

    return f"All models busy/timed out. Last error: {last_err}"

def save_to_bank(text: str):
    bank = json.loads(BANK_FILE.read_text(encoding="utf-8")) if BANK_FILE.exists() else []
    bank.append({"timestamp": datetime.now().isoformat(), "content": text})
    BANK_FILE.write_text(json.dumps(bank, indent=2, ensure_ascii=False), encoding="utf-8")

def show_thinking_and_result(png_bytes: bytes):
    win = tk.Tk()
    win.title("OmniStudy Answer")
    win.geometry("560x480")
    win.configure(bg=BG_BLACK, highlightbackground=THEME_RED, highlightthickness=2)
    win.attributes("-topmost", True)

    header = tk.Frame(win, bg=BG_BLACK)
    header.pack(fill="x", padx=12, pady=(10, 4))
    tk.Label(header, text="⚡ OMNISTUDY", fg=THEME_RED, bg=BG_BLACK, font=("Consolas", 12, "bold")).pack(side="left")

    btn_frame = tk.Frame(header, bg=BG_BLACK)
    btn_frame.pack(side="right")

    status_var = {"text": "", "done": False, "dots": 0}

    def on_save():
        if status_var["done"]:
            save_to_bank(status_var["text"])
            save_btn.config(text="⭐ Saved", state="disabled")

    def on_copy():
        if status_var["done"]:
            win.clipboard_clear()
            win.clipboard_append(status_var["text"])
            copy_btn.config(text="Copied!")

    copy_btn = tk.Button(btn_frame, text="Copy", command=on_copy, bg=SURFACE, fg=THEME_RED,
                         relief="solid", bd=1, font=("Consolas", 9, "bold"), padx=8, state="disabled")
    copy_btn.pack(side="left", padx=4)

    save_btn = tk.Button(btn_frame, text="⭐ Save", command=on_save, bg=SURFACE, fg=THEME_RED,
                         relief="solid", bd=1, font=("Consolas", 9, "bold"), padx=8, state="disabled")
    save_btn.pack(side="left", padx=4)

    text_box = tk.Text(
        win, wrap="word", bg=SURFACE, fg="#f5f5f5", insertbackground=THEME_RED,
        font=("Segoe UI", 10), relief="flat", padx=12, pady=10
    )
    text_box.pack(fill="both", expand=True, padx=12, pady=(4, 12))

    # Thinking animation loop
    def animate_thinking():
        if status_var["done"]:
            return
        dots = "." * ((status_var["dots"] % 3) + 1)
        status_var["dots"] += 1
        text_box.config(state="normal")
        text_box.delete("1.0", "end")
        text_box.insert("1.0", f"⚡ Scanning image & thinking{dots}\n\n(Saved preview to last_snip.png)")
        text_box.config(state="disabled")
        win.after(400, animate_thinking)

    def fetch_answer():
        answer = ask_gemini(png_bytes)
        status_var["text"] = answer
        status_var["done"] = True
        def update_ui():
            text_box.config(state="normal")
            text_box.delete("1.0", "end")
            text_box.insert("1.0", answer)
            text_box.config(state="disabled")
            copy_btn.config(state="normal")
            save_btn.config(state="normal")
        win.after(0, update_ui)

    animate_thinking()
    threading.Thread(target=fetch_answer, daemon=True).start()
    win.bind("<Escape>", lambda e: win.destroy())
    win.mainloop()

def start_snip_overlay():
    # Grab primary screen cleanly so coordinates match 1:1
    full_img = ImageGrab.grab()

    root = tk.Tk()
    root.attributes("-fullscreen", True)
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.35)
    root.configure(bg="black", cursor="cross")

    canvas = tk.Canvas(root, bg="black", highlightthickness=0, cursor="cross")
    canvas.pack(fill="both", expand=True)

    state = {"start_x": 0, "start_y": 0, "rect": None}

    def on_press(e):
        state["start_x"], state["start_y"] = e.x_root, e.y_root
        state["rect"] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline=THEME_RED, width=2)

    def on_drag(e):
        if state["rect"]:
            canvas.coords(state["rect"], state["start_x"], state["start_y"], e.x_root, e.y_root)

    def on_release(e):
        x1, y1 = min(state["start_x"], e.x_root), min(state["start_y"], e.y_root)
        x2, y2 = max(state["start_x"], e.x_root), max(state["start_y"], e.y_root)
        root.destroy()

        if x2 - x1 < 15 or y2 - y1 < 15:
            return

        cropped = full_img.crop((x1, y1, x2, y2))
        cropped.save(DEBUG_SNIP, format="PNG")   # Save so you can check the crop if needed
        buf = BytesIO()
        cropped.save(buf, format="PNG")
        show_thinking_and_result(buf.getvalue())

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    root.bind("<Escape>", lambda e: root.destroy())
    root.mainloop()

def trigger():
    threading.Thread(target=start_snip_overlay, daemon=True).start()

if __name__ == "__main__":
    print(f"OmniStudy running in background. Press [{HOTKEY}] to snip.")
    keyboard.add_hotkey(HOTKEY, trigger)
    keyboard.wait()