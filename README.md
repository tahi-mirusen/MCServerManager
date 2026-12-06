# MCServerManager

Minecraft（Java版 / MODサーバー）の起動・停止・MOD導入・設定変更・荒らし対策バックアップをGUIでまとめて管理できるWindows向けデスクトップツールです。

Python標準ライブラリ（`tkinter`）のみで構築されており、ビルド済みの `.exe` ファイル単体でも動作します。

## 主な機能

- **サーバー起動・安全停止**
  - 任意の `.bat` ファイル（`start.bat` / `run.bat` など）を選択して起動
  - コンソールログのリアルタイム表示と直接コマンド送信
  - `stop` コマンドによる安全なサーバー停止
- **MOD管理**
  - `.jar` ファイルを選択してサーバーの `mods` フォルダへワンクリック追加
  - `mods` フォルダ・サーバーフォルダのクイックオープン
- **プレイヤー管理（ワンクリックコマンド）**
  - `OP付与` / `BAN` / `BAN解除 (pardon)` / `Kick` / `ホワイトリスト追加`
- **`server.properties` GUI編集（前半・後半タブ）**
  - ゲームモード、難易度、最大人数、PvP、ホワイトリスト、コマンドブロック、飛行キック防止（`allow-flight`）
  - ポート番号、描画距離、シード値、ワールド種類（`DEFAULT` / `FLAT` スーパーフラット等）、モブ湧き設定
- **メモリ割り当て・ネットワーク補助**
  - 起動 `.bat`（および `user_jvm_args.txt`）の割り当てメモリ（`-Xmx` / `-Xms`）を画面から直接変更
  - ローカルIPアドレスのワンクリックコピー
- **ワールド保護・荒らし対策バックアップ**
  - 手動でのZIPバックアップ ＆ ワールド再生成（スーパーフラット反映用など）
  - **1分ごとの自動バックアップ（独自アーカイブ形式 `.mcbk`）**
    - サーバー稼働中でも `save-off` → `save-all` → パック → `save-on` を自動実行して安全に保存
    - 直近30世代の自動ローテーション保持
    - `.mcbk` ファイルからのワンクリック復元

## 使い方

### `.exe` 版を使う場合（推奨）
1. Releases（または `dist` フォルダ）から `MCServerManager.exe` をダウンロードして起動します。
2. 上部の「フォルダ選択」または「bat選択」から、既存のMinecraftサーバーフォルダと起動用 `.bat` ファイルを指定します。
3. 「▶ 起動」ボタンでサーバーを開始します。

### Pythonスクリプトから実行する場合
Python 3.10以降（Windows）がインストールされた環境で実行します（追加パッケージ不要）。

```bash
python SetupServer.py
```

### `.exe` へのビルド方法
```bash
pip install pyinstaller
pyinstaller --onefile --windowed --name "MCServerManager" SetupServer.py
```

## 独自バックアップ形式（`.mcbk`）について
`anti_grief_mcbk` フォルダ内に保存される `.mcbk` ファイルは、独自のバイナリヘッダ（`MCBK01`）とファイル構造メタデータをGzip圧縮した専用アーカイブです。ツールの「♻️ .mcbkから復元」ボタンから任意の時点（1分単位）へワールドを巻き戻せます。

## 動作環境
- OS: Windows 10 / Windows 11
- 対応サーバー: Minecraft Java Edition（バニラ / Forge / Fabric / NeoForge などの `.bat` 起動形式に対応）

## 注意事項
- `MCServerManager.exe` は個人ビルドの実行ファイルのため、初回起動時にWindows Defender SmartScreenの警告が表示される場合があります。「詳細情報」→「実行」から起動してください。
- Minecraft EULA（エンドユーザー使用許諾契約）に同意した上でご利用ください。
