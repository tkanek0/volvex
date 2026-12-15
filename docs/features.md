# 機能

## アプリ（`volvex app`）

```sh
uv run volvex app              # Volvex のウィンドウを開く
uv run volvex app --browser    # 同じ UI を既定のブラウザで開く
uv run volvex app --headless   # URL を表示するだけ
uv run volvex app --port 8765  # 待ち受けるポート（既定は空いているもの）
```

### 画面

| 場所 | 内容 |
|---|---|
| 上部バー | 接続状態，現在の会議と届け方（`channel` / `terminal`），聞き取りの一時停止／再開，**Talk: Off / Auto / Always**，今の状態（● Listen / ● Talk），■ Speaking – stop，**Talk now**，Settings |
| 左 | 会議の一覧と New meeting |
| 中央 | 表示中の会議のエージェント端末（そのまま入力できる） |
| 右 | トランスクリプト．Follow latest で最新に追従（ブラウザに保存） |
| 下部 | 聞き取り中のデバイス，言語，記録フォルダ |

### 会議の流れ

1. **New meeting**：タイトル，記録の root，エージェントを選ぶ．開始と同時に聞き取りが始まり，エージェントが中央の端末で起動する．エージェント自身のダイアログ（フォルダの信頼，更新，承認，Claude の開発用チャネルの確認）にはユーザーが答える．
2. 会議中：
   - エージェントの名前（エイリアス）が聞こえると，未送信の発話をまとめて送る．
   - 定期送信が ON なら，未送信の発話を一定間隔で送る（把握用．エージェントは話さない）．
   - **Talk**：`Off` は話さずテキストで返す．`Auto` は名前を呼ばれるか Talk now で Talk に入り，AI が話し終えてから一定時間で Listen に戻る．`Always` は発話をすべてすぐに送る（1 対 1 向け）．Talk 中は名前が無くても発話がすぐ届く．
   - **Talk now**（既定 Ctrl+Enter / ⌘+Enter）：Talk に入り，今すぐ答えるよう依頼する．**Stop speaking**（既定 Ctrl+. / ⌘+.）：AI の声を止める．ショートカットは端末にフォーカスがあっても効く．
   - エージェントは長い話の前に要点を話し，「続けてもよろしいですか？」と確認する．
   - 端末に直接指示を打てる．エージェントは最新のトランスクリプトを読んでから作業し，成果物は記録フォルダに保存する．
3. **End meeting… → End & write minutes**：聞き取りを止め，残りの発話を文字起こししてから，エージェントに `minutes.md` を書かせて終了する．**Finish now** で待たずに閉じる．

### Settings

変更はすぐに保存・反映される（聞き取り中も）．

- Meeting audio（ループバックで取り込むスピーカー），Your microphone
- Language（`ja` / `en` / `auto`），Transcript（`clean` / `verbatim`），区切りの無音長（秒）
- Sending to the agent：名前が聞こえたら送る，定期送信とその間隔，Talk が続く秒数
- Shortcuts：Talk now，Stop speaking（欄を押してからキーを押す．Esc で取り消し）
- Agent voice：声，速度，仮想マイク，モニター出力の ON/OFF とデバイス，Test voice（自分のスピーカーだけで鳴る）

## エージェント用 MCP ツール

| ツール | 内容 |
|---|---|
| `speak(text)` | 会議で話す．Talk が `off` なら断る．トランスクリプトに `ai` として記録する |
| `get_transcript(limit=40)` | 直近の発話を `[HH:MM:SS] speaker: text` で返す（最大 500） |

## コマンドライン

```sh
uv run volvex devices                       # スピーカー／マイクの一覧（* が既定）
uv run volvex listen                        # UI なしでコンソールに文字起こし
uv run volvex listen --save-segments DIR    # 発話ごとの WAV も保存
uv run volvex bench DIR                     # CPU での文字起こし速度を測る
uv run volvex voice-setup                   # VOICEVOX をダウンロード（利用規約への同意あり）
uv run volvex voice-test "こんにちは"        # 設定した声で話す
```

`listen` と `bench` は `--model`（Hugging Face のモデル ID．指定すると最新版を使う），`--language`，`--mode`，`--dtype` を受け付ける．`listen` は `--speaker`，`--mic`，`--no-mic`，`--min-silence`，`--log-dir`，`--no-log` も受け付ける．

## 設定ファイル

`~/.volvex/config.toml`（初回起動時に既定値で作成．`VOLVEX_HOME` でフォルダを変更できる）．アプリからの変更はコメントを残したまま書き戻す．

| キー | 内容 |
|---|---|
| `[audio] speaker` / `mic` | デバイス名の一部（`""` = 既定） |
| `[audio] language` / `mode` / `min_silence` | 文字起こしの言語，`clean` / `verbatim`，発話を区切る無音（秒） |
| `[behavior] talk` | `off` / `auto` / `always` |
| `[behavior] keyword` | 名前が聞こえたら送る |
| `[behavior] periodic` / `periodic_seconds` | 定期送信とその間隔（秒） |
| `[behavior] talk_window` | AI が話し終えてから Talk が続く秒数（`auto`） |
| `[keys] talk` / `stop` | ショートカット（例：`Mod+Enter`．`Mod` は Windows で Ctrl，macOS で Cmd） |
| `[recording] root` | 記録の既定 root（`""` = `~/.volvex/sessions`） |
| `[recording] recent` | 最近使った root（Volvex が管理） |
| `[voice] style_id` / `speed` | VOICEVOX の声と速度 |
| `[voice] output` | 仮想マイク（`""` = `CABLE Input` / `BlackHole` を自動検出） |
| `[voice] monitor` / `monitor_device` | ヘッドホンでも鳴らすか，そのデバイス |
| `[voice] dir` | VOICEVOX の置き場所（`""` = `~/.volvex/voicevox`） |
| `[voice.readings]` | 読み上げ前の置換（例：`Claude = "クロード"`） |
| `[minutes] instructions` | 議事録の依頼文（`{minutes_path}` `{transcript_path}` `{title}`） |
| `[[agents]]` | `name`，`kind`（`claude` / `codex`），`command`，`aliases` |

## データの置き場所

| 場所 | 内容 |
|---|---|
| `<root>/<YYYY-MM-DD-HHMM>-<title>/` | `transcript.md`，`transcript.jsonl`，`minutes.md` |
| `~/.volvex/config.toml` | 設定 |
| `~/.volvex/run/<id>/` | エージェントに渡す MCP 設定（チャネルの接続先を含む）と指示文（会議の終了時に削除） |
| `~/.volvex/voicevox/` | VOICEVOX のランタイム・声・辞書 |
| `~/.cache/huggingface/hub/` | 文字起こしモデル |
