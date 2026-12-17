# 設計

Volvex は，PC のスピーカー出力とマイク入力の間に入り，会議の音声を AI エージェント（Claude Code / Codex）に聞かせ，エージェントの発言を音声合成して仮想マイクから会議に返すアプリ．会議ツールの API には依存しない（理由は decisions.md の 1）．

## 全体構成

```mermaid
flowchart LR
  subgraph PC
    SPK[スピーカー<br/>ループバック] --> L
    MIC[マイク] --> L
    subgraph Volvex["volvex app（Python プロセス）"]
      L[リスナー<br/>取り込み→VAD→文字起こし] --> MM[セッションマネージャー]
      MM --> LOG[(transcript.md / .jsonl)]
      MM -->|チャネル / PTY 注入| AG
      MCP[MCP サーバー<br/>speak / get_transcript /<br/>end_session / finish_session] --> MM
      MM --> VO[音声出力<br/>VOICEVOX]
      VO --> RT[音声ルーター]
      SRV[HTTP / WebSocket サーバー] <--> CORE[コア Volvex]
      CORE --- MM
      CORE --- L
    end
    AG[エージェント TUI<br/>claude / codex] -->|HTTP| MCP
    MIC --> RT
    RT --> CABLE[仮想マイク<br/>CABLE Input]
    RT -.モニター.-> HP[ヘッドホン]
    UI[UI ui/<br/>pywebview] <--> SRV
  end
  CABLE --> APP[会議アプリのマイク]
```

- **コア（`Volvex`，`core.py`）**：設定・リスナー・セッションマネージャー・音声出力をまとめる．UI の通信方式を知らず，変更は `emit` でイベントとして通知し，操作はメソッド呼び出しで受ける．
- **サーバー（`server.py`）**：127.0.0.1 だけで待ち受ける Starlette アプリ．UI 用の WebSocket（`/ws`），UI の静的ファイル，エージェント用の MCP（`/mcp/`），チャネルの中継へのストリーム（`/channel`）を提供する．
- **UI（`ui/`）**：React + xterm.js．`volvex app` は pywebview のウィンドウで開く（`--browser` で既定のブラウザ）．通常はビルド済みの `ui/dist` を Python サーバーが配信する．`--dev` では Python が Vite の開発サーバーを子プロセスとして起動し（npm を介さず node で直接起動する．`node` が Volta などのシムだと Vite はその子プロセスになるので，終了時はプロセスツリーごと止める．標準入力は渡さない：端末を渡すと Vite がショートカットのために端末を raw モードにし，強制終了では戻せず，起動元の端末が入力を表示しなくなる），ウィンドウはそちらを開く．Vite は `VOLVEX_BACKEND` で受け取った Python サーバーへ `/ws` を中継するので，UI だけがホットリロードされ，会議やエージェントはそのまま続く．Python 側は再読み込みしない（エージェントの PTY，聞き取り，モデルがプロセス内にあり，再起動すると会議が終わるため）．
- UI はつながると全体の状態（`snapshot`）を受け取る．セッションの文字起こしはそこに含めず，セッションを初めて表示したときに `load_transcript` で取り寄せる（直近 2000 発話）．以後はそのセッションの発話だけを `utterance` で追記する．過去のセッションが増えても，つなぐたびに全部を送らないため．

## 聞く：リスナー（`pipeline.py`）

```mermaid
flowchart LR
  A[スピーカーのループバック<br/>label=others] --> VA[VAD]
  B[マイク<br/>label=me] --> VB[VAD]
  VA --> Q[発話キュー]
  VB --> Q
  Q --> W[文字起こしワーカー<br/>1 スレッド] --> U[Utterance]
```

- 取り込み元ごとにスレッドを分け，「自分（me）」と「相手（others）」を入力の違いで区別する（話者分離はしない）．
- Silero VAD で 16kHz・512 サンプルのブロックを発話区間に区切る．文字起こしモデルが逐次入力に対応していないため，区間ごとに文字起こしする．
- 文字起こしは Cohere Transcribe 2 Nano を CPU で動かす（`transcribe/cohere_local.py`）．CPU 推論は並列にしても速くならないので，ワーカーは 1 つ．モデルは版（`NANO_REVISION`）を固定して読み込み，上流の更新で起動時に再ダウンロードが走らないようにしている．
- エージェントの声がヘッドホンからループバックに戻ってくるため，音声出力中は `others` の音を無音に置き換える（`mute`）．
- 設定変更は聞き取りを止めずに反映する．言語とモードは次の発話から，デバイスと区切りの無音長は取り込みだけを差し替える（`replace_sources`）．

## セッション：セッションマネージャー（`sessions.py`）

- 単位はセッション．会議にも，ユーザーとエージェントの 1 対 1 の作業にも使う．同時に動くのは 1 つ．
- 文字起こしは Volvex の記録フォルダ `~/.volvex/sessions/<YYYY-MM-DD-HHMM>-<title>/` に，`transcript.md`（人が読む）と `transcript.jsonl` として発話ごとに追記する．作業ディレクトリには何も作らない．
- エージェントはユーザーが選んだ **作業ディレクトリ** で起動する．開発ならリポジトリ，会議なら記録を置くフォルダ．既定値を持たないのは，エージェントがそこで動き，そこのルールに従うので，暗黙に決めると意図しない場所で作業させてしまうため．候補は最近使ったフォルダと，Claude Code（`~/.claude.json` の `hasTrustDialogAccepted`）/ Codex（`trust_level = "trusted"`）で信頼済みのフォルダ（`workdirs.py`）．
- 記録フォルダには `session.json` も置き，起動時に読み込んで閉じたセッションとして一覧に並べる（無いフォルダは並べない）．一覧はメモリだけに持たず，再起動しても Resume できるようにするため．文字起こしは `transcript.jsonl` から読み戻し，追記のたびにファイルを開き閉じする（閉じたセッションがファイルを開いたままにしない）．
- **Resume** は同じセッションを開き直す（同じ記録フォルダ，続きの番号）．エージェントには自分の会話を続けさせるため，会話 ID を `session.json` に控える．
  - Claude：起動時に Volvex が UUID を作って `--session-id` で渡し，再開では `--resume <id>` を付ける．
  - Codex：起動時に ID を指定できない．指示文に `Volvex session <id>` を入れておき，再開時に `$CODEX_HOME/sessions/**/rollout-*.jsonl`（開始より後に更新されたもの）からそれを含む記録を探して，先頭行の ID で `resume <id>` を付ける（`find_conversation`）．
  - どちらもプリセットの起動コマンドに足すだけなので，引数をそのまま渡すラッパーコマンドでもそのまま再開できる．再開時は新しい MCP の秘密を発行し，送る理由 `resumed` で再開を知らせる．
- エージェントは文字起こしを `get_transcript` で読む（番号でページ送りできる）．作業ディレクトリの外のファイルを読ませないので，読むたびの許可確認が要らない．
- 起動コマンドは設定のエージェントプリセット（`[[agents]]`）の `command` に，Volvex が MCP の接続先・許可するツール・会議の指示文を足したもの（`session/agents.py` の `extra_args`）．引数をそのまま渡すラッパーコマンドでも動く．
- 終了時は **締め（wrap-up）** を頼む．何を残すか（議事録，作業ログなど）と，どこにどんな名前で置くかは，リポジトリごとにルールが違う（議事録フォルダや `devlog/` の慣習，スキルの規約）．そこで Volvex は決めず，エージェントにセッションの内容と作業ディレクトリのルールから提案させ，ユーザーが声か端末で承認・修正する．締めは End & wrap up でも，ユーザーに声で頼まれたエージェントが `end_session` を呼んでも始まる（ツールの結果として締めの指示を返す）．締めの間も聞き取りを続け，ユーザー（`me`）の発話を送る理由 `wrapping` で届け，`speak` も許す．声で終わらせたなら声で締めまで済ませたいため．`others` は届けない（会議の後に聞こえる声は締めの相手ではない）．聞き取りはセッションが閉じたとき（`on_closed`）に止める．書き終えたエージェントが MCP の `finish_session` を呼ぶと，その返信が終わって入力待ちになった時点でエージェントを終了し，セッションを閉じる．締めの状態は `wrap`（`wrapping` → `done`．頼まなければ `skipped`，`finish_session` の前にエージェントが終わるか Finish now なら `unfinished`）．

```mermaid
sequenceDiagram
  actor U as ユーザー
  participant V as Volvex
  participant A as エージェント
  alt ボタン
    U->>V: End session → End & wrap up
    V->>A: 締めの依頼（wrap_up）
  else 声
    U->>A: 「終わりにしよう」
    A->>V: end_session()
    V-->>A: 締めの指示
  end
  A->>U: 残す記録の提案（場所・名前・内容）
  U->>A: 承認 / 修正（声は wrapping で届く）
  A->>A: 記録を書く
  A->>V: finish_session(files)
  V->>A: 入力待ちになったら終了させる
  V->>V: 聞き取りを止める
```

### いつ送るか：タイミングと Talk

送る理由（`RequestKind`）は次のとおり．同じ理由は送信待ちに 1 つだけ積み，送るときは，エージェントの状態の行と送った理由の行に，未送信の発話すべて（長ければ発話の番号の範囲と `get_transcript` の `start`）を続ける．

| 理由 | きっかけ |
|---|---|
| `addressed` | キーワード（`[behavior] keywords`）を含む発話（`keyword` が ON のとき） |
| `talk` | Talk 中の発話すべて，Send now（ボタン / ショートカット．理由の行は「the user pressed Send now」） |
| `periodic` | 未送信の発話があり，前回の送信から `periodic_seconds` 経過（把握用．話さない） |
| `resumed` | Resume で開き直した（それまでの発話は送信済みとみなす） |
| `wrapping` | 締めの間のユーザーの発話（状態の行は `Wrap-up`） |
| `wrap_up` | セッションの終了（締めの依頼文を添える） |

- キーワードは大文字小文字を区別せず部分一致で探す．ただし英数字で始まる（終わる）キーワードは，その前（後）が英数字でないときだけ一致させる．`AI` が `said` や `email` に反応しないためで，`AIの` のような日本語との連続は一致する．
- **発話の切れ目を待つ**：きっかけがあっても，人の発話が `pause_seconds` 途切れるまで送らない．一文ごとに送るとエージェントが毎回「黙っておく」と返して無駄が多いため，ひと続きの発言を 1 通にまとめる．途切れたかはリスナーが判定する（`Listener.quiet_since`）：どの音源の VAD も発話中でなく，文字起こし待ちのセグメントも無いときに，最後に発話が閉じた時刻を返す．発話が閉じるのは VAD の無音 `min_silence` の後なので，話し終えてから送るまでは約 `min_silence + pause_seconds`．聞き取りが止まっていれば常に途切れているとみなす．
- Send と締めの依頼は待たずに送る（Send はユーザーが送る時点を決めたもの）．Send は Talk に入り，`talk` を積んで待ちを解除する．
- 会話が途切れない間は定期送信も遅れる．定期送信は把握用なので許容する．

```mermaid
stateDiagram-v2
  Listen --> Talk: キーワードが聞こえた / Send
  Talk --> Talk: AI が話している間（窓を延長）
  Talk --> Listen: Talk に入るか最後に話してから listen_after 秒
```

- エージェントの状態は Listen と Talk の 2 つ．Talk mode（`[behavior] talk`）がどちらにいるかを決める：`off` は常に Listen（`speak` を断る），`auto` は上の状態遷移，`always` は常に Talk．
- 状態ごとの振る舞いは起動時の指示（`_INSTRUCTIONS`）で一度だけ渡し，各メッセージの先頭には状態と送った理由だけを書く（状態はモードの変更で会議の途中でも変わるため毎回付ける）．状態の行には方針を数語で添え，指示から外れにくくする：

| Talk mode | 状態 | 状態の行（方針） |
|---|---|---|
| Off | Listen | 話さない．入力を求められたらテキストで返す |
| Auto | Listen | 話さない |
| Auto | Talk | 頼まれていると確信できるか，自分とのやり取りの続きなら話す．迷ったら黙る |
| Always | Talk | 毎ターン答える．相づち・ノイズだけのときや明らかに他の人宛てのときだけ黙る．迷ったら話す |

```text
[Volvex] Meeting update
State: Talk (Talk mode Auto): when unsure, stay silent.
Sent because: you are in Talk.
New utterances since your last update:
[10:02:11] others: はい、続けてください
```
- AI の声の再生中は Talk の期限を延ばし続けるので，「続けてもよろしいですか？」への返事も名前なしで届く．

### どう届けるか：チャネルと PTY 注入

```mermaid
flowchart LR
  MM[セッションマネージャー] -->|チャネル接続済み| S["/channel ストリーム<br/>NDJSON"]
  S --> B["volvex.channel<br/>stdio MCP サーバー"] -->|notifications/claude/channel| C[Claude]
  MM -->|それ以外| P[PTY 注入<br/>アイドル・入力欄が空のとき] --> A[Claude / Codex]
```

- **チャネル（Claude）**：Claude は起動時に `volvex-channel`（`python -m volvex.channel`）を stdio の MCP サーバーとして立ち上げる．`--dangerously-load-development-channels=server:volvex-channel` で開発用チャネルとして読み込ませるので，起動のたびに確認が出る（ユーザーが答える）．中継は MCP の初期化が終わると Volvex の `/channel?token=…` に接続し，届いた行を `notifications/claude/channel`（`content` と `meta.kinds`）として渡す．Volvex はこの接続をもって「チャネル接続済み」とし，以後はアイドルかどうかを見ずに送る．作業中に届いたものは Claude 側が次のターンにまとめて渡す．入力欄を使わないので，ユーザーの入力と衝突せず，「ユーザーの発言」として履歴に混ざらない．
- **PTY 注入（Codex と，チャネルが接続していないとき）**：プロンプト行が見え，`esc to interrupt` やダイアログが無い状態が 1.5 秒続き，ユーザーが 3 秒打鍵しておらず，入力欄が空のときにブラケットペーストして Enter を押す（`session/agent.py`）．ダイアログには決して入力しない．Codex は長い貼り付けを速い打鍵として読み Enter を改行にしてしまうことがあるので，文が入力欄に残っていれば 1.5 秒ごとに Enter を送り直す（最大 10 秒）．
- **入力欄が空かの判定**（`session/agents.py`）：画面は pyte で再現する．入力欄は最後のプロンプト行（Claude は横線の直下のもの）から，空行（Codex）か横線（Claude）までの範囲．プレースホルダーや入力候補は dim か灰色で描かれるので，それ以外の文字があれば「入力あり」とする．pyte が捨てる dim 属性（SGR 2）は保持するようにしている．色が無い環境のために，Claude の `Try "…"` は文面でも見分ける．

## 話す：音声出力（`voice/`）

- エージェントは MCP の `speak` で話す．`speak` に渡した文だけが会議に聞こえ，通常の返答はユーザーにしか見えない．
- VOICEVOX CORE をプロセス内で使う．同期 API は合成中に GIL を握って取り込みを止めるので，asyncio API を専用のイベントループで動かす．
- 文ごとに分けて合成し，次の文を合成しながら今の文を再生する．合成した音は音声ルーターに渡し，デバイスは開かない．停止はルーターのキューを空にする．

### 音声ルーター（`audio/router.py`）

```mermaid
flowchart LR
  MIC[マイク 48 kHz] --> MB[マイクのバッファ<br/>目標 40 ms] --> MIX((+))
  TTS[AI の声<br/>48 kHz に変換] --> VQ1[声のキュー] --> MIX --> CABLE[仮想マイク]
  TTS --> VQ2[声のキュー] --> MON[モニター]
```

- 会議アプリのマイクは仮想マイク（既定は `CABLE Input` / `BlackHole` を自動検出）なので，アプリが動いている間は仮想マイクへのストリームを開いたままにし，マイクと AI の声を 10 ms ごとに足して書き続ける．AI の声はモニター（`[audio] speaker`，つまり会議が鳴るヘッドホン）にも別のストリームで流す．同じスピーカーのループバックで AI の声が「others」として文字起こしされないよう，AI の声が鳴っている間はループバックを無音にする（その間は相手の声も文字起こしされない）．1 文ごとにデバイスを開き直さないので，文の頭が欠けたり間が空いたりしない．
- マイクと仮想マイクは別々のクロックで動き，少しずつずれる．マイクの音はバッファに溜め，40 ms 溜まってから出し始める．100 ms を超えたら古い音を捨てて 40 ms に戻し，足りなくなったら無音を出して溜め直す．捨てた回数と足りなくなった回数は `AudioRouter.stats` で数える．
- 出力スレッドはデバイスの再生が進むのに合わせて書き込む（各ストリームの出力バッファは 30 ms）．同じプロセスのスレッドで動かしており，文字起こしや音声合成の負荷で途切れが増えるようなら別プロセスに移す．
- AI の声（VOICEVOX は 24 kHz）は線形補間で 48 kHz にする．
- マイクは文字起こしとは別のストリームで取り込む（WASAPI の共有モードなので同じマイクを複数開ける）．ルーターの状態（開いているか，失敗の理由，開いたデバイス）は音声出力の状態として UI に送る．
- Settings の Audio は開いている間 0.1 秒ごとに `get_levels` を送り，コアが前回からのピーク（ルーターのマイク・仮想マイク・モニターと，聞き取り中のリスナーのループバック）と途切れの回数を返す．常時送らないのは，見ていないときに WebSocket を流れ続けないようにするため．経路の警告（仮想デバイスの取り違え）はデバイス一覧を返すときにコアが組み立てる（`Volvex.devices`）．

## セキュリティ

- サーバーは 127.0.0.1 だけで待ち受ける．UI の WebSocket はエージェントの端末に入力できるので，起動ごとに作る秘密（ウィンドウの URL の `?t=`）を要求する．
- MCP の接続先とチャネルのストリームは会議ごとの秘密（`?token=`）で呼び出し元の会議を識別する．秘密を含むファイルは `~/.volvex/run/<id>/` に置き，会議の終了時に消す．
