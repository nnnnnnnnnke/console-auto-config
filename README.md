# Console Auto Config

**コンソールケーブルの抜き差しを検知し、ネットワーク機器へconfigを自動投入するツール**

USB-Serial コンソールケーブルの接続を自動検知し、事前に用意したconfigファイルをシリアルコンソール経由でネットワーク機器に流し込みます。ラボ環境での初期セットアップやキッティング作業の効率化に最適です。

## 特徴

- **自動検知** — USB-Serial デバイスの接続をリアルタイムでポーリング監視
- **切断検知** — ケーブルの切断もログに記録
- **ベンダー非依存** — Cisco / Juniper / Arista / その他、シリアルコンソールを持つ全機器に対応
- **柔軟な設定** — ボーレート、前後コマンド、enable パスワードなどを YAML で管理
- **対話 / 自動 選択** — configファイルを引数で指定するか、起動時にメニューから選択
- **dry-run モード** — 送信前にconfigの内容をプレビュー
- **完全なログ** — 全セッションの TX/RX を自動保存
- **連続監視** — ケーブルを差し替えるだけで次の機器に同じconfigを投入

## 動作イメージ

```
╔══════════════════════════════════════════════════════╗
║   Console Auto Config - コンソール自動Config投入ツール  ║
╚══════════════════════════════════════════════════════╝

03:15:04 [INFO] コンソールケーブルの接続を待機中... (パターン: /dev/tty.usb*)
03:15:12 [INFO]   ★ 接続検知: /dev/tty.usbserial-1410
03:15:14 [INFO] シリアル接続確立: /dev/tty.usbserial-1410 (9600bps, 8N1)
03:15:14 [INFO] config投入開始 (25 行)
03:15:14 [INFO]   [1/25] TX: hostname SW-FLOOR1
03:15:14 [INFO]   [2/25] TX: enable secret ********
  ...
03:15:18 [INFO] ✅ config投入完了!
03:15:18 [INFO] 次のコンソールケーブル接続を待機します...
```

## 必要要件

- **Python** 3.7 以上
- **OS** — macOS / Linux（`/dev/tty.*` デバイスを使用）
- **コンソールケーブル** — USB-Serial アダプタ（FTDI / PL2303 / CH340 等）

## インストール

```bash
git clone https://github.com/nnnnnnnnnke/console-auto-config.git
cd console-auto-config
pip install -r requirements.txt
```

## クイックスタート

### 1. configファイルを用意する

`configs/` ディレクトリに投入したいconfigファイルを配置します。

```bash
# Cisco IOS の例
cat > configs/sw-floor1.cfg << 'EOF'
hostname SW-FLOOR1
enable secret Cisco123!
vlan 10
 name MANAGEMENT
vlan 20
 name USERS
interface Vlan10
 ip address 192.168.10.1 255.255.255.0
 no shutdown
interface range GigabitEthernet0/1-24
 switchport mode access
 switchport access vlan 20
 spanning-tree portfast
line console 0
 logging synchronous
end
EOF
```

### 2. 設定をカスタマイズする（任意）

`settings.yaml` を必要に応じて編集します。

```yaml
serial:
  baud_rate: 9600        # 機器に合わせて変更

config:
  pre_commands:          # config投入前に実行
    - "enable"
    - "configure terminal"
  post_commands:         # config投入後に実行
    - "end"
    - "write memory"
  enable_password: ""    # enableパスワード
```

### 3. 実行する

```bash
# コンソールケーブルを差すだけで自動投入（対話でconfigファイル選択）
python3 auto_config.py

# configファイルを指定
python3 auto_config.py -c sw-floor1.cfg

# 1台だけ投入して終了
python3 auto_config.py -c sw-floor1.cfg --once

# 送信内容の事前確認
python3 auto_config.py -c sw-floor1.cfg --dry-run
```

## 使い方（詳細）

### コマンドラインオプション

| オプション | 説明 | デフォルト |
|---|---|---|
| `-s`, `--settings` | 設定ファイルのパス | `settings.yaml` |
| `-c`, `--config` | 投入するconfigファイル名 | _(対話選択)_ |
| `--once` | 1回投入したら終了 | `false`（連続監視） |
| `--dry-run` | 送信せず内容のプレビューのみ | `false` |

### configファイルの書き方

- `configs/` ディレクトリ内にプレーンテキストで配置
- `!` または `#` で始まる行はコメントとしてスキップ
- 空行もスキップ
- 機器のCLIにそのまま入力する形式で記述

```
! これはコメント（スキップされる）
# これもコメント

hostname SWITCH-01
interface Vlan1
 ip address 10.0.0.1 255.255.255.0
 no shutdown
```

### 対話的なconfigファイル選択

`-c` オプションを省略すると、起動時にメニューが表示されます。

```
┌─ 投入するconfigファイルを選択 ─────────────────┐
│   1. sw-floor1.cfg                 (  25 行,   512 bytes) │
│   2. sw-floor2.cfg                 (  30 行,   620 bytes) │
│   3. router-core.cfg               (  80 行,  1840 bytes) │
│   0. キャンセル                                             │
└──────────────────────────────────────────────────┘

番号を入力 >
```

## 設定リファレンス（settings.yaml）

### serial — シリアル通信パラメータ

| キー | 型 | デフォルト | 説明 |
|---|---|---|---|
| `baud_rate` | int | `9600` | ボーレート |
| `data_bits` | int | `8` | データビット |
| `parity` | string | `"none"` | パリティ (`none` / `even` / `odd`) |
| `stop_bits` | int | `1` | ストップビット |
| `timeout` | int | `2` | 読み取りタイムアウト（秒） |

### monitor — デバイス監視設定

| キー | 型 | デフォルト | 説明 |
|---|---|---|---|
| `device_pattern` | string | `"/dev/tty.usb*"` | 監視するデバイスのglobパターン |
| `poll_interval` | float | `1.0` | ポーリング間隔（秒） |
| `connect_delay` | float | `2.0` | 検知後、接続までの待ち時間（秒） |

### config — Config投入設定

| キー | 型 | デフォルト | 説明 |
|---|---|---|---|
| `directory` | string | `"./configs"` | configファイルの格納ディレクトリ |
| `default_file` | string | `""` | デフォルトのconfigファイル名 |
| `line_delay` | float | `0.1` | 行送信間の待ち時間（秒） |
| `enable_password` | string | `""` | enableパスワード（空=スキップ） |
| `pre_commands` | list | `[]` | config投入前コマンド |
| `post_commands` | list | `[]` | config投入後コマンド |

### logging — ログ設定

| キー | 型 | デフォルト | 説明 |
|---|---|---|---|
| `directory` | string | `"./logs"` | ログの出力先ディレクトリ |
| `save_output` | bool | `true` | 機器の応答をファイルに保存するか |

## プロジェクト構成

```
console-auto-config/
├── auto_config.py          # メインスクリプト
├── settings.yaml           # ツール設定（ボーレート、監視パターン等）
├── configs/                # configファイル格納ディレクトリ
│   ├── example_cisco.cfg   # サンプル: Cisco IOS
│   └── example_juniper.cfg # サンプル: Juniper Junos
├── logs/                   # 実行ログ（自動生成）
├── requirements.txt        # Python依存パッケージ
└── README.md
```

## ユースケース例

### ラボ環境の一括初期セットアップ

20台のスイッチに同じ初期configを流す場合:

```bash
python3 auto_config.py -c initial-setup.cfg
# → ケーブルを差す → 自動投入 → 抜く → 次のスイッチに差す → 自動投入 → ...
```

### Cisco IOS の場合の推奨設定

```yaml
config:
  pre_commands:
    - "enable"
    - "configure terminal"
  post_commands:
    - "end"
    - "write memory"
  enable_password: "cisco"
```

### Juniper Junos の場合の推奨設定

```yaml
config:
  pre_commands:
    - "configure"
  post_commands:
    - "commit"
    - "exit"
  line_delay: 0.2   # Junosは少し待ちが必要な場合あり
```

### show コマンドの実行と結果保存

configファイルにshowコマンドを書いて実行結果をログに残すことも可能です:

```
! configs/show_commands.cfg
show version
show running-config
show ip interface brief
show vlan brief
```

```bash
python3 auto_config.py -c show_commands.cfg --once
# → logs/output_YYYYMMDD_HHMMSS.txt に応答が保存される
```

## トラブルシューティング

### デバイスが検知されない

```bash
# 接続中のシリアルデバイスを確認
ls /dev/tty.usb*

# Linux の場合
ls /dev/ttyUSB* /dev/ttyACM*
```

Linux環境では `settings.yaml` のパターンを変更してください:

```yaml
monitor:
  device_pattern: "/dev/ttyUSB*"
```

### Permission denied

```bash
# macOS: 通常は不要
# Linux: dialout グループに追加
sudo usermod -aG dialout $USER
# ログアウト→ログインで反映
```

### 文字化け / コマンドが通らない

- `baud_rate` が機器側と一致しているか確認（9600 / 115200 が一般的）
- `line_delay` を大きくしてみる（0.2 〜 0.5）
- 機器のコンソール設定を確認（`line console 0` の設定）

## ライセンス

MIT License

## 作成者

[@nnnnnnnnnke](https://github.com/nnnnnnnnnke)
