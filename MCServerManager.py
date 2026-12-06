import os
import queue
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
import re
import socket
from datetime import datetime
import zipfile
import gzip
import struct
import time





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
        self.root.title("MCサーバー管理")
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        win_w = min(540, int(sw * 0.75))
        win_h = min(500, int(sh * 0.75))
        self.root.geometry(f"{win_w}x{win_h}+40+40")

        self.process = None
        self.log_queue = queue.Queue()
        self._build_ui()
        self._poll_logs()
        self.load_properties(silent=True)

    def _build_ui(self):
        top = tk.LabelFrame(self.root, text="サーバー・bat指定", padx=4, pady=3)
        top.pack(fill="x", padx=6, pady=3)
        top.columnconfigure(1, weight=1)

        base = os.path.join(
            os.path.expanduser("~"), "Desktop", "mc_1_12_2_forge_server"
        )
        self.dir_var = tk.StringVar(value=base)
        self.bat_var = tk.StringVar(value=os.path.join(base, "start.bat"))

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

        tk.Label(top, text="bat:").grid(row=1, column=0, sticky="w")
        tk.Entry(top, textvariable=self.bat_var).grid(
            row=1, column=1, sticky="ew", padx=3
        )
        tk.Button(top, text="bat選択", command=self.select_bat_file).grid(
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

        self.notebook.add(self.tab_console, text="操作・ログ")
        self.notebook.add(self.tab_p1, text="設定(前半)")
        self.notebook.add(self.tab_p2, text="設定(後半)")

        self._init_prop_vars()
        self._build_console_tab()
        self._build_p1_tab()
        self._build_p2_tab()

    def _build_console_tab(self):
        c_box = tk.Frame(self.tab_console)
        c_box.pack(fill="x", padx=4, pady=3)

        r1 = tk.Frame(c_box)
        r1.pack(fill="x", pady=1)
        self.start_btn = tk.Button(
            r1, text="▶ 起動", bg="#d4edda", command=self.start_server
        )
        self.start_btn.pack(side="left", fill="x", expand=True, padx=2)
        self.stop_btn = tk.Button(
            r1,
            text="■ 停止(stop)",
            bg="#f8d7da",
            state="disabled",
            command=self.stop_server,
        )
        self.stop_btn.pack(side="left", fill="x", expand=True, padx=2)

        r2 = tk.Frame(c_box)
        r2.pack(fill="x", pady=1)
        tk.Button(r2, text="📦 MOD追加", command=self.add_mods).pack(
            side="left", fill="x", expand=True, padx=2
        )
        tk.Button(r2, text="📂 modsフォルダ", command=self.open_mods_folder).pack(
            side="left", fill="x", expand=True, padx=2
        )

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
            "online-mode": tk.BooleanVar(value=True),
            "spawn-monsters": tk.BooleanVar(value=True),
            "spawn-animals": tk.BooleanVar(value=True),
            "spawn-npcs": tk.BooleanVar(value=True),
            "allow-nether": tk.BooleanVar(value=True),
            "level-type": tk.StringVar(value="DEFAULT"),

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
        self._row_combo(f, 3, "ワールド種類:", self.prop_vars["level-type"], ["DEFAULT", "FLAT", "LARGEBIOMES", "AMPLIFIED"])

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

        # ← ここ（.grid(...) の次の行、for文の外側）に貼り付け！
        mem_f = tk.Frame(box, pady=4)
        mem_f.pack(fill="x", padx=6)
        tk.Label(mem_f, text="メモリ(GB):").pack(side="left")
        self.mem_var = tk.StringVar(value="4")
        tk.Spinbox(mem_f, from_=1, to=32, width=4, textvariable=self.mem_var).pack(side="left", padx=4)
        tk.Button(mem_f, text="batに反映", bg="#ffeeba", command=self.apply_memory_to_bat).pack(side="left", padx=2)
        tk.Button(mem_f, text="📋 ローカルIPコピー", command=self.copy_local_ip).pack(side="right", padx=2)

        w_bar = tk.Frame(box, pady=6)
        w_bar.pack(fill="x", padx=6)
        tk.Button(w_bar, text="💾 ワールドをZIPバックアップ", bg="#d4edda", command=self.backup_world).pack(side="left", fill="x", expand=True, padx=2)
        tk.Button(w_bar, text="🗑️ ワールド作り直し (FLAT反映用)", bg="#f8d7da", command=self.reset_world).pack(side="left", fill="x", expand=True, padx=2)
        auto_f = tk.Frame(box, pady=4)
        auto_f.pack(fill="x", padx=6)
        self.auto_bk_var = tk.BooleanVar(value=False)
        tk.Checkbutton(auto_f, text="🛡️ 1分ごとに自動保存 (.mcbk)", variable=self.auto_bk_var, command=self.toggle_auto_backup).pack(side="left")
        tk.Button(auto_f, text="♻️ .mcbkから復元", bg="#cce5ff", command=self.restore_mcbk).pack(side="right", padx=2)


        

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

    def select_bat_file(self):
        init = (
            self.dir_var.get()
            if os.path.isdir(self.dir_var.get())
            else os.path.expanduser("~")
        )
        bat = filedialog.askopenfilename(
            initialdir=init,
            filetypes=[("batファイル", "*.bat"), ("すべて", "*.*")],
        )
        if bat:
            self.bat_var.set(bat)
            p = os.path.dirname(bat)
            if os.path.isdir(p):
                self.dir_var.set(p)
                self.load_properties(silent=True)

    def auto_detect_bat(self, silent=False):
        s_dir = self.dir_var.get()
        if not os.path.isdir(s_dir):
            return
        for name in ("start.bat", "run.bat"):
            c = os.path.join(s_dir, name)
            if os.path.exists(c):
                self.bat_var.set(c)
                if not silent:
                    messagebox.showinfo("検出", f"設定しました:\n{c}")
                return
        bats = [f for f in os.listdir(s_dir) if f.lower().endswith(".bat")]
        if bats:
            c = os.path.join(s_dir, bats[0])
            self.bat_var.set(c)
            if not silent:
                messagebox.showinfo("検出", f"設定しました:\n{c}")
        
    def open_server_folder(self):
        if os.path.isdir(self.dir_var.get()):
            os.startfile(self.dir_var.get())

    def open_mods_folder(self):
        m = os.path.join(self.dir_var.get(), "mods")
        os.makedirs(m, exist_ok=True)
        os.startfile(m)

    def add_mods(self):
        files = filedialog.askopenfilenames(filetypes=[("MOD (*.jar)", "*.jar")])
        if not files:
            return
        m = os.path.join(self.dir_var.get(), "mods")
        os.makedirs(m, exist_ok=True)
        for src in files:
            shutil.copy2(src, os.path.join(m, os.path.basename(src)))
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
            self.append_log("\n[システム] サーバー停止\n")
        self.root.after(100, self._poll_logs)

    def start_server(self):
        bat = self.bat_var.get().strip()
        if not os.path.exists(bat):
            messagebox.showerror("エラー", f"batファイルが見つかりません:\n{bat}")
            return
        s_dir = os.path.dirname(bat)
        self.dir_var.set(s_dir)

        # pause を無効化して bat ファイルをそのまま実行する（変数 %JAVA8_EXE% も正常に動く）
        with open(bat, "rb") as f:
            raw = f.read()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp932", errors="replace")

        lines = [
            line for line in text.splitlines()
            if line.strip().lower() != "pause"
        ]
        temp_bat = os.path.join(s_dir, "_gui_run_temp.bat")
        with open(temp_bat, "w", encoding="cp932", errors="replace", newline="\r\n") as f:
            f.write("\n".join(lines) + "\n")

        self.append_log(f"[起動] {os.path.basename(bat)} を実行します...\n\n")
        try:
            self.process = subprocess.Popen(
                ["cmd.exe", "/c", temp_bat],
                cwd=s_dir,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="cp932",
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
        self.send_command("stop")

    def backup_world(self):
        if self.process and self.process.poll() is None:
            messagebox.showwarning("起動中", "先にサーバーを停止してからバックアップしてください。")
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
        messagebox.showinfo("完了", f"バックアップを保存しました:\n{zip_path}")

    def reset_world(self):
        if self.process and self.process.poll() is None:
            messagebox.showwarning("起動中", "先にサーバーを停止してください。")
            return
        world_dir = os.path.join(self.dir_var.get(), "world")
        if not os.path.isdir(world_dir):
            messagebox.showinfo("確認", "world フォルダはすでに空です。起動すると新しいワールドが作られます。")
            return
        if messagebox.askyesno("確認", "現在の world フォルダを削除して作り直しますか？\n（※必要なら先にZIPバックアップを取ってください）"):
            shutil.rmtree(world_dir)
            messagebox.showinfo("完了", "world フォルダを削除しました。\n設定を保存してから「▶ 起動」を押すと新ワールドが生成されます。")


    def apply_memory_to_bat(self):
        gb = self.mem_var.get().strip()
        if not gb.isdigit() or int(gb) < 1:
            messagebox.showwarning("入力エラー", "1以上の数字を入力してください。")
            return
        bat = self.bat_var.get().strip()
        if not os.path.exists(bat):
            messagebox.showerror("エラー", "batファイルが見つかりません。")
            return
        with open(bat, "rb") as f:
            raw = f.read()
        try:
            enc = "utf-8"
            text = raw.decode(enc)
        except UnicodeDecodeError:
            enc = "cp932"
            text = raw.decode(enc, errors="replace")

        new_text = re.sub(r"-Xmx\d+[GMgm]", f"-Xmx{gb}G", text)
        new_text = re.sub(r"-Xms\d+[GMgm]", f"-Xms{gb}G", new_text)
        with open(bat, "w", encoding=enc, newline="\r\n") as f:
            f.write(new_text)

        jvm_txt = os.path.join(os.path.dirname(bat), "user_jvm_args.txt")
        if os.path.exists(jvm_txt):
            with open(jvm_txt, "r", encoding="utf-8", errors="ignore") as f:
                j_text = f.read()
            j_text = re.sub(r"-Xmx\d+[GMgm]", f"-Xmx{gb}G", j_text)
            j_text = re.sub(r"-Xms\d+[GMgm]", f"-Xms{gb}G", j_text)
            with open(jvm_txt, "w", encoding="utf-8", newline="\r\n") as f:
                f.write(j_text)

        messagebox.showinfo("完了", f"割り当てメモリを {gb}GB に変更しました！\n（次回起動時から有効になります）")


    def copy_local_ip(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
        except Exception:
            ip = socket.gethostbyname(socket.gethostname())
        port = self.prop_vars["server-port"].get().strip() or "25565"
        addr = ip if port == "25565" else f"{ip}:{port}"
        self.root.clipboard_clear()
        self.root.clipboard_append(addr)
        messagebox.showinfo("コピー完了", f"ローカルIPをクリップボードにコピーしました:\n{addr}")

    def pack_mcbk(self, world_dir: str, out_path: str):
        """独自バイナリフォーマット(.mcbk): [MAGIC:MCBK01][ファイル数][各ファイルのパス長・パス・サイズ・データ]をGzip高圧縮"""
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
            self.append_log("[荒らし対策] 1分ごとの自動バックアップ(.mcbk)を開始しました。\n")
            self._auto_backup_loop()
        else:
            self.append_log("[荒らし対策] 自動バックアップを停止しました。\n")

    def _auto_backup_loop(self):
        if not self.auto_bk_var.get():
            return
        threading.Thread(target=self._run_one_mcbk_backup, daemon=True).start()
        self.root.after(60000, self._auto_backup_loop)  # 60,000ミリ秒 = 1分ごと

    def _run_one_mcbk_backup(self):
        s_dir = self.dir_var.get()
        world_dir = os.path.join(s_dir, "world")
        if not os.path.isdir(world_dir):
            return
        running = self.process is not None and self.process.poll() is None
        if running:
            self.log_queue.put("[自動保存] save-off / save-all 実行中...\n")
            try:
                self.process.stdin.write("save-off\nsave-all\n")
                self.process.stdin.flush()
                time.sleep(1.5)
            except Exception:
                pass

        bk_dir = os.path.join(s_dir, "anti_grief_mcbk")
        os.makedirs(bk_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(bk_dir, f"world_{stamp}.mcbk")
        self.pack_mcbk(world_dir, out_path)

        # 容量圧迫を防ぐため最新30世代（直近30分分）だけ残して古いものを自動削除
        files = sorted(
            [os.path.join(bk_dir, f) for f in os.listdir(bk_dir) if f.endswith(".mcbk")]
        )
        for old in files[:-30]:
            try:
                os.remove(old)
            except OSError:
                pass

        if running:
            try:
                self.process.stdin.write("save-on\n")
                self.process.stdin.flush()
            except Exception:
                pass
        self.log_queue.put(f"[自動保存完了] {os.path.basename(out_path)}\n")

    def restore_mcbk(self):
        if self.process and self.process.poll() is None:
            messagebox.showwarning("起動中", "復元する前にサーバーを停止してください。")
            return
        s_dir = self.dir_var.get()
        bk_dir = os.path.join(s_dir, "anti_grief_mcbk")
        file_path = filedialog.askopenfilename(
            title="復元する .mcbk ファイルを選択",
            initialdir=bk_dir if os.path.isdir(bk_dir) else s_dir,
            filetypes=[("独自バックアップ (*.mcbk)", "*.mcbk")],
        )
        if not file_path:
            return
        if not messagebox.askyesno("復元確認", "現在の world を消去して、選択した時点の状態に戻しますか？"):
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

        messagebox.showinfo("復元完了", "ワールドを選択した時点に巻き戻しました！\n「▶ 起動」で再開できます。")


if __name__ == "__main__":
    root = tk.Tk()
    app = MCServerManagerApp(root)
    root.mainloop()
