# 機能

## インストール（`volvex install`）

```sh
uv run volvex install
```

`make install` に当たる．順に次を行い，何度実行してもよい（更新やフォルダの移動の後に実行し直す）．

1. UI をビルドする（`ui/` で `npm ci` と `npm run build`．Node.js が要る．`npm ci` はロックファイルどおりに入れ，書き換えない）．
2. VOICEVOX が無ければダウンロードする（約 1.8 GB．公式のダウンローダーが端末に利用規約を出し，同意を求める．同意しなければ声なしで続ける）．
3. Windows ではスタートメニューに「Volvex」を作る（`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Volvex.lnk`）．このチェックアウトの環境のコンソールを開かない起動用ファイル `volvex-app`（`.venv\Scripts\volvex-app.exe`）を指し，ウィンドウを開く．アイコンは `ui/public/volvex.ico`．出力は `~/.volvex/app.log` に書く．

Volvex を起動したままだと `uv` が `.venv` のファイルを置き換えられないので，閉じてから実行する．

## アプリ（`volvex app`）

スタートメニューの「Volvex」か，次のコマンドで開く．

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
| 上部バー | Talk mode（Off / Auto / Always），Settings，左右のペイン（Sessions とトランスクリプト）の表示／非表示．サーバーとの接続が切れると下に赤い帯（Disconnected from Volvex — reconnecting…）が出て，つながるまで操作できない |
| 左 | New session と Sessions（セッションの一覧．Volvex を再起動しても過去のセッションが並ぶ．アーカイブしたものは下の折りたたみ Archived (N) にまとまり，開くと見られる） |
| 中央 | 上に表示中の会議の状態（会議名，エージェント，届け方 `channel` / `terminal`，● Listen / ● Talk，送信待ち，作業ディレクトリ．マウスを乗せると文字起こしの場所と締めで保存したファイルも出る．締めの間は「Wrapping up」），■ Speaking – stop（live のセッションを表示しているときだけ），End session（締めの間は Finish now．閉じたセッションでは Resume と Archive / Unarchive）．その下にエージェント端末（そのまま入力できる．閉じたセッションでは入力できず，少し暗くなる） |
| 右 | トランスクリプト．上に聞き取りの一時停止／再開（live のセッションか締めの間のセッションを表示しているときだけ），下に Follow latest（最新に追従．上にスクロールすると OFF，ON にすると最下部へ）と **Send now** |
| 境目 | 左右のペインと中央の間の線をドラッグすると幅が変わる（180〜640 px）．幅と表示／非表示はブラウザごとに保存する（localStorage） |
| 下部 | Others' voice と Your voice のデバイス，言語 |

### 会議の流れ

1. **New session**：タイトル，作業ディレクトリ，エージェントを選ぶ．作業ディレクトリに既定値はなく，選ぶまで開始できない．候補は最近使ったフォルダと，Claude Code / Codex で信頼済みのフォルダ（隠しフォルダと AppData の下を除く）．ほかは「Choose another folder…」でホームとドライブからたどる．エージェントはここで動く．開始と同時に聞き取りが始まり，エージェントが中央の端末で起動する．エージェント自身のダイアログ（フォルダの信頼，更新，承認，Claude の開発用チャネルの確認）にはユーザーが答える．
2. 会議中：
   - キーワード（既定：AI，Claude / クロード，Codex / コーデックス，ChatGPT / チャットGPT）が聞こえると，未送信の発話をまとめて送る．英語のキーワードは単語として一致したときだけ（`AI` は `said` に反応しない）．
   - 定期送信が ON なら，未送信の発話を一定間隔で送る（把握用．エージェントは話さない）．
   - どのきっかけでも，人の発話が一定時間（既定 2 秒）途切れるまで待ってから送る．話している途中の文は 1 通にまとまる．
   - **Talk mode**（上部バー）：AI は Listen（話さない）か Talk（話せる）のどちらか．`Off` は常に Listen で，話さずテキストで返す．`Auto` はキーワードが聞こえるか Send now で Talk に入り，一定時間やり取りがなければ Listen に戻る．Talk では迷ったら黙る．`Always` は常に Talk で，毎ターン答える（迷ったら話す）．Talk 中はキーワードが無くても発話が届く．
   - **Send now**（トランスクリプト下部のボタン．既定 Ctrl+Enter / ⌘+Enter）：Talk に入り，未送信の発話を待たずにすぐ送る．答えるかはエージェントが判断する．必ず答えさせたいときは端末に打つ．**Stop speaking**（既定 Ctrl+. / ⌘+.）：AI の声を止める．ショートカットは端末にフォーカスがあっても効く．
   - エージェントは長い話の前に要点を話し，「続けてもよろしいですか？」と確認する．
   - 端末に直接指示を打てる．エージェントは最新のトランスクリプトを読んでから作業し，成果物は作業ディレクトリのルールに従って保存する．
3. **End session**：確認ダイアログが出る．
   - **End & wrap up**：エージェントに締めを頼む．エージェントはセッションの内容から残す記録（会議なら議事録，開発なら作業ログなど．無しでもよい）を判断し，作業ディレクトリのルール（CLAUDE.md，AGENTS.md，スキル，既存の記録フォルダとその命名）に従って，ファイルの場所・名前・内容を提案する．ユーザーが承認か修正を伝えると書き，`finish_session` を呼ぶ．Volvex はその返信が終わったらエージェントを終了してセッションを閉じる．締めの間も聞き取りは続き，ユーザー（`me`）の発話はエージェントに届くので，声でも答えられる（エージェントも Talk mode が Off でなければ声で答える）．聞き取りはセッションが閉じると止まる．
   - 声で「ここで終わりにしよう」などとエージェントに頼んでもよい：エージェントが MCP の `end_session` を呼び，End & wrap up と同じ締めに入る．
   - **End without wrap-up**：聞き取りを止め，残りの発話を文字起こししてから，文字起こしだけを残してすぐ閉じる．
   - 締めの途中でも **Finish now** で待たずに閉じられる．セッション一覧には wrapping up… / wrapped up / no wrap-up / wrap-up unfinished と出る．
4. **Resume**（閉じたセッション．ほかのセッションが動いていないとき）：同じセッションを開き直す．同じ作業ディレクトリ・同じ起動コマンドでエージェントが前回の会話の続きから起動し（Claude は `--resume`，Codex は `resume`），聞き取りが始まる．文字起こしは同じ記録フォルダに続きの番号で追記する．エージェントには再開したことを知らせる．開発の続きや，会議の内容の振り返りに使う．
5. **Archive**（閉じたセッション．一覧の項目にマウスを乗せると出る）：一覧の下の Archived にしまう．記録は消さない．**Unarchive** で一覧に戻す．Resume したセッションも一覧に戻る．

### Settings

変更はすぐに保存・反映される（聞き取り中も）．左の大項目を選ぶと右に項目が出る（右側だけスクロールする）．各項目の説明は項目名にマウスを乗せると出る．

| 大項目 | 項目 |
|---|---|
| Audio | 音声の経路図（下図）．左が Volvex に入ってくる音（IN），右が Volvex が流す音（OUT），中央が Volvex の中．ノードでデバイスを選ぶ：Others' voice（会議が鳴るスピーカー．ループバックで取り込む．仮想ケーブルは選択肢に出ない），Your voice（マイク．仮想ケーブルは選択肢に出ない），To others（仮想マイク．Your voice と同じ高さに置き，間の線はまっすぐ．選べるのは仮想ケーブルの入口だけ．`""` = 自動検出．各ノードの名前にマウスを乗せると説明が出る（To others では，会議アプリのマイクに仮想ケーブルのもう一端を選ぶ案内．OS で名前が違うのでデバイス名は出さない））．Agent voice から To you への線上のナイフスイッチ（AI の声を自分にも流すか．ON でレバーが線につながり，OFF で上がる．流す先は Others' voice のスピーカー）．デバイスの選択欄の既定値には実際のデバイス名が出る．各ノードは名前，レベルメーター（開いている間 0.1 秒ごと．Others' voice は聞き取り中だけ），デバイスの順に縦に並ぶ．図は欄の幅に合わせて縮む（横にスクロールしない）．線は流れているとき実線，止まっているとき灰色の点線，失敗しているとき赤の点線．下に警告と Refresh devices |
| Transcript | Language（`ja` / `en` / `auto`），Style（`clean` / `verbatim`），Utterance gap（発話を区切る無音，秒） |
| Behavior | Sending trigger：Keyword（ON/OFF とキーワードの一覧．1 行に 1 語，× で削除，下の欄で追加），Periodic（ON/OFF と間隔，秒）．Timing：Wait for pause（送る前に待つ発話の途切れ，秒），Back to Listen after（Auto で Talk に入ってから，または AI の声が止まってから Listen に戻るまで，秒） |
| Talk | Voice，Speed，Test voice（自分のスピーカーだけで鳴る） |

```mermaid
flowchart LR
  subgraph IN
    MA[Others' voice<br/>スピーカーのループバック]
    MIC[Your voice<br/>マイク]
  end
  subgraph Volvex
    TR[Transcript]
    AV[Agent voice]
    MIX((+))
  end
  subgraph OUT
    VM[To others<br/>仮想マイク]
    YOU[To you<br/>Others' voice のスピーカー]
  end
  MA --> TR
  MIC --> TR
  MIC --> MIX
  AV --> MIX --> VM --> APP[会議アプリのマイク<br/>CABLE Output]
  AV -- To you --> YOU
```

Audio の警告：仮想マイクが開けない，Others' voice または Your voice が仮想デバイス（「Default」が仮想ケーブルを指す場合．Windows の既定のスピーカー自体は問わない），マイクの経路の途切れ（直近 10 秒に足りなくなった回数と捨てた回数の合計．続いているときだけ出す）．Windows の「このデバイスを聴く」を OFF にする注意も常に出す．
| Shortcuts | 1 行に 1 つ：Send now，Stop speaking（欄を押してからキーを押す．Esc で取り消し） |

## エージェント用 MCP ツール

| ツール | 内容 |
|---|---|
| `speak(text)` | 声に出して話す．Talk が `off` なら断る．トランスクリプトに `ai` として記録する |
| `get_transcript(start=0, limit=40)` | 発話を `#番号 [HH:MM:SS] speaker: text` で返す．`start` を省くと直近，`start=1` から順にたどると全体（1 回に最大 200） |
| `end_session()` | ユーザーに頼まれてセッションを終え，締めに入る．締めの指示を返す．live でなければ断る |
| `finish_session(files)` | 締めを終えたことを知らせる（書いたファイルのパス）．締めを頼まれる前は断る |

## コマンドライン

```sh
uv run volvex devices                       # スピーカー／マイクの一覧（* が既定）
uv run volvex listen                        # UI なしでコンソールに文字起こし
uv run volvex listen --save-segments DIR    # 発話ごとの WAV も保存
uv run volvex bench DIR                     # CPU での文字起こし速度を測る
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
| `[sessions] recent` | 最近使った作業ディレクトリ（Volvex が管理） |
| `[voice] style_id` / `speed` | VOICEVOX の声と速度 |
| `[voice] output` | 仮想マイク（`""` = `CABLE Input` / `BlackHole` を自動検出）．Volvex の起動中はマイクと AI の声をここに流し続ける |
| `[voice] monitor` | AI の声を自分にも流すか（`[audio] speaker` のスピーカーで鳴る） |
| `[voice] dir` | VOICEVOX の置き場所（`""` = `~/.volvex/voicevox`） |
| `[voice.readings]` | 読み上げ前の置換（例：`Claude = "クロード"`） |
| `[wrap_up] instructions` | 締めの依頼文（`{title}`） |
| `[[agents]]` | `name`，`kind`（`claude` / `codex`），`command` |

## データの置き場所

| 場所 | 内容 |
|---|---|
| `~/.volvex/sessions/<YYYY-MM-DD-HHMM>-<title>/` | `transcript.md`，`transcript.jsonl`，`session.json`（一覧と Resume に使う．タイトル，作業ディレクトリ，エージェントと起動コマンド，エージェントの会話 ID，締めの状態，保存したファイル，アーカイブ済みか） |
| 作業ディレクトリの中 | 締めでエージェントが書く記録（場所と名前はユーザーと合意して決める） |
| `~/.volvex/config.toml` | 設定 |
| `~/.volvex/run/<id>/` | エージェントに渡す MCP 設定（チャネルの接続先を含む）と指示文（会議の終了時に削除） |
| `~/.volvex/voicevox/` | VOICEVOX のランタイム・声・辞書 |
| `~/.volvex/app.log` | スタートメニューから開いたときの出力（起動ごとに上書き） |
| `~/.cache/huggingface/hub/` | 文字起こしモデル |
