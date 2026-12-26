# -*- coding: utf-8 -*-
"""
随机点名器
音效：独立线程,winsound.SND_MEMORY,不阻塞ui,失败静默
仅点名完成后播放"叮咚"提示音，滚动时静音
关闭主窗口 = 隐藏到后台，悬浮球继续运行
shage nb
"""
import os
import sys
import json
import math
import struct
import random
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

DATA_FILE = os.path.join(os.path.expanduser("~"), ".random_name_picker.json")
FONT = "微软雅黑"

#noice
class SoundPlayer:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self._available = False
        self._winsound = None
        if sys.platform == "win32":
            try:
                import winsound
                self._winsound = winsound
                self._available = True
            except Exception:
                self._available = False

    @staticmethod
    def _tone(freq, duration, volume=0.35, sr=22050):
        n = max(1, int(sr * duration))
        fade_n = max(1, int(sr * min(0.004, duration * 0.2)))
        w = 2 * math.pi * freq
        samples = []
        for i in range(n):
            s = math.sin(w * i / sr)
            if i < fade_n:
                env = i / fade_n
            elif i >= n - fade_n:
                env = (n - 1 - i) / fade_n
            else:
                env = 1.0
            samples.append(int(s * env * volume * 32767))
        return samples

    @staticmethod
    def _build_wav(parts, sr=22050):
        flat = []
        for p in parts:
            if isinstance(p, list):
                flat.extend(p)
            else:
                flat.append(p)
        data = struct.pack("<%dh" % len(flat), *flat)
        header = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE"
        header += b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, sr, sr * 2, 2, 16)
        header += b"data" + struct.pack("<I", len(data))
        return header + data

    def _play(self, wav_bytes):
        if not self.enabled or not self._available:
            return
        ws = self._winsound

        def _run():
            try:
                ws.PlaySound(wav_bytes, ws.SND_MEMORY)
            except Exception:
                pass

        threading.Thread(target=_run, daemon=True).start()

    #提示音
    def play_finish(self):
        sr = 22050
        silence = [0] * int(sr * 0.04)
        first = self._tone(880, 0.12, 0.40, sr)       # A5
        second = self._tone(1318.5, 0.15, 0.40, sr)   # E6
        wav = self._build_wav([first, silence, second], sr)
        self._play(wav)

    def test_finish(self):
        self.play_finish()


#悬浮球
class FloatingBall:
    def __init__(self, app, size=64):
        self.app = app
        self.size = size
        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)

        self.transparent = "#ff00fe"
        self.normal_color = "#4a90e2"
        self.hover_color = "#357abd"

        if sys.platform == "win32":
            self.win.configure(bg=self.transparent)
            try:
                self.win.wm_attributes("-transparentcolor", self.transparent)
            except Exception:
                pass
            canvas_bg = self.transparent
        else:
            canvas_bg = "#f0f0f0"

        self.canvas = tk.Canvas(
            self.win, width=size, height=size,
            bg=canvas_bg, highlightthickness=0, cursor="hand2"
        )
        self.canvas.pack()

        self.oval = self.canvas.create_oval(
            3, 3, size - 3, size - 3,
            fill=self.normal_color, outline="#2a6fb0", width=2
        )
        self.canvas.create_text(
            size / 2, size / 2, text="点",
            fill="white", font=(FONT, 22, "bold")
        )

        sw = self.win.winfo_screenwidth()
        sh = self.win.winfo_screenheight()
        self.win.geometry(f"{size}x{size}+{sw - size - 60}+{sh - size - 160}")

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_motion)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<Button-3>", self.on_right_click)
        self.canvas.bind("<Enter>", lambda e: self.canvas.itemconfig(self.oval, fill=self.hover_color))
        self.canvas.bind("<Leave>", lambda e: self.canvas.itemconfig(self.oval, fill=self.normal_color))

        self._drag = None
        self._moved = False

    def on_press(self, event):
        self._drag = (event.x_root, event.y_root,
                      self.win.winfo_x(), self.win.winfo_y())
        self._moved = False

    def on_motion(self, event):
        if not self._drag:
            return
        sx, sy, wx, wy = self._drag
        dx, dy = event.x_root - sx, event.y_root - sy
        if abs(dx) > 4 or abs(dy) > 4:
            self._moved = True
        self.win.geometry(f"+{wx + dx}+{wy + dy}")

    def on_release(self, event):
        if not self._moved:
            self.app.on_ball_click()
        self._drag = None

    def on_right_click(self, event):
        menu = tk.Menu(self.win, tearoff=0)
        menu.add_command(label="开始点名", command=self.app.on_ball_click)
        menu.add_separator()
        menu.add_command(label="显示主窗口", command=self.app.show_window)
        menu.add_command(label="隐藏主窗口", command=self.app.hide_window)
        menu.add_separator()
        menu.add_command(label="退出程序", command=self.app.quit_app)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

#main
class NamePickerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("随机点名器")
        self.root.geometry("800x520")
        self.root.minsize(740, 480)
        self.root.configure(bg="#ffffff")
        if sys.platform == "win32":
            try:
                self.root.attributes("-toolwindow", True)
            except Exception:
                pass

        self.names = []
        self.picked = set()
        self.rolling = False
        self._sound_on = True
        self._no_repeat = False

        self.load_data()

        self.no_repeat = tk.BooleanVar(value=self._no_repeat)
        self.sound_var = tk.BooleanVar(value=self._sound_on)
        self.result_var = tk.StringVar(value="准备就绪")
        self.count_var = tk.StringVar(value="名单管理（0 人）")

        self.sound = SoundPlayer(enabled=self._sound_on)

        self.build_ui()
        self.refresh_list()

        self.ball = FloatingBall(self)
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)

#ui
    def build_ui(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass

        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        #左
        left = ttk.Frame(main, width=252)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)

        ttk.Label(left, textvariable=self.count_var,
                  font=(FONT, 11, "bold")).pack(anchor="w", pady=(0, 8))

        add_row = ttk.Frame(left)
        add_row.pack(fill="x", pady=(0, 8))
        self.entry = ttk.Entry(add_row, font=(FONT, 10))
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda e: self.add_name())
        ttk.Button(add_row, text="添加", width=5,
                   command=self.add_name).pack(side="left", padx=(4, 0))

        list_wrap = tk.Frame(left, bg="#d5dde5")
        list_wrap.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(
            list_wrap, font=(FONT, 11), activestyle="none",
            selectmode="extended", relief="flat", bd=0, highlightthickness=0,
            bg="#ffffff", fg="#2c3e50",
            selectbackground="#a8d0f0", selectforeground="#1a3a55"
        )
        sb = ttk.Scrollbar(list_wrap, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        self.listbox.pack(side="left", fill="both", expand=True, padx=1, pady=1)
        sb.pack(side="right", fill="y")

        btn_row = ttk.Frame(left)
        btn_row.pack(fill="x", pady=(8, 0))
        ttk.Button(btn_row, text="删除", command=self.delete_selected).pack(side="left", fill="x", expand=True)
        ttk.Button(btn_row, text="清空", command=self.clear_names).pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(btn_row, text="导入", command=self.import_names).pack(side="left", fill="x", expand=True)

        #右
        right = ttk.Frame(main)
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))

        card = tk.Frame(right, bg="#eaf3fb", highlightthickness=1,
                        highlightbackground="#cfe2f3")
        card.pack(fill="both", expand=True)

        self.result_label = tk.Label(
            card, textvariable=self.result_var,
            font=(FONT, 46, "bold"), fg="#2c3e50", bg="#eaf3fb"
        )
        self.result_label.pack(fill="both", expand=True)

        self.pick_btn = tk.Button(
            right, text="开 始 点 名", font=(FONT, 16, "bold"),
            bg="#4a90e2", fg="white", activebackground="#357abd",
            activeforeground="white", disabledforeground="white",
            relief="flat", bd=0, cursor="hand2", command=self.start_pick
        )
        self.pick_btn.pack(fill="x", pady=(12, 8), ipady=10)

        opt_row = ttk.Frame(right)
        opt_row.pack(fill="x")
        ttk.Checkbutton(opt_row, text="不重复点名",
                        variable=self.no_repeat).pack(side="left")
        ttk.Checkbutton(opt_row, text="结束提示音",
                        variable=self.sound_var,
                        command=self._sync_sound).pack(side="left", padx=(12, 0))
        self.test_btn = ttk.Button(opt_row, text="试听",
                                   command=self._test_sound, width=5)
        self.test_btn.pack(side="left", padx=(6, 0))
        ttk.Button(opt_row, text="重置记录",
                   command=self.reset_picked).pack(side="right")

        if not self.sound._available:
            self.test_btn.config(state="disabled")
            tip_text = "当前平台不支持音效（仅 Windows 有效）"
        else:
            tip_text = "提示：本程序由棍母与猫鲨共同开发!!!"

        tip = tk.Label(
            right, text=tip_text,
            font=(FONT, 9), fg="#95a5a6", bg="#ffffff"
        )
        tip.pack(fill="x", pady=(6, 0))

    def _sync_sound(self):
        self.sound.enabled = bool(self.sound_var.get())
        self.save_data()

    def _test_sound(self):
        if not self.sound._available:
            messagebox.showinfo("提示", "当前平台不支持音效")
            return
        was_enabled = self.sound.enabled
        self.sound.enabled = True
        self.sound.test_finish()
        self.sound.enabled = was_enabled

 #名单操作
    def add_name(self):
        text = self.entry.get().strip()
        if not text:
            return
        for part in text.replace("，", ",").replace("、", ",").split(","):
            part = part.strip()
            if part and part not in self.names:
                self.names.append(part)
        self.entry.delete(0, "end")
        self.refresh_list()
        self.save_data()

    def delete_selected(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        for i in reversed(sel):
            name = self.names[i]
            self.picked.discard(name)
            del self.names[i]
        self.refresh_list()
        self.save_data()

    def clear_names(self):
        if not self.names:
            return
        if messagebox.askyesno("确认", "确定要清空全部名单吗？"):
            self.names = []
            self.picked = set()
            self.refresh_list()
            self.save_data()
            self.result_var.set("准备就绪")

    def import_names(self):
        path = filedialog.askopenfilename(
            title="选择名单文件（每行一个，或用逗号分隔）",
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")]
        )
        if not path:
            return

        lines = None
        for enc in ("utf-8-sig", "utf-8", "gbk"):
            try:
                with open(path, "r", encoding=enc) as f:
                    lines = f.read().splitlines()
                break
            except UnicodeDecodeError:
                continue
            except Exception as e:
                messagebox.showerror("错误", f"读取失败：{e}")
                return
        if lines is None:
            messagebox.showerror("错误", "无法识别文件编码")
            return

        added = 0
        for line in lines:
            line = line.strip()
            if not line:
                continue
            for part in line.replace("，", ",").replace("、", ",").replace("\t", ",").split(","):
                part = part.strip()
                if part and part not in self.names:
                    self.names.append(part)
                    added += 1
        self.refresh_list()
        self.save_data()
        messagebox.showinfo("导入完成", f"成功导入 {added} 个名字")

    def reset_picked(self):
        if not self.picked:
            return
        self.picked = set()
        self.refresh_list()
        self.save_data()

    def refresh_list(self):
        self.listbox.delete(0, "end")
        for name in self.names:
            self.listbox.insert("end", name)
        for i, name in enumerate(self.names):
            self.listbox.itemconfig(
                i, fg="#c0c8d0" if name in self.picked else "#2c3e50"
            )
        self.count_var.set(f"名单管理（共 {len(self.names)} 人）")

    #点名
    def get_pool(self):
        if self.no_repeat.get():
            return [n for n in self.names if n not in self.picked]
        return list(self.names)

    def start_pick(self):
        if self.rolling:
            return
        pool = self.get_pool()
        if not pool:
            if self.names and self.no_repeat.get():
                messagebox.showinfo("提示", "所有人都已经点过啦！\n可以点击「重置记录」重新开始。")
            else:
                messagebox.showwarning("提示", "请先录入名单")
            return

        self.rolling = True
        self.pick_btn.config(state="disabled", text="点 名 中 ...")
        self.result_label.config(fg="#2c3e50")
        self._roll(pool, 0)

    def _roll(self, pool, step):
        if not self.rolling:
            return
        if step >= 31:
            self._finish(pool)
            return

        prev = self.result_var.get()
        new_name = random.choice(pool)
        if len(pool) > 1 and new_name == prev:
            others = [n for n in pool if n != prev]
            new_name = random.choice(others)
        self.result_var.set(new_name)


        if step < 15:
            delay = 30
        else:
            delay = 30 + int((step - 14) ** 2 * 0.8)
        self.root.after(delay, lambda: self._roll(pool, step + 1))

    def _finish(self, pool):
        self.rolling = False
        final = random.choice(pool)
        self.result_var.set(final)
        self.pick_btn.config(state="normal", text="开 始 点 名")

        if self.sound_var.get():
            self.sound.play_finish()

        if self.no_repeat.get():
            self.picked.add(final)
            self.refresh_list()
            self.save_data()

        self.result_label.config(fg="#e74c3c")
        self.root.after(1200, lambda: self.result_label.config(fg="#2c3e50"))

    # 窗口and悬浮球
    def on_ball_click(self):
        if self.rolling:
            return
        self.show_window()
        self.start_pick()

    def show_window(self):
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(150, self._cancel_topmost)
            self.root.focus_force()
        except Exception:
            pass

    def _cancel_topmost(self):
        try:
            self.root.attributes("-topmost", False)
        except Exception:
            pass

    def hide_window(self):
        self.root.withdraw()

    def quit_app(self):
        self.save_data()
        try:
            self.root.destroy()
        except Exception:
            pass

    #数据持久化
    def save_data(self):
        try:
            with open(DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "names": self.names,
                        "picked": list(self.picked),
                        "sound_on": bool(self.sound_var.get()),
                        "no_repeat": bool(self.no_repeat.get()),
                    },
                    f, ensure_ascii=False
                )
        except Exception:
            pass

    def load_data(self):
        if not os.path.exists(DATA_FILE):
            return
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.names = data.get("names", [])
            self.picked = set(data.get("picked", []))
            self._sound_on = data.get("sound_on", True)
            self._no_repeat = data.get("no_repeat", False)
        except Exception:
            pass

def main():
    try:
        root = tk.Tk()
        app = NamePickerApp(root)
        root.mainloop()
    except Exception as e:
        import traceback
        traceback.print_exc()
        try:
            messagebox.showerror("启动失败", f"程序启动失败：\n{e}")
        except Exception:
            pass


if __name__ == "__main__":
    main()