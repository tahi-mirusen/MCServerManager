import glob
import gzip
import json
import os
import platform
import queue
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, scrolledtext, ttk
import urllib.parse
import urllib.request
import webbrowser
import zipfile

APP_VERSION = "2.0.0"
GITHUB_REPO = "tahi-mirusen/MCServerManager"
CONFIG_FILE = os.path.join(os.path.expanduser("~"), ".mc_server_manager.json")


class ScrollableTab(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(
            self, orient="vertical", command=self.canvas.yview
        )
        self.inner = tk.Frame(self.canvas)
        self.inner.bind(
            "<Configure>",
            lambda e: self.canvas.configure(
                scrollregion=self.canvas.bbox("all")
            ),
        )
        self.win_id = self.canvas.create_window(
            (0, 0), window=self.inner, anchor="nw"
        )
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfig(self.win_id, width=e.width),
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")


class MCServerManagerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(f"MCServerManager v{APP_VERSION}")

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        win_w = min(560, int(sw * 0.78))
        win_h = min(540, int(sh * 0.78))
        self.root.geometry(f"{win_w}x{win_h}+40+40")

        self.process = None
        self.manual_stop = False
        self.log_queue = queue.Queue()
        self.cfg = self._load_config()

        self._build_ui()
        self._poll_logs()
        self._poll_resources()
        self._scheduled_restart_loop()
        self.load_properties(silent=True)
        self.refresh_mods_list()
        self.check_app_update(silent=True)

    def _is_win(self):
        return platform.system() == "Windows"

    def _curl_bin(self):
        return "curl.exe" if self._is_win() else "curl"

    def _open_path(self, path: str):
        if not os.path.isdir(path):
            return
        sys_name = platform.system()
        if sys_name == "Windows":
            os.startfile(path)
        elif sys_name == "Darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])

    def _load_config(self):
        default_dir = os.path.join(
            os.path.expanduser("~"), "Desktop", "mc_1_12_2_forge_server"
        )
        default_script = "start.bat" if self._is_win() else "start.sh"
        defaults = {
            "server_dir": default_dir,
            "script_path": os.path.join(default_dir, default_script),
            "auto_restart": False,
            "restart_hours": "0",
        }
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    defaults.update(json.load(f))
            except Exception:
                pass
        return defaults

    def _save_config(self):
        data = {
            "server_dir": self.dir_var.get(),
            "script_path": self.bat_var.get(),
            "auto_restart": self.auto_restart_var.get(),
            "restart_hours": self.restart_hours_var.get(),
        }
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _build_ui(self):
        top = tk.LabelFrame(self.root, text="サーバー・起動ファイル", padx=4, pady=3)
        top.pack(fill="x", padx=6, pady=3)
        top.columnconfigure(1, weight=1)

        self.dir_var = tk.StringVar(value=self.cfg["server_dir"])
        self.bat_var = tk.StringVar(value=self.cfg["script_path"])

        tk.Label(top, text="フォルダ:").grid(row=0, column=0, sticky="w")
        tk.Entry(top, textvariable=self.dir_var).grid(
            row=0, column=1, sticky="ew", padx=3
        )
        tk.Button(top, text="選択", command=self.select_folder).grid(
            row=0, column=2, padx=1
        )
        tk.Button(top, text="開く", command=self.open_server_folder).grid(
            row=0, column=3, padx=1
        )

        tk.Label(top, text="起動:").grid(row=1, column=0, sticky="w")
        tk.Entry(top, textvariable=self.bat_var).grid(
            row=1, column=1, sticky="ew", padx=3
        )
        tk.Button(top, text="ファイル選択", command=self.select_bat_file).grid(
            row=1, column=2, padx=1
        )
        tk.Button(top, text="自動", command=self.auto_detect_bat).grid(
            row=1, column=3, padx=1
        )

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=6, pady=3)

        self.tab_console = tk.Frame(self.notebook)
        self.tab_p1 = ScrollableTab(self.notebook)
        self.tab_p2 = ScrollableTab(self.notebook)
        self.tab_mods = tk.Frame(self.notebook)
        self.tab_install = tk.Frame(self.notebook)

        self.notebook.add(self.tab_console, text="操作・監視")
        self.notebook.add(self.tab_p1, text="設定(前半)")
        self.notebook.add(self.tab_p2, text="設定(後半)")
        self.notebook.add(self.tab_mods, text="MOD管理")
        self.notebook.add(self.tab_install, text="新規作成")

        self._init_prop_vars()
        self._build_console_tab()
        self._build_p1_tab()
        self._build_p2_tab()
        self._build_mods_tab()
        self._build_install_tab()

    def _build_console_tab(self):
        stat_f = tk.Frame(self.tab_console, bg="#f0f4f8", pady=3, padx=6)
        stat_f.pack(fill="x", padx=4, pady=2)
        self.res_label = tk.Label(
            stat_f,
            text="状態: 停止中 | メモリ: --- MB",
            bg="#f0f4f8",
            font=("", 9, "bold"),
        )
        self.res_label.pack(side="left")
        tk.Button(
            stat_f,
            text="🔄 更新確認",
            font=("", 8),
            command=lambda: self.check_app_update(silent=False),
        ).pack(side="right")

        c_box = tk.Frame(self.tab_console)
        c_box.pack(fill="x", padx=4, pady=2)

        r1 = tk.Frame(c_box)
        r1.pack(fill="x", pady=1)
        self.start_btn = tk.Button(
            r1, text="▶ サーバー起動", bg="#d4edda", command=self.start_server
        )
        self.start_btn.pack(side="left", fill="x", expand=True, padx=2)
        self.stop_btn = tk.Button(
            r1,
            text="■ 安全停止(stop)",
            bg="#f8d7da",
            state="disabled",
            command=self.stop_server,
        )
        self.stop_btn.pack(side="left", fill="x", expand=True, padx=2)

        r2 = tk.Frame(c_box)
        r2.pack(fill="x", pady=1)
        self.auto_restart_var = tk.BooleanVar(value=self.cfg["auto_restart"])
        tk.Checkbutton(
            r2,
            text="クラッシュ時自動再起動",
            variable=self.auto_restart_var,
            command=self._save_config,
        ).pack(side="left", padx=2)

        tk.Label(r2, text="定期再起動(時間):").pack(side="left", padx=(6, 2))
        self.restart_hours_var = tk.StringVar(value=self.cfg["restart_hours"])
        sp = tk.Spinbox(
            r2,
            from_=0,
            to=24,
            width=3,
            textvariable=self.restart_hours_var,
            command=self._save_config,
        )
        sp.pack(side="left")
        tk.Label(r2, text="(0=OFF)", fg="#555").pack(side="left", padx=2)

        p_box = tk.LabelFrame(self.tab_console, text="プレイヤー操作", padx=4, pady=2)
        p_box.pack(fill="x", padx=4, pady=2)

        pr1 = tk.Frame(p_box)
        pr1.pack(fill="x")
        tk.Label(pr1, text="名前:").pack(side="left")
        self.player_var = tk.StringVar()
        tk.Entry(pr1, textvariable=self.player_var).pack(
            side="left", fill="x", expand=True, padx=3
        )

        pr2 = tk.Frame(p_box)
        pr2.pack(fill="x", pady=2)
        btns = [
            ("OP", "op"),
            ("BAN", "ban"),
            ("解除", "pardon"),
            ("Kick", "kick"),
            ("WL追加", "whitelist add"),
            ("セーブ", "save-all"),
        ]
        for txt, cmd in btns:
            tk.Button(
                pr2, text=txt, command=lambda c=cmd: self.player_cmd(c)
            ).pack(side="left", fill="x", expand=True, padx=1)

        self.log_area = scrolledtext.ScrolledText(
            self.tab_console,
            bg="#1e1e1e",
            fg="#e0e0e0",
            font=("Consolas", 9),
            state="disabled",
            height=8,
        )
        self.log_area.pack(fill="both", expand=True, padx=4, pady=2)

        in_f = tk.Frame(self.tab_console)
        in_f.pack(fill="x", padx=4, pady=3)
        self.cmd_var = tk.StringVar()
        ent = tk.Entry(in_f, textvariable=self.cmd_var)
        ent.pack(side="left", fill="x", expand=True, padx=(0, 3))
        ent.bind("<Return>", lambda e: self.send_input_cmd())
        tk.Button(in_f, text="送信", command=self.send_input_cmd).pack(side="left")
    def _poll_resources(self):
        if self.process and self.process.poll() is None:
            mem_str = "稼働中"
            try:
                if self._is_win():
                    out = subprocess.check_output(
                        ["tasklist", "/FI", "IMAGENAME eq java.exe", "/FO", "CSV", "/NH"],
                        text=True,
                        encoding="cp932",
                        errors="ignore",
                    )
                    total_kb = 0
                    for line in out.splitlines():
                        parts = [p.strip('"') for p in line.split('","')]
                        if len(parts) >= 5:
                            kb = int(re.sub(r"\D", "", parts[4]) or "0")
                            total_kb += kb
                    if total_kb > 0:
                        mem_str = f"Javaメモリ使用量: {total_kb // 1024} MB"
                else:
                    out = subprocess.check_output(
                        ["ps", "-C", "java", "-o", "rss="], text=True
                    )
                    total_kb = sum(int(x) for x in out.split() if x.isdigit())
                    if total_kb > 0:
                        mem_str = f"Javaメモリ使用量: {total_kb // 1024} MB"
            except Exception:
                pass
            self.res_label.configure(text=f"状態: 🟢 稼働中 | {mem_str}", fg="#155724")
        else:
            self.res_label.configure(text="状態: ⚪ 停止中 | メモリ: --- MB", fg="#333333")
        self.root.after(3000, self._poll_resources)

    def _scheduled_restart_loop(self):
        try:
            hrs = int(self.restart_hours_var.get() or "0")
        except ValueError:
            hrs = 0
        if hrs > 0 and self.process and self.process.poll() is None:
            if not hasattr(self, "_uptime_hours"):
                self._uptime_hours = 0
            self._uptime_hours += 1
            if self._uptime_hours >= hrs:
                self._uptime_hours = 0
                self.append_log(f"\n[定期再起動] {hrs}時間経過したため安全に再起動します...\n")
                self._restart_server_async()
        else:
            self._uptime_hours = 0
        self.root.after(3600000, self._scheduled_restart_loop)

    def _restart_server_async(self):
        def _worker():
            self.manual_stop = True
            if self.process and self.process.poll() is None:
                try:
                    self.process.stdin.write("say [Server] 定期再起動を実行します...\nstop\n")
                    self.process.stdin.flush()
                except Exception:
                    pass
                for _ in range(30):
                    if not self.process or self.process.poll() is not None:
                        break
                    time.sleep(1)
            self.root.after(500, self.start_server)

        threading.Thread(target=_worker, daemon=True).start()

    def _init_prop_vars(self):
        self.prop_vars = {
            "motd": tk.StringVar(value="A Minecraft Server"),
            "gamemode": tk.StringVar(value="survival"),
            "difficulty": tk.StringVar(value="normal"),
            "max-players": tk.StringVar(value="10"),
            "pvp": tk.BooleanVar(value=True),
            "white-list": tk.BooleanVar(value=False),
            "enable-command-block": tk.BooleanVar(value=True),
            "allow-flight": tk.BooleanVar(value=True),
            "hardcore": tk.BooleanVar(value=False),
            "server-port": tk.StringVar(value="25565"),
            "view-distance": tk.StringVar(value="10"),
            "level-seed": tk.StringVar(value=""),
            "level-type": tk.StringVar(value="DEFAULT"),
            "online-mode": tk.BooleanVar(value=True),
            "spawn-monsters": tk.BooleanVar(value=True),
            "spawn-animals": tk.BooleanVar(value=True),
            "spawn-npcs": tk.BooleanVar(value=True),
            "allow-nether": tk.BooleanVar(value=True),
        }

    def _build_bar(self, parent):
        bar = tk.Frame(parent, pady=3)
        bar.pack(fill="x", padx=4)
        tk.Button(bar, text="🔄 読込", command=self.load_properties).pack(
            side="left", padx=2
        )
        tk.Button(
            bar, text="💾 保存", bg="#cce5ff", command=self.save_properties
        ).pack(side="left", padx=2)
        tk.Label(bar, text="※再起動で反映", fg="#555").pack(
            side="left", padx=4
        )

    def _build_p1_tab(self):
        box = self.tab_p1.inner
        self._build_bar(box)
        f = tk.Frame(box, padx=6)
        f.pack(fill="x")
        f.columnconfigure(1, weight=1)

        self._row_entry(f, 0, "説明文:", self.prop_vars["motd"])
        self._row_combo(
            f,
            1,
            "モード:",
            self.prop_vars["gamemode"],
            ["survival", "creative", "adventure", "spectator"],
        )
        self._row_combo(
            f,
            2,
            "難易度:",
            self.prop_vars["difficulty"],
            ["peaceful", "easy", "normal", "hard"],
        )
        self._row_spin(f, 3, "最大人数:", self.prop_vars["max-players"], 1, 100)

        c1 = [
            ("pvp", "PvP許可 (pvp)"),
            ("white-list", "ホワイトリスト (white-list)"),
            ("enable-command-block", "コマンドブロック有効"),
            ("allow-flight", "飛行キック防止 (allow-flight)"),
            ("hardcore", "ハードコア (hardcore)"),
        ]
        for i, (k, txt) in enumerate(c1, start=4):
            tk.Checkbutton(
                f, text=txt, variable=self.prop_vars[k], anchor="w"
            ).grid(row=i, column=0, columnspan=2, sticky="w", pady=1)

    def _build_p2_tab(self):
        box = self.tab_p2.inner
        self._build_bar(box)
        f = tk.Frame(box, padx=6)
        f.pack(fill="x")
        f.columnconfigure(1, weight=1)

        self._row_entry(f, 0, "ポート:", self.prop_vars["server-port"])
        self._row_spin(f, 1, "描画距離:", self.prop_vars["view-distance"], 3, 32)
        self._row_entry(f, 2, "シード値:", self.prop_vars["level-seed"])
        self._row_combo(
            f,
            3,
            "ワールド種類:",
            self.prop_vars["level-type"],
            ["DEFAULT", "FLAT", "LARGEBIOMES", "AMPLIFIED"],
        )

        c2 = [
            ("online-mode", "正規認証 (online-mode)"),
            ("spawn-monsters", "敵モブ湧き (spawn-monsters)"),
            ("spawn-animals", "動物湧き (spawn-animals)"),
            ("spawn-npcs", "村人湧き (spawn-npcs)"),
            ("allow-nether", "ネザー許可 (allow-nether)"),
        ]
        for i, (k, txt) in enumerate(c2, start=4):
            tk.Checkbutton(
                f, text=txt, variable=self.prop_vars[k], anchor="w"
            ).grid(row=i, column=0, columnspan=2, sticky="w", pady=1)

        mem_f = tk.Frame(box, pady=4)
        mem_f.pack(fill="x", padx=6)
        tk.Label(mem_f, text="メモリ(GB):").pack(side="left")
        self.mem_var = tk.StringVar(value="4")
        tk.Spinbox(
            mem_f, from_=1, to=32, width=4, textvariable=self.mem_var
        ).pack(side="left", padx=4)
        tk.Button(
            mem_f,
            text="起動設定へ反映",
            bg="#ffeeba",
            command=self.apply_memory_to_bat,
        ).pack(side="left", padx=2)
        tk.Button(
            mem_f, text="📋 ローカルIPコピー", command=self.copy_local_ip
        ).pack(side="right", padx=2)

        upnp_f = tk.Frame(box, pady=3)
        upnp_f.pack(fill="x", padx=6)
        tk.Button(
            upnp_f,
            text="🌐 UPnP自動ポート開放",
            bg="#d1ecf1",
            command=lambda: self.upnp_port_action(open_port=True),
        ).pack(side="left", fill="x", expand=True, padx=2)
        tk.Button(
            upnp_f,
            text="🔒 ポート閉鎖",
            command=lambda: self.upnp_port_action(open_port=False),
        ).pack(side="left", fill="x", expand=True, padx=2)

        w_bar = tk.Frame(box, pady=4)
        w_bar.pack(fill="x", padx=6)
        tk.Button(
            w_bar,
            text="💾 ZIPバックアップ",
            bg="#d4edda",
            command=self.backup_world,
        ).pack(side="left", fill="x", expand=True, padx=2)
        tk.Button(
            w_bar,
            text="🗑️ ワールド作り直し",
            bg="#f8d7da",
            command=self.reset_world,
        ).pack(side="left", fill="x", expand=True, padx=2)

        auto_f = tk.Frame(box, pady=4)
        auto_f.pack(fill="x", padx=6)
        self.auto_bk_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            auto_f,
            text="🛡️ 1分ごとに自動保存 (.mcbk)",
            variable=self.auto_bk_var,
            command=self.toggle_auto_backup,
        ).pack(side="left")
        tk.Button(
            auto_f,
            text="♻️ .mcbk復元",
            bg="#cce5ff",
            command=self.restore_mcbk,
        ).pack(side="right", padx=2)
    def _row_entry(self, p, r, lbl, var):
        tk.Label(p, text=lbl, anchor="w").grid(
            row=r, column=0, sticky="w", pady=2, padx=(0, 4)
        )
        tk.Entry(p, textvariable=var).grid(row=r, column=1, sticky="ew", pady=2)

    def _row_combo(self, p, r, lbl, var, vals):
        tk.Label(p, text=lbl, anchor="w").grid(
            row=r, column=0, sticky="w", pady=2, padx=(0, 4)
        )
        ttk.Combobox(p, textvariable=var, values=vals, state="readonly").grid(
            row=r, column=1, sticky="ew", pady=2
        )

    def _row_spin(self, p, r, lbl, var, mn, mx):
        tk.Label(p, text=lbl, anchor="w").grid(
            row=r, column=0, sticky="w", pady=2, padx=(0, 4)
        )
        tk.Spinbox(p, from_=mn, to=mx, textvariable=var).grid(
            row=r, column=1, sticky="ew", pady=2
        )

    def load_properties(self, silent=False):
        prop_path = os.path.join(self.dir_var.get(), "server.properties")
        if not os.path.exists(prop_path):
            if not silent:
                messagebox.showinfo(
                    "未生成",
                    "server.properties がありません。起動するか保存で作成できます。",
                )
            return

        gm_map = {
            "0": "survival",
            "1": "creative",
            "2": "adventure",
            "3": "spectator",
        }
        diff_map = {"0": "peaceful", "1": "easy", "2": "normal", "3": "hard"}
        parsed = {}
        with open(prop_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#") and "=" in s:
                    k, v = s.split("=", 1)
                    parsed[k.strip()] = v.strip()

        for k, var in self.prop_vars.items():
            if k not in parsed:
                continue
            val = parsed[k]
            if isinstance(var, tk.BooleanVar):
                var.set(val.lower() == "true")
            else:
                if k == "gamemode" and val in gm_map:
                    val = gm_map[val]
                elif k == "difficulty" and val in diff_map:
                    val = diff_map[val]
                var.set(val)

        if not silent:
            messagebox.showinfo("完了", "設定を読み込みました。")

    def save_properties(self):
        s_dir = self.dir_var.get()
        if not os.path.isdir(s_dir):
            messagebox.showerror("エラー", "サーバーフォルダが存在しません。")
            return
        prop_path = os.path.join(s_dir, "server.properties")
        updates = {
            k: (
                ("true" if v.get() else "false")
                if isinstance(v, tk.BooleanVar)
                else str(v.get()).strip()
            )
            for k, v in self.prop_vars.items()
        }
        lines_out, written = [], set()
        if os.path.exists(prop_path):
            with open(prop_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    st = line.strip()
                    if st and not st.startswith("#") and "=" in st:
                        k, _ = st.split("=", 1)
                        k = k.strip()
                        if k in updates:
                            lines_out.append(f"{k}={updates[k]}\n")
                            written.add(k)
                            continue
                    lines_out.append(line)
        else:
            lines_out.append("#Minecraft server properties\n")

        for k, v in updates.items():
            if k not in written:
                lines_out.append(f"{k}={v}\n")

        with open(prop_path, "w", encoding="utf-8", newline="\n") as f:
            f.writelines(lines_out)
        messagebox.showinfo("保存完了", "server.properties に保存しました！")

    def select_folder(self):
        folder = filedialog.askdirectory(initialdir=self.dir_var.get())
        if folder:
            self.dir_var.set(folder)
            self.auto_detect_bat(silent=True)
            self.load_properties(silent=True)
            self.refresh_mods_list()
            self._save_config()

    def select_bat_file(self):
        init = (
            self.dir_var.get()
            if os.path.isdir(self.dir_var.get())
            else os.path.expanduser("~")
        )
        script = filedialog.askopenfilename(
            initialdir=init,
            filetypes=[
                ("起動スクリプト (*.bat, *.sh)", "*.bat *.sh"),
                ("すべて", "*.*"),
            ],
        )
        if script:
            self.bat_var.set(script)
            p = os.path.dirname(script)
            if os.path.isdir(p):
                self.dir_var.set(p)
                self.load_properties(silent=True)
                self.refresh_mods_list()
            self._save_config()

    def auto_detect_bat(self, silent=False):
        s_dir = self.dir_var.get()
        if not os.path.isdir(s_dir):
            return
        names = (
            ("start.bat", "run.bat")
            if self._is_win()
            else ("start.sh", "run.sh")
        )
        for name in names:
            c = os.path.join(s_dir, name)
            if os.path.exists(c):
                self.bat_var.set(c)
                self._save_config()
                if not silent:
                    messagebox.showinfo("検出", f"設定しました:\n{c}")
                return
        ext = ".bat" if self._is_win() else ".sh"
        found = [f for f in os.listdir(s_dir) if f.lower().endswith(ext)]
        if found:
            c = os.path.join(s_dir, found[0])
            self.bat_var.set(c)
            self._save_config()
            if not silent:
                messagebox.showinfo("検出", f"設定しました:\n{c}")

    def open_server_folder(self):
        self._open_path(self.dir_var.get())

    def open_mods_folder(self):
        m = os.path.join(self.dir_var.get(), "mods")
        os.makedirs(m, exist_ok=True)
        self._open_path(m)

    def add_mods(self):
        files = filedialog.askopenfilenames(
            filetypes=[("MOD (*.jar)", "*.jar")]
        )
        if not files:
            return
        m = os.path.join(self.dir_var.get(), "mods")
        os.makedirs(m, exist_ok=True)
        for src in files:
            shutil.copy2(src, os.path.join(m, os.path.basename(src)))
        self.refresh_mods_list()
        messagebox.showinfo("完了", f"{len(files)}個追加しました！")

    def append_log(self, text: str):
        self.log_area.configure(state="normal")
        self.log_area.insert("end", text)
        self.log_area.see("end")
        self.log_area.configure(state="disabled")

    def _poll_logs(self):
        while not self.log_queue.empty():
            self.append_log(self.log_queue.get_nowait())
        if self.process and self.process.poll() is not None:
            self.process = None
            self.start_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")
            self.append_log("\n[システム] サーバーが停止しました。\n")
            if not self.manual_stop and self.auto_restart_var.get():
                self.append_log(
                    "[自動再起動] 異常終了を検知しました。5秒後に再起動します...\n"
                )
                self.root.after(5000, self.start_server)
        self.root.after(100, self._poll_logs)

    def start_server(self):
        script = self.bat_var.get().strip()
        if not os.path.exists(script):
            messagebox.showerror(
                "エラー", f"起動ファイルが見つかりません:\n{script}"
            )
            return
        s_dir = os.path.dirname(script)
        self.dir_var.set(s_dir)
        self._save_config()
        self.manual_stop = False

        if self._is_win():
            with open(script, "rb") as f:
                raw = f.read()
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text = raw.decode("cp932", errors="replace")
            lines = [
                l for l in text.splitlines() if l.strip().lower() != "pause"
            ]
            temp_bat = os.path.join(s_dir, "_gui_run_temp.bat")
            with open(
                temp_bat, "w", encoding="cp932", errors="replace", newline="\r\n"
            ) as f:
                f.write("\n".join(lines) + "\n")
            cmd_args = ["cmd.exe", "/c", temp_bat]
            enc = "cp932"
        else:
            os.chmod(script, 0o755)
            cmd_args = ["bash", script]
            enc = "utf-8"

        self.append_log(f"[起動] {os.path.basename(script)} を実行します...\n\n")
        try:
            self.process = subprocess.Popen(
                cmd_args,
                cwd=s_dir,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding=enc,
                errors="replace",
                bufsize=1,
            )
        except Exception as e:
            messagebox.showerror("エラー", str(e))
            return
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        threading.Thread(target=self._read_output, daemon=True).start()

    def _read_output(self):
        for line in self.process.stdout:
            self.log_queue.put(line)

    def send_command(self, cmd: str):
        if not self.process or self.process.poll() is not None:
            messagebox.showwarning("未起動", "サーバーが起動していません。")
            return
        c = cmd.lstrip("/").strip()
        if c:
            self.append_log(f"> {c}\n")
            self.process.stdin.write(c + "\n")
            self.process.stdin.flush()

    def send_input_cmd(self):
        c = self.cmd_var.get()
        self.cmd_var.set("")
        self.send_command(c)

    def player_cmd(self, act: str):
        p = self.player_var.get().strip()
        if not p:
            messagebox.showwarning("入力不足", "プレイヤー名を入力してください。")
            return
        self.send_command(f"{act} {p}")

    def stop_server(self):
        self.manual_stop = True
        self.send_command("stop")
    def apply_memory_to_bat(self):
        gb = self.mem_var.get().strip()
        if not gb.isdigit() or int(gb) < 1:
            messagebox.showwarning("入力エラー", "1以上の数字を入力してください。")
            return
        script = self.bat_var.get().strip()
        if not os.path.exists(script):
            messagebox.showerror("エラー", "起動ファイルが見つかりません。")
            return
        with open(script, "rb") as f:
            raw = f.read()
        try:
            enc = "utf-8"
            text = raw.decode(enc)
        except UnicodeDecodeError:
            enc = "cp932"
            text = raw.decode(enc, errors="replace")

        new_text = re.sub(r"-Xmx\d+[GMgm]", f"-Xmx{gb}G", text)
        new_text = re.sub(r"-Xms\d+[GMgm]", f"-Xms{gb}G", new_text)
        nl = "\r\n" if self._is_win() else "\n"
        with open(script, "w", encoding=enc, newline=nl) as f:
            f.write(new_text)

        jvm_txt = os.path.join(os.path.dirname(script), "user_jvm_args.txt")
        if os.path.exists(jvm_txt):
            with open(jvm_txt, "r", encoding="utf-8", errors="ignore") as f:
                j_text = f.read()
            j_text = re.sub(r"-Xmx\d+[GMgm]", f"-Xmx{gb}G", j_text)
            j_text = re.sub(r"-Xms\d+[GMgm]", f"-Xms{gb}G", j_text)
            with open(jvm_txt, "w", encoding="utf-8", newline=nl) as f:
                f.write(j_text)

        messagebox.showinfo("完了", f"割り当てメモリを {gb}GB に変更しました！")

    def _get_local_ip(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return socket.gethostbyname(socket.gethostname())

    def copy_local_ip(self):
        ip = self._get_local_ip()
        port = self.prop_vars["server-port"].get().strip() or "25565"
        addr = ip if port == "25565" else f"{ip}:{port}"
        self.root.clipboard_clear()
        self.root.clipboard_append(addr)
        messagebox.showinfo("コピー完了", f"ローカルIPをコピーしました:\n{addr}")

    def upnp_port_action(self, open_port=True):
        port = int(self.prop_vars["server-port"].get().strip() or "25565")
        local_ip = self._get_local_ip()

        def _worker():
            try:
                msg = (
                    "M-SEARCH * HTTP/1.1\r\n"
                    "HOST: 239.255.255.250:1900\r\n"
                    "ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n"
                    'MAN: "ssdp:discover"\r\n'
                    "MX: 2\r\n\r\n"
                ).encode("utf-8")
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.settimeout(3.0)
                sock.sendto(msg, ("239.255.255.250", 1900))
                data, _ = sock.recvfrom(4096)
                sock.close()

                loc_m = re.search(
                    r"LOCATION:\s*(.+)",
                    data.decode("utf-8", errors="ignore"),
                    re.I,
                )
                if not loc_m:
                    raise RuntimeError("UPnPルーターが見つかりません。")
                loc_url = loc_m.group(1).strip()

                with urllib.request.urlopen(loc_url, timeout=5) as res:
                    xml = res.read().decode("utf-8", errors="ignore")

                svc_m = re.search(
                    r"<serviceType>urn:schemas-upnp-org:service:WANIPConnection:1</serviceType>.*?<controlURL>(.*?)</controlURL>",
                    xml,
                    re.S,
                )
                if not svc_m:
                    raise RuntimeError("ルーターのUPnPポート制御機能が無効です。")
                ctrl_path = svc_m.group(1).strip()
                base_u = urllib.parse.urlparse(loc_url)
                ctrl_url = urllib.parse.urljoin(
                    f"{base_u.scheme}://{base_u.netloc}", ctrl_path
                )

                for proto in ("TCP", "UDP"):
                    if open_port:
                        action = "AddPortMapping"
                        body = f"""<?xml version="1.0"?>
<s:Envelope xmlns:s="http://xmlsoap.org" s:encodingStyle="http://xmlsoap.org">
<s:Body><u:AddPortMapping xmlns:u="urn:schemas-upnp-org:service:WANIPConnection:1">
<NewRemoteHost></NewRemoteHost><NewExternalPort>{port}</NewExternalPort><NewProtocol>{proto}</NewProtocol>
<NewInternalPort>{port}</NewInternalPort><NewInternalClient>{local_ip}</NewInternalClient>
<NewEnabled>1</NewEnabled><NewPortMappingDescription>MCServerManager</NewPortMappingDescription><NewLeaseDuration>0</NewLeaseDuration>
</u:AddPortMapping></s:Body></s:Envelope>"""
                    else:
                        action = "DeletePortMapping"
                        body = f"""<?xml version="1.0"?>
<s:Envelope xmlns:s="http://xmlsoap.org" s:encodingStyle="http://xmlsoap.org">
<s:Body><u:DeletePortMapping xmlns:u="urn:schemas-upnp-org:service:WANIPConnection:1">
<NewRemoteHost></NewRemoteHost><NewExternalPort>{port}</NewExternalPort><NewProtocol>{proto}</NewProtocol>
</u:DeletePortMapping></s:Body></s:Envelope>"""

                    req = urllib.request.Request(
                        ctrl_url,
                        data=body.encode("utf-8"),
                        headers={
                            "Content-Type": 'text/xml; charset="utf-8"',
                            "SOAPAction": f'"urn:schemas-upnp-org:service:WANIPConnection:1#{action}"',
                        },
                    )
                    urllib.request.urlopen(req, timeout=5)

                status = (
                    f"ポート {port} (TCP/UDP) を開放しました！"
                    if open_port
                    else f"ポート {port} を閉鎖しました。"
                )
                self.root.after(
                    0, lambda: messagebox.showinfo("UPnP完了", status)
                )
            except Exception as e:
                self.root.after(
                    0,
                    lambda: messagebox.showwarning(
                        "UPnP失敗",
                        f"自動ポート開放に失敗しました:\n{e}\n（※ルーター側のUPnP設定を有効にしてください）",
                    ),
                )

        threading.Thread(target=_worker, daemon=True).start()

    def backup_world(self):
        if self.process and self.process.poll() is None:
            messagebox.showwarning(
                "起動中", "先にサーバーを停止してからバックアップしてください。"
            )
            return
        s_dir = self.dir_var.get()
        world_dir = os.path.join(s_dir, "world")
        if not os.path.isdir(world_dir):
            messagebox.showinfo("なし", "world フォルダがまだありません。")
            return
        bk_dir = os.path.join(s_dir, "backups")
        os.makedirs(bk_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_path = os.path.join(bk_dir, f"world_backup_{stamp}.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root_p, _, files in os.walk(world_dir):
                for fn in files:
                    full = os.path.join(root_p, fn)
                    zf.write(full, os.path.relpath(full, s_dir))
        messagebox.showinfo(
            "完了", f"バックアップを保存しました:\n{zip_path}"
        )

    def reset_world(self):
        if self.process and self.process.poll() is None:
            messagebox.showwarning("起動中", "先にサーバーを停止してください。")
            return
        world_dir = os.path.join(self.dir_var.get(), "world")
        if not os.path.isdir(world_dir):
            messagebox.showinfo("確認", "world フォルダはすでに空です。")
            return
        if messagebox.askyesno(
            "確認", "現在の world フォルダを削除して作り直しますか？"
        ):
            shutil.rmtree(world_dir)
            messagebox.showinfo("完了", "world フォルダを削除しました。")

    def pack_mcbk(self, world_dir: str, out_path: str):
        entries = []
        base_parent = os.path.dirname(world_dir)
        for r_dir, _, files in os.walk(world_dir):
            for fn in files:
                if fn == "session.lock":
                    continue
                full = os.path.join(r_dir, fn)
                rel = os.path.relpath(full, base_parent).encode("utf-8")
                try:
                    with open(full, "rb") as f:
                        data = f.read()
                    entries.append((rel, data))
                except OSError:
                    continue

        with gzip.open(out_path, "wb", compresslevel=6) as gz:
            gz.write(b"MCBK01")
            gz.write(struct.pack("<I", len(entries)))
            for rel, data in entries:
                gz.write(struct.pack("<H", len(rel)))
                gz.write(rel)
                gz.write(struct.pack("<I", len(data)))
                gz.write(data)

    def toggle_auto_backup(self):
        if self.auto_bk_var.get():
            self.append_log(
                "[荒らし対策] 1分ごとの自動バックアップ(.mcbk)を開始しました。\n"
            )
            self._auto_backup_loop()
        else:
            self.append_log("[荒らし対策] 自動バックアップを停止しました。\n")

    def _auto_backup_loop(self):
        if not self.auto_bk_var.get():
            return
        threading.Thread(target=self._run_one_mcbk_backup, daemon=True).start()
        self.root.after(60000, self._auto_backup_loop)

    def _run_one_mcbk_backup(self):
        s_dir = self.dir_var.get()
        world_dir = os.path.join(s_dir, "world")
        if not os.path.isdir(world_dir):
            return
        running = self.process is not None and self.process.poll() is None
        if running:
            try:
                self.process.stdin.write("save-off\nsave-all\n")
                self.process.stdin.flush()
                time.sleep(1.5)
            except Exception:
                pass

        bk_dir = os.path.join(s_dir, "anti_grief_mcbk")
        os.makedirs(bk_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    def restore_mcbk(self):
        if self.process and self.process.poll() is None:
            messagebox.showwarning(
                "起動中", "復元する前にサーバーを停止してください。"
            )
            return
        s_dir = self.dir_var.get()
        bk_dir = os.path.join(s_dir, "anti_grief_mcbk")
        file_path = filedialog.askopenfilename(
            title="復元する .mcbk ファイルを選択",
            initialdir=bk_dir if os.path.isdir(bk_dir) else s_dir,
            filetypes=[("独自バックアップ (.mcbk)", "*.mcbk")],
        )
        if not file_path:
            return
        if not messagebox.askyesno(
            "復元確認",
            "現在の world を消去して、選択した時点の状態に戻しますか？",
        ):
            return
        world_dir = os.path.join(s_dir, "world")
        if os.path.isdir(world_dir):
            shutil.rmtree(world_dir)
        with gzip.open(file_path, "rb") as gz:
            if gz.read(6) != b"MCBK01":
                messagebox.showerror("エラー", "不正な .mcbk ファイルです。")
                return
            count = struct.unpack("<I", gz.read(4))[0]
            for _ in range(count):
                plen = struct.unpack("<H", gz.read(2))[0]
                rel = gz.read(plen).decode("utf-8")
                dlen = struct.unpack("<I", gz.read(4))[0]
                data = gz.read(dlen)
                dest = os.path.join(s_dir, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "wb") as f:
                    f.write(data)
        messagebox.showinfo(
            "復元完了", "ワールドを選択した時点に巻き戻しました！"
        )

    def _build_mods_tab(self):
        bar = tk.Frame(self.tab_mods, pady=4)
        bar.pack(fill="x", padx=6)
        tk.Button(
            bar, text="🔄 一覧更新", command=self.refresh_mods_list
        ).pack(side="left", padx=2)
        tk.Button(
            bar, text="📦 MOD追加", bg="#d4edda", command=self.add_mods
        ).pack(side="left", padx=2)
        tk.Button(
            bar,
            text="⚡ 有効/無効 切替",
            bg="#ffeeba",
            command=self.toggle_selected_mod,
        ).pack(side="left", padx=2)
        tk.Button(
            bar, text="🗑️ 削除", bg="#f8d7da", command=self.delete_selected_mod
        ).pack(side="right", padx=2)

        list_frame = tk.Frame(self.tab_mods)
        list_frame.pack(fill="both", expand=True, padx=6, pady=4)
        sb = ttk.Scrollbar(list_frame, orient="vertical")
        self.mods_listbox = tk.Listbox(
            list_frame,
            yscrollcommand=sb.set,
            font=("Consolas", 9),
            selectmode="extended",
        )
        sb.config(command=self.mods_listbox.yview)
        self.mods_listbox.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    def refresh_mods_list(self):
        if not hasattr(self, "mods_listbox"):
            return
        self.mods_listbox.delete(0, "end")
        mods_dir = os.path.join(self.dir_var.get(), "mods")
        if not os.path.isdir(mods_dir):
            return
        for fn in sorted(os.listdir(mods_dir)):
            if fn.lower().endswith(".jar"):
                self.mods_listbox.insert("end", f"[有効] {fn}")
            elif fn.lower().endswith(".jar.disabled"):
                self.mods_listbox.insert("end", f"[無効] {fn}")

    def toggle_selected_mod(self):
        sel = self.mods_listbox.curselection()
        if not sel:
            return
        mods_dir = os.path.join(self.dir_var.get(), "mods")
        for idx in sel:
            item = self.mods_listbox.get(idx)
            if item.startswith("[有効] "):
                fn = item[5:]
                os.rename(
                    os.path.join(mods_dir, fn),
                    os.path.join(mods_dir, fn + ".disabled"),
                )
            elif item.startswith("[無効] "):
                fn = item[5:]
                os.rename(
                    os.path.join(mods_dir, fn),
                    os.path.join(mods_dir, fn[:-9]),
                )
        self.refresh_mods_list()

    def delete_selected_mod(self):
        sel = self.mods_listbox.curselection()
        if not sel or not messagebox.askyesno(
            "削除確認", f"選択した {len(sel)} 個のMODを削除しますか？"
        ):
            return
        mods_dir = os.path.join(self.dir_var.get(), "mods")
        for idx in sel:
            fn = self.mods_listbox.get(idx)[5:]
            target = os.path.join(mods_dir, fn)
            if os.path.exists(target):
                os.remove(target)
        self.refresh_mods_list()
    def _build_install_tab(self):
        box = tk.LabelFrame(
            self.tab_install, text="Minecraftサーバー新規構築", padx=8, pady=6
        )
        box.pack(fill="x", padx=6, pady=4)
        box.columnconfigure(1, weight=1)

        tk.Label(box, text="種類:").grid(row=0, column=0, sticky="w", pady=3)
        self.inst_type_var = tk.StringVar(value="Forge")
        type_cb = ttk.Combobox(
            box,
            textvariable=self.inst_type_var,
            values=["Forge", "バニラ"],
            state="readonly",
        )
        type_cb.grid(row=0, column=1, sticky="ew", padx=4, pady=3)
        type_cb.bind(
            "<<ComboboxSelected>>",
            lambda e: self.refresh_latest_versions(silent=True),
        )

        tk.Label(box, text="バージョン:").grid(row=1, column=0, sticky="w", pady=3)
        self.inst_ver_var = tk.StringVar(value="1.12.2")
        v_row = tk.Frame(box)
        v_row.grid(row=1, column=1, sticky="ew", padx=4, pady=3)
        self.default_versions = [
            "1.7.10",
            "1.12.2",
            "1.16.5",
            "1.18.2",
            "1.19.2",
            "1.20.1",
            "1.21.1",
        ]
        self.ver_cb = ttk.Combobox(
            v_row, textvariable=self.inst_ver_var, values=self.default_versions
        )
        self.ver_cb.pack(side="left", fill="x", expand=True)
        tk.Button(
            v_row,
            text="🔄 最新確認",
            command=lambda: self.refresh_latest_versions(silent=False),
        ).pack(side="left", padx=(4, 0))

        tk.Label(box, text="メモリ(GB):").grid(row=2, column=0, sticky="w", pady=3)
        self.inst_mem_var = tk.StringVar(value="4")
        tk.Spinbox(
            box, from_=1, to=32, textvariable=self.inst_mem_var, width=8
        ).grid(row=2, column=1, sticky="w", padx=4, pady=3)

        tk.Label(box, text="親フォルダ:").grid(row=3, column=0, sticky="w", pady=3)
        self.inst_base_var = tk.StringVar(
            value=os.path.join(os.path.expanduser("~"), "Desktop")
        )
        f_row = tk.Frame(box)
        f_row.grid(row=3, column=1, sticky="ew", padx=4, pady=3)
        tk.Entry(f_row, textvariable=self.inst_base_var).pack(
            side="left", fill="x", expand=True
        )
        tk.Button(
            f_row, text="変更", command=self._select_inst_base
        ).pack(side="left", padx=(4, 0))

        self.inst_btn = tk.Button(
            self.tab_install,
            text="🚀 新規サーバーを自動インストールする",
            bg="#d4edda",
            font=("", 9, "bold"),
            command=self.start_server_install,
        )
        self.inst_btn.pack(fill="x", padx=6, pady=4)

        self.inst_log = scrolledtext.ScrolledText(
            self.tab_install,
            bg="#1e1e1e",
            fg="#e0e0e0",
            font=("Consolas", 9),
            state="disabled",
            height=8,
        )
        self.inst_log.pack(fill="both", expand=True, padx=6, pady=4)
        self.refresh_latest_versions(silent=True)

    def _select_inst_base(self):
        d = filedialog.askdirectory(initialdir=self.inst_base_var.get())
        if d:
            self.inst_base_var.set(d)

    def _get_doh_ip(self, host: str):
        try:
            doh_url = f"https://dns.google{host}&type=A"
            req = urllib.request.Request(
                doh_url, headers={"Accept": "application/dns-json"}
            )
            with urllib.request.urlopen(req, timeout=8) as res:
                data = json.loads(res.read().decode("utf-8"))
            for ans in data.get("Answer", []):
                if ans.get("type") == 1:
                    return ans.get("data")
        except Exception:
            pass
        return None

    def _curl_get_text(self, url: str):
        host = urllib.parse.urlparse(url).hostname
        ip = self._get_doh_ip(host) if host else None
        opt = ["--resolve", f"{host}:443:{ip}"] if (host and ip) else []
        res = subprocess.run(
            [self._curl_bin(), "-L", "-f", "-s"] + opt + [url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=15,
        )
        return res.stdout if res.returncode == 0 else None

    def refresh_latest_versions(self, silent=False):
        def _worker():
            latest_v, latest_f = None, None
            txt1 = self._curl_get_text(
                "https://mojang.com"
            )
            if txt1 and txt1.strip().startswith("{"):
                latest_v = json.loads(txt1).get("latest", {}).get("release")

            txt2 = self._curl_get_text(
                "https://minecraftforge.net"
            )
            if txt2 and txt2.strip().startswith("{"):
                promos = json.loads(txt2).get("promos", {})
                vers = [
                    k.rsplit("-", 1)[0]
                    for k in promos
                    if (k.endswith("-latest") or k.endswith("-recommended"))
                    and re.match(r"^\d+\.\d+(\.\d+)?$", k.rsplit("-", 1)[0])
                ]
                if vers:
                    latest_f = max(
                        vers,
                        key=lambda s: tuple(int(x) for x in re.findall(r"\d+", s)),
                    )

            def _ui():
                new_list = list(self.default_versions)
                for v in (latest_f, latest_v):
                    if v and v not in new_list:
                        new_list.insert(0, v)
                self.ver_cb["values"] = new_list
                if self.inst_type_var.get() == "バニラ" and latest_v:
                    self.inst_ver_var.set(latest_v)
                elif latest_f:
                    self.inst_ver_var.set(latest_f)
                elif latest_v:
                    self.inst_ver_var.set(latest_v)
                if (latest_v or latest_f) and not silent:
                    messagebox.showinfo(
                        "最新確認",
                        f"バニラ最新: {latest_v or '不明'}\nForge最新: {latest_f or '不明'}",
                    )

            self.root.after(0, _ui)

        threading.Thread(target=_worker, daemon=True).start()

    def _is_valid_jar(self, path: str):
        if not os.path.exists(path) or os.path.getsize(path) < 10000:
            return False
        with open(path, "rb") as f:
            return f.read(4) == b"PK\x03\x04"

    def _download_file(self, url: str, dest: str):
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        host = urllib.parse.urlparse(url).hostname
        ip = self._get_doh_ip(host) if host else None
        opt = ["--resolve", f"{host}:443:{ip}"] if (host and ip) else []
        for extra in (opt, opt + ["-k"], []):
            try:
                subprocess.run(
                    [self._curl_bin(), "-L", "-f", "-s", "-A", ua]
                    + extra
                    + ["-o", dest, url],
                    check=True,
                    timeout=45,
                )
                if self._is_valid_jar(dest):
                    return True
            except Exception:
                pass
        if os.path.exists(dest):
            os.remove(dest)
        return False

    def _find_java_for_mc(self, mc_ver: str):
        parts = [int(x) for x in re.findall(r"\d+", mc_ver)]
        major = parts[0] if len(parts) > 0 else 1
        minor = parts[1] if len(parts) > 1 else 0
        patch = parts[2] if len(parts) > 2 else 0
        if major >= 26:
            req = 21
        elif major == 1 and minor <= 16:
            req = 8
        elif major == 1 and minor == 17:
            req = 16
        elif major == 1 and (minor < 20 or (minor == 20 and patch <= 4)):
            req = 17
        else:
            req = 21

        if not self._is_win():
            paths = glob.glob(
                "/Library/Java/JavaVirtualMachines/*/Contents/Home/bin/java"
            ) + glob.glob("/usr/lib/jvm/*/bin/java")
            for p in sorted(paths):
                if f"{req}" in p or (req == 8 and ("1.8" in p or "jdk-8" in p)):
                    return p, req
            w = shutil.which("java")
            return (w, req) if w else (None, req)

        targets = [8] if req == 8 else [req, 25, 21, 17]
        bases = [
            r"C:\Program Files\Eclipse Adoptium",
            r"C:\Program Files\Java",
            r"C:\Program Files\Zulu",
            r"C:\Program Files\Amazon Corretto",
            r"C:\Program Files\Microsoft",
        ]
        for v in targets:
            prefs = (
                ["jdk-8", "jre1.8", "jdk1.8", "zulu-8"]
                if v == 8
                else [f"jdk-{v}", f"jdk{v}", f"zulu-{v}"]
            )
            for b in bases:
                for p in prefs:
                    m = sorted(
                        glob.glob(os.path.join(b, f"{p}*", "bin", "java.exe"))
                    )
                    if m:
                        return m[-1], req
        return None, req
    def _write_inst_log(self, msg: str):
        self.root.after(0, lambda: self._append_inst_ui(msg))

    def _append_inst_ui(self, msg: str):
        self.inst_log.configure(state="normal")
        self.inst_log.insert("end", msg + "\n")
        self.inst_log.see("end")
        self.inst_log.configure(state="disabled")

    def start_server_install(self):
        srv_type = self.inst_type_var.get().strip()
        mc_ver = self.inst_ver_var.get().strip()
        if not mc_ver:
            return
        self.inst_btn.configure(state="disabled")
        threading.Thread(
            target=self._run_server_install,
            args=(srv_type, mc_ver),
            daemon=True,
        ).start()

    def _run_server_install(self, srv_type: str, mc_ver: str):
        try:
            self._write_inst_log(f"=== {mc_ver} ({srv_type}) 構築開始 ===")
            java_exe, req_java = self._find_java_for_mc(mc_ver)
            if not java_exe:
                self._write_inst_log(f"[エラー] Java {req_java} が見つかりません。")
                return
            self._write_inst_log(f"[OK] Java {req_java} 検出: {java_exe}")

            tag = "forge" if srv_type == "Forge" else "vanilla"
            server_dir = os.path.join(
                self.inst_base_var.get(),
                f"mc_{mc_ver.replace('.', '_')}_{tag}_server",
            )
            os.makedirs(server_dir, exist_ok=True)
            if srv_type == "Forge":
                os.makedirs(os.path.join(server_dir, "mods"), exist_ok=True)

            mem_gb = self.inst_mem_var.get().strip() or "4"
            parts = [int(x) for x in re.findall(r"\d+", mc_ver)]
            is_modern = (parts[0] >= 26) or (
                parts[0] == 1 and len(parts) > 1 and parts[1] >= 17
            )

            if srv_type == "バニラ":
                srv_url = None
                txt1 = self._curl_get_text(
                    "https://mojang.com"
                )
                if txt1 and txt1.strip().startswith("{"):
                    manifest = json.loads(txt1)
                    ver_entry = next(
                        (v for v in manifest.get("versions", []) if v["id"] == mc_ver),
                        None,
                    )
                    if ver_entry:
                        txt2 = self._curl_get_text(ver_entry["url"])
                        if txt2 and txt2.strip().startswith("{"):
                            srv_url = (
                                json.loads(txt2)
                                .get("downloads", {})
                                .get("server", {})
                                .get("url")
                            )
                if not srv_url:
                    self._write_inst_log(f"[エラー] {mc_ver} のURLを取得できませんでした。")
                    return
                jar_path = os.path.join(server_dir, "server.jar")
                self._write_inst_log("[DL中] server.jar をダウンロード中...")
                if not self._download_file(srv_url, jar_path):
                    self._write_inst_log("[エラー] server.jar のダウンロードに失敗しました。")
                    return
                jar_name = "server.jar"
            else:
                fallback = {
                    "1.7.10": "10.13.4.1614",
                    "1.12.2": "14.23.5.2859",
                    "1.16.5": "36.2.42",
                    "1.20.1": "47.3.0",
                    "1.21.1": "52.0.16",
                }
                build = None
                txt_f = self._curl_get_text(
                    "https://minecraftforge.net"
                )
                if txt_f and txt_f.strip().startswith("{"):
                    promos = json.loads(txt_f).get("promos", {})
                    build = promos.get(f"{mc_ver}-recommended") or promos.get(
                        f"{mc_ver}-latest"
                    )
                build = build or fallback.get(mc_ver)
                if not build:
                    self._write_inst_log(f"[エラー] {mc_ver} のForge情報が見つかりません。")
                    return
                forge_ver = (
                    f"1.7.10-{build}-1.7.10"
                    if mc_ver == "1.7.10"
                    else f"{mc_ver}-{build}"
                )
                inst_name = f"forge-{forge_ver}-installer.jar"
                inst_path = os.path.join(server_dir, inst_name)
                dl_old = os.path.join(
                    os.path.expanduser("~"), "Downloads", inst_name
                )
                if self._is_valid_jar(dl_old):
                    shutil.copy2(dl_old, inst_path)
                    self._write_inst_log("[OK] 既存インストーラーを使用。")
                else:
                    bp = f"net/minecraftforge/forge/{forge_ver}/{inst_name}"
                    urls = [
                        f"https://minecraftforge.net{bp}",
                        f"https://minecraftforge.net{bp}",
                    ]
                    if not any(self._download_file(u, inst_path) for u in urls):
                        self._write_inst_log(
                            f"[案内] 自動DL失敗のためブラウザを開きます。{inst_name} を保存して再試行してください。"
                        )
                        webbrowser.open(
                            f"https://minecraftforge.net_{mc_ver}.html"
                        )
                        return
                self._write_inst_log("[実行中] Forgeサーバー展開中...")
                subprocess.run(
                    [java_exe, "-jar", inst_name, "--installServer"],
                    cwd=server_dir,
                    check=True,
                )
                for c in (inst_path, inst_path + ".log"):
                    if os.path.exists(c):
                        os.remove(c)
                if not is_modern:
                    jars = [
                        os.path.basename(p)
                        for p in glob.glob(
                            os.path.join(server_dir, "forge-*.jar")
                        )
                        if not p.endswith("-installer.jar")
                    ]
                    if not jars:
                        self._write_inst_log("[エラー] 起動jarが見つかりません。")
                        return
                    jar_name = jars[0]

            with open(
                os.path.join(server_dir, "eula.txt"), "w", encoding="utf-8"
            ) as f:
                f.write("eula=true\n")

            if self._is_win():
                script_path = os.path.join(server_dir, "start.bat")
                if srv_type == "Forge" and is_modern:
                    with open(
                        os.path.join(server_dir, "user_jvm_args.txt"),
                        "w",
                        encoding="ascii",
                        newline="\r\n",
                    ) as f:
                        f.write(f"-Xmx{mem_gb}G\n-Xms{mem_gb}G\n")
                    win_args = f"libraries/net/minecraftforge/forge/{forge_ver}/win_args.txt"
                    txt = f'@echo off\ncd /d "%~dp0"\n"{java_exe}" @user_jvm_args.txt @{win_args} nogui %*\npause\n'
                else:
                    txt = f'@echo off\ncd /d "%~dp0"\n"{java_exe}" -Xmx{mem_gb}G -Xms{mem_gb}G -jar {jar_name} nogui\npause\n'
                with open(
                    script_path, "w", encoding="ascii", newline="\r\n"
                ) as f:
                    f.write(txt)
            else:
                script_path = os.path.join(server_dir, "start.sh")
                if srv_type == "Forge" and is_modern:
                    with open(
                        os.path.join(server_dir, "user_jvm_args.txt"),
                        "w",
                        encoding="utf-8",
                        newline="\n",
                    ) as f:
                        f.write(f"-Xmx{mem_gb}G\n-Xms{mem_gb}G\n")
                    unix_args = f"libraries/net/minecraftforge/forge/{forge_ver}/unix_args.txt"
                    txt = f'#!/bin/bash\ncd "$(dirname "$0")"\n"{java_exe}" @user_jvm_args.txt @{unix_args} nogui "$@"\n'
                else:
                    txt = f'#!/bin/bash\ncd "$(dirname "$0")"\n"{java_exe}" -Xmx{mem_gb}G -Xms{mem_gb}G -jar {jar_name} nogui\n'
                with open(
                    script_path, "w", encoding="utf-8", newline="\n"
                ) as f:
                    f.write(txt)
                os.chmod(script_path, 0o755)

            self._write_inst_log(f"[完了] 構築完了！ -> {server_dir}")
            self.root.after(
                0, lambda: self._on_install_success(server_dir, script_path)
            )
        except Exception as e:
            self._write_inst_log(f"[エラー] {e}")
        finally:
            self.root.after(
                0, lambda: self.inst_btn.configure(state="normal")
            )

    def _on_install_success(self, server_dir: str, script_path: str):
        self.dir_var.set(server_dir)
        self.bat_var.set(script_path)
        self._save_config()
        self.load_properties(silent=True)
        self.refresh_mods_list()
        messagebox.showinfo(
            "構築完了",
            f"サーバーを作成し、管理対象にセットしました！\n{server_dir}",
        )

    def check_app_update(self, silent=False):
        def _worker():
            api_url = (
                f"https://github.com{GITHUB_REPO}/releases/latest"
            )
            raw = self._curl_get_text(api_url)
            if not raw or not raw.strip().startswith("{"):
                if not silent:
                    self.root.after(
                        0,
                        lambda: messagebox.showinfo(
                            "アップデート確認",
                            f"現在のバージョン: v{APP_VERSION}\n（GitHubリリース情報がまだないか、取得できませんでした）",
                        ),
                    )
                return
            data = json.loads(raw)
            tag = data.get("tag_name", "").lstrip("v")
            html_url = data.get(
                "html_url", f"https://github.com{GITHUB_REPO}/releases"
            )
            if tag and tag != APP_VERSION:
                def _ask():
                    if messagebox.askyesno(
                        "アップデート通知",
                        f"新しいバージョン (v{tag}) が公開されています！\n現在: v{APP_VERSION}\n\nダウンロードページを開きますか？",
                    ):
                        webbrowser.open(html_url)

                self.root.after(0, _ask)
            elif not silent:
                self.root.after(
                    0,
                    lambda: messagebox.showinfo(
                        "最新です",
                        f"現在の v{APP_VERSION} が最新バージョンです！",
                    ),
                )

        threading.Thread(target=_worker, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    app = MCServerManagerApp(root)
    root.mainloop()
