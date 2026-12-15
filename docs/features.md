# 機能

## アプリ（`volvex app`）

```sh
uv run volvex app              # Volvex のウィンドウを開く
uv run volvex app --browser    # 同じ UI を既定のブラウザで開く
uv run volvex app --headless   # URL を表示するだけ
uv run volvex app --port 8765  # 待ち受けるポート（既定は空いているもの）
uv run volvex app --dev        # UI をソースから配信し，保存するとすぐ反映（開発用．Node.js と ui/ の npm install が必要）
```

### 画面

| 場所 | 内容 |
|---|---|
| 上部バー | Talk mode（Off / Auto / Always），Settings．サーバーとの接続が切れると下に赤い帯（Disconnected from Volvex — reconnecting…）が出て，つながるまで操作できない |
| 左 | Sessions（会議の一覧）と New session |
| 中央 | 上に表示中の会議の状態（会議名，エージェント，届け方 `channel` / `terminal`，● Listen / ● Talk，送信待ち，記録フォルダ），■ Speaking – stop，End session．その下にエージェント端末（そのまま入力できる） |
| 右 | トランスクリプト．上に聞き取りの一時停止／再開，下に Follow latest（最新に追従．上にスクロールすると OFF，ON にすると最下部へ）と **Send now** |
| 下部 | 聞き取り中のデバイス，言語 |

### 会議の流れ

1. **New session**：タイトル，記録の root，エージェントを選ぶ．開始と同時に聞き取りが始まり，エージェントが中央の端末で起動する．エージェント自身のダイアログ（フォルダの信頼，更新，承認，Claude の開発用チャネルの確認）にはユーザーが答える．
2. 会議中：
   - キーワード（既定：AI，Claude / クロード，Codex / コーデックス，ChatGPT / チャットGPT）が聞こえると，未送信の発話をまとめて送る．英語のキーワードは単語として一致したときだけ（`AI` は `said` に反応しない）．
   - 定期送信が ON なら，未送信の発話を一定間隔で送る（把握用．エージェントは話さない）．
   - どのきっかけでも，人の発話が一定時間（既定 1.5 秒）途切れるまで待ってから送る．話している途中の文は 1 通にまとまる．
   - **Talk mode**（上部バー）：AI は Listen（話さない）か Talk（話せる）のどちらか．`Off` は常に Listen で，話さずテキストで返す．`Auto` はキーワードが聞こえるか Send now で Talk に入り，一定時間やり取りがなければ Listen に戻る．Talk では迷ったら黙る．`Always` は常に Talk で，毎ターン答える（迷ったら話す）．Talk 中はキーワードが無くても発話が届く．
   - **Send now**（トランスクリプト下部のボタン．既定 Ctrl+Enter / ⌘+Enter）：Talk に入り，未送信の発話を待たずにすぐ送る．答えるかはエージェントが判断する．必ず答えさせたいときは端末に打つ．**Stop speaking**（既定 Ctrl+. / ⌘+.）：AI の声を止める．ショートカットは端末にフォーカスがあっても効く．
   - エージェントは長い話の前に要点を話し，「続けてもよろしいですか？」と確認する．
   - 端末に直接指示を打てる．エージェントは最新のトランスクリプトを読んでから作業し，成果物は記録フォルダに保存する．
3. **End session → End & write minutes**：聞き取りを止め，残りの発話を文字起こししてから，エージェントに `minutes.md` を書かせて終了する．**Finish now** で待たずに閉じる．

### Settings

変更はすぐに保存・反映される（聞き取り中も）．左の大項目を選ぶと右に項目が出る（右側だけスクロールする）．各項目の説明は項目名にマウスを乗せると出る．

| 大項目 | 項目 |
|---|---|
| Audio | 音声の経路図（下図）．各ノードでデバイスを選ぶ：Meeting audio（ループバックで取り込むスピーカー），Microphone，Virtual mic（`""` = 自動検出），Monitor（ON/OFF とデバイス）．マイクから仮想マイクへの線上の Send（マイクを会議に流すか．OFF で会議ではミュート）．デバイスの選択欄の既定値には実際のデバイス名が出る．ノードの右にレベルメーター（開いている間 0.1 秒ごと．Meeting audio は聞き取り中だけ）．線は流れているとき実線，止まっているとき灰色の点線，失敗しているとき赤の点線．下に警告と Refresh devices |
| Transcript | Language（`ja` / `en` / `auto`），Style（`clean` / `verbatim`），Utterance gap（発話を区切る無音，秒） |
| Behavior | Keyword（ON/OFF とキーワードの一覧．1 行に 1 語，× で削除，下の欄で追加），Periodic（ON/OFF と間隔，秒），Wait for pause（送る前に待つ発話の途切れ，秒），Back to Listen after（Auto で Talk に入るか AI が最後に話してから Listen に戻るまで，秒） |
| Talk | Voice，Speed，Test voice（自分のスピーカーだけで鳴る） |

```mermaid
flowchart LR
  MA[Meeting audio] --> TR[Transcript]
  MIC[Microphone] --> TR
  MIC -- Send --> MIX((+))
  AV[Agent voice] --> MIX --> VM[Virtual mic] --> APP[会議アプリのマイク<br/>CABLE Output]
  AV --> MON[Monitor]
```

Audio の警告：仮想マイクが開けない，Windows の既定のスピーカーが仮想マイク（会議の音が会議に戻る），Meeting audio が仮想マイク，Microphone が仮想マイクのもう一端（CABLE Output など），Monitor が仮想デバイス，マイクの経路の途切れ（足りなくなった回数と捨てた回数）．Windows の「このデバイスを聴く」を OFF にする注意も常に出す．
| Shortcuts | 1 行に 1 つ：Send now，Stop speaking（欄を押してからキーを押す．Esc で取り消し） |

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
| `[behavior] listen_after` | `auto` で Listen に戻るまでの秒数（Talk に入るか AI が最後に話してから） |
| `[behavior] keyword` / `keywords` | キーワードが聞こえたら送るか，そのキーワードの一覧 |
| `[behavior] periodic` / `periodic_seconds` | 定期送信とその間隔（秒） |
| `[behavior] pause_seconds` | きっかけの後，人の発話がこの秒数途切れてから送る（0.5〜10） |
| `[keys] send` / `stop` | ショートカット（例：`Mod+Enter`．`Mod` は Windows で Ctrl，macOS で Cmd） |
| `[recording] root` | 記録の既定 root（`""` = `~/.volvex/sessions`） |
| `[recording] recent` | 最近使った root（Volvex が管理） |
| `[voice] style_id` / `speed` | VOICEVOX の声と速度 |
| `[voice] output` | 仮想マイク（`""` = `CABLE Input` / `BlackHole` を自動検出）．Volvex の起動中はマイクと AI の声をここに流し続ける |
| `[voice] mic_to_meeting` | マイクを仮想マイクに流すか（`false` = 会議ではミュート） |
| `[voice] monitor` / `monitor_device` | ヘッドホンでも鳴らすか，そのデバイス |
| `[voice] dir` | VOICEVOX の置き場所（`""` = `~/.volvex/voicevox`） |
| `[voice.readings]` | 読み上げ前の置換（例：`Claude = "クロード"`） |
| `[minutes] instructions` | 議事録の依頼文（`{minutes_path}` `{transcript_path}` `{title}`） |
| `[[agents]]` | `name`，`kind`（`claude` / `codex`），`command` |

## データの置き場所

| 場所 | 内容 |
|---|---|
| `<root>/<YYYY-MM-DD-HHMM>-<title>/` | `transcript.md`，`transcript.jsonl`，`minutes.md` |
| `~/.volvex/config.toml` | 設定 |
| `~/.volvex/run/<id>/` | エージェントに渡す MCP 設定（チャネルの接続先を含む）と指示文（会議の終了時に削除） |
| `~/.volvex/voicevox/` | VOICEVOX のランタイム・声・辞書 |
| `~/.cache/huggingface/hub/` | 文字起こしモデル |
