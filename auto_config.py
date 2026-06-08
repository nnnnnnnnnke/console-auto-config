#!/usr/bin/env python3
"""
コンソールケーブル自動Config投入ツール

USB-Serial デバイスの抜き差しを検知し、
指定したconfigファイルをシリアルコンソール経由で自動投入する。
"""

import glob
import os
import sys
import time
import signal
import logging
import argparse
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Set, Tuple

import yaml
import serial


# ─────────────────────────────────────────────
#  ログ設定
# ─────────────────────────────────────────────
logger = logging.getLogger("console-auto-config")


def setup_logging(log_dir: str) -> None:
    """コンソール + ファイルのロガーをセットアップ"""
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    log_file = os.path.join(
        log_dir, f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    )

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )

    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(fmt)

    ch = logging.StreamHandler()
    ch.setFormatter(
        logging.Formatter("\033[96m%(asctime)s\033[0m [%(levelname)s] %(message)s",
                          datefmt="%H:%M:%S")
    )

    logger.setLevel(logging.DEBUG)
    logger.addHandler(fh)
    logger.addHandler(ch)
    logger.info(f"ログファイル: {log_file}")


# ─────────────────────────────────────────────
#  設定ファイル読み込み
# ─────────────────────────────────────────────
def load_settings(path: str) -> dict:
    """settings.yaml を読み込む"""
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# ─────────────────────────────────────────────
#  デバイス監視
# ─────────────────────────────────────────────
class DeviceMonitor:
    """指定パターンのシリアルデバイスの出現/消失を検知する"""

    def __init__(self, pattern: str, poll_interval: float = 1.0):
        self.pattern = pattern
        self.poll_interval = poll_interval
        self.known_devices: Set[str] = set()
        self._refresh()

    def _refresh(self) -> Set[str]:
        """現在のデバイス一覧を取得"""
        return set(glob.glob(self.pattern))

    def scan(self) -> Tuple[List[str], List[str]]:
        """
        1回スキャンして接続/切断されたデバイスを返す。
        Returns: (connected, disconnected)
        """
        current = self._refresh()
        connected = list(current - self.known_devices)
        disconnected = list(self.known_devices - current)
        self.known_devices = current
        return sorted(connected), sorted(disconnected)

    def wait_for_connect(self) -> str:
        """新しいデバイスが接続されるまでブロックし、デバイスパスを返す"""
        logger.info(f"コンソールケーブルの接続を待機中... (パターン: {self.pattern})")
        while True:
            connected, disconnected = self.scan()
            for dev in disconnected:
                logger.warning(f"  切断検知: {dev}")
            if connected:
                dev = connected[0]
                logger.info(f"  ★ 接続検知: {dev}")
                if len(connected) > 1:
                    logger.info(f"    (同時に {len(connected)} 台検知。最初の1台を使用)")
                return dev
            time.sleep(self.poll_interval)


# ─────────────────────────────────────────────
#  Configファイル選択
# ─────────────────────────────────────────────
def list_config_files(config_dir: str) -> List[str]:
    """configディレクトリ内のファイル一覧を取得"""
    p = Path(config_dir)
    if not p.exists():
        logger.error(f"configディレクトリが見つかりません: {config_dir}")
        return []
    files = sorted(
        f.name for f in p.iterdir()
        if f.is_file() and not f.name.startswith(".")
    )
    return files


def select_config_file(config_dir: str, default_file: str = "") -> Optional[str]:
    """
    投入するconfigファイルを選択する。
    default_file が指定されていればそれを使用、なければ対話選択。
    """
    files = list_config_files(config_dir)
    if not files:
        logger.error("configファイルが1つもありません。configs/ にファイルを配置してください。")
        return None

    # デフォルト指定あり
    if default_file:
        full_path = os.path.join(config_dir, default_file)
        if os.path.isfile(full_path):
            return full_path
        logger.error(f"指定されたconfigファイルが見つかりません: {default_file}")
        return None

    # 対話選択
    print("\n┌─ 投入するconfigファイルを選択 ─────────────────┐")
    for i, name in enumerate(files, 1):
        size = os.path.getsize(os.path.join(config_dir, name))
        lines = sum(1 for _ in open(os.path.join(config_dir, name), encoding="utf-8", errors="ignore"))
        print(f"│  {i:>2}. {name:<30s} ({lines:>4} 行, {size:>6} bytes) │")
    print("│   0. キャンセル                                  │")
    print("└──────────────────────────────────────────────────┘")

    while True:
        try:
            choice = input("\n番号を入力 > ").strip()
            idx = int(choice)
            if idx == 0:
                return None
            if 1 <= idx <= len(files):
                return os.path.join(config_dir, files[idx - 1])
            print("  → 範囲外です。もう一度入力してください。")
        except (ValueError, EOFError):
            print("  → 数字を入力してください。")


def read_config_lines(path: str) -> List[str]:
    """configファイルを読み込み、空行・コメント行を除いた行リストを返す"""
    lines = []
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.rstrip("\r\n")
            # 空行とコメント行(! や #)はスキップ
            stripped = line.strip()
            if stripped == "" or stripped.startswith("!") or stripped.startswith("#"):
                continue
            lines.append(line)
    return lines


# ─────────────────────────────────────────────
#  シリアル通信 & Config投入
# ─────────────────────────────────────────────
PARITY_MAP = {
    "none": serial.PARITY_NONE,
    "even": serial.PARITY_EVEN,
    "odd": serial.PARITY_ODD,
}


def open_serial(device: str, settings: dict) -> serial.Serial:
    """シリアルポートを開く"""
    s = settings["serial"]
    ser = serial.Serial(
        port=device,
        baudrate=s["baud_rate"],
        bytesize=s["data_bits"],
        parity=PARITY_MAP.get(s["parity"], serial.PARITY_NONE),
        stopbits=s["stop_bits"],
        timeout=s["timeout"],
    )
    logger.info(
        f"シリアル接続確立: {device} "
        f"({s['baud_rate']}bps, {s['data_bits']}{s['parity'][0].upper()}{s['stop_bits']})"
    )
    return ser


def send_line(ser: serial.Serial, line: str, line_delay: float) -> str:
    """1行送信し、機器の応答を読み取る"""
    ser.write((line + "\r\n").encode("ascii", errors="ignore"))
    ser.flush()
    time.sleep(line_delay)

    response = ""
    while ser.in_waiting:
        chunk = ser.read(ser.in_waiting).decode("ascii", errors="ignore")
        response += chunk
        time.sleep(0.05)
    return response


def push_config(
    ser: serial.Serial,
    config_lines: List[str],
    settings: dict,
    log_dir: str,
    save_output: bool,
) -> bool:
    """configを1行ずつ送信する"""
    cfg = settings["config"]
    line_delay = cfg["line_delay"]
    pre_commands = cfg.get("pre_commands", [])
    post_commands = cfg.get("post_commands", [])
    enable_password = cfg.get("enable_password", "")

    total = len(pre_commands) + len(config_lines) + len(post_commands)
    sent = 0
    output_lines: List[str] = []

    def _send(line: str, label: str = ""):
        nonlocal sent
        sent += 1
        progress = f"[{sent}/{total}]"
        resp = send_line(ser, line, line_delay)
        display_line = line if "password" not in label.lower() else "********"
        logger.info(f"  {progress} TX: {display_line}")
        if resp.strip():
            for r in resp.strip().splitlines():
                logger.debug(f"         RX: {r}")
        output_lines.append(f"TX: {line}")
        if resp.strip():
            output_lines.append(f"RX: {resp.strip()}")

    try:
        # 初回 Enter (プロンプト表示のため)
        logger.info("初回 Enter 送信 (プロンプト表示)")
        send_line(ser, "", 1.0)

        # enable パスワード
        if enable_password:
            logger.info("enable モードに遷移")
            send_line(ser, "enable", 0.5)
            send_line(ser, enable_password, 0.5)

        # pre_commands
        if pre_commands:
            logger.info(f"前処理コマンド実行 ({len(pre_commands)} 件)")
            for cmd in pre_commands:
                _send(cmd, "pre")

        # メインconfig投入
        logger.info(f"config投入開始 ({len(config_lines)} 行)")
        for line in config_lines:
            _send(line, "config")

        # post_commands
        if post_commands:
            logger.info(f"後処理コマンド実行 ({len(post_commands)} 件)")
            for cmd in post_commands:
                _send(cmd, "post")

        logger.info("✅ config投入完了!")

        # 出力ログ保存
        if save_output and output_lines:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            out_path = os.path.join(log_dir, f"output_{ts}.txt")
            with open(out_path, "w", encoding="utf-8") as f:
                f.write("\n".join(output_lines))
            logger.info(f"機器応答ログ: {out_path}")

        return True

    except serial.SerialException as e:
        logger.error(f"シリアル通信エラー: {e}")
        return False


# ─────────────────────────────────────────────
#  メインループ
# ─────────────────────────────────────────────
class GracefulExit:
    """Ctrl+C でクリーンに終了するためのハンドラ"""
    exit_requested = False

    def __init__(self):
        signal.signal(signal.SIGINT, self._handler)
        signal.signal(signal.SIGTERM, self._handler)

    def _handler(self, signum, frame):
        logger.info("\n終了シグナルを受信しました。クリーンアップ中...")
        self.exit_requested = True


def print_banner():
    """起動バナーを表示"""
    print("""
\033[96m╔══════════════════════════════════════════════════════╗
║   Console Auto Config - コンソール自動Config投入ツール  ║
╠══════════════════════════════════════════════════════╣
║  コンソールケーブルを接続すると自動でconfigを投入します  ║
║  終了: Ctrl + C                                      ║
╚══════════════════════════════════════════════════════╝\033[0m
""")


def main():
    parser = argparse.ArgumentParser(description="コンソールケーブル自動Config投入ツール")
    parser.add_argument(
        "-s", "--settings",
        default="settings.yaml",
        help="設定ファイルのパス (default: settings.yaml)",
    )
    parser.add_argument(
        "-c", "--config",
        default="",
        help="投入するconfigファイル名 (指定しない場合は対話選択)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="1回投入したら終了する (デフォルトは連続監視)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="実際には送信せず、投入予定のconfigを表示するだけ",
    )
    args = parser.parse_args()

    # 設定読み込み
    settings = load_settings(args.settings)
    log_dir = settings["logging"]["directory"]
    setup_logging(log_dir)
    print_banner()

    logger.info("設定ファイル読み込み完了")
    logger.info(f"  シリアル: {settings['serial']['baud_rate']}bps")
    logger.info(f"  デバイスパターン: {settings['monitor']['device_pattern']}")

    # configファイル選択
    config_dir = settings["config"]["directory"]
    default_file = args.config or settings["config"]["default_file"]
    config_path = select_config_file(config_dir, default_file)
    if config_path is None:
        logger.info("configファイルが選択されませんでした。終了します。")
        sys.exit(0)

    config_lines = read_config_lines(config_path)
    logger.info(f"configファイル: {config_path} ({len(config_lines)} 行)")

    # dry-run モード
    if args.dry_run:
        print("\n── dry-run: 以下のコマンドが投入されます ──")
        for cmd in settings["config"].get("pre_commands", []):
            print(f"  [pre]  {cmd}")
        for line in config_lines:
            print(f"  [cfg]  {line}")
        for cmd in settings["config"].get("post_commands", []):
            print(f"  [post] {cmd}")
        print("── dry-run 完了 ──\n")
        sys.exit(0)

    # デバイス監視ループ
    monitor = DeviceMonitor(
        pattern=settings["monitor"]["device_pattern"],
        poll_interval=settings["monitor"]["poll_interval"],
    )
    graceful = GracefulExit()
    connect_delay = settings["monitor"]["connect_delay"]
    session_count = 0

    while not graceful.exit_requested:
        try:
            # 接続待ち
            device = monitor.wait_for_connect()
            if graceful.exit_requested:
                break

            # 接続ディレイ (デバイス安定化待ち)
            logger.info(f"接続安定化待ち ({connect_delay}秒)...")
            time.sleep(connect_delay)

            # シリアルポートオープン
            ser = open_serial(device, settings)

            try:
                # config投入
                success = push_config(
                    ser=ser,
                    config_lines=config_lines,
                    settings=settings,
                    log_dir=log_dir,
                    save_output=settings["logging"]["save_output"],
                )
                session_count += 1
                status = "成功" if success else "失敗"
                logger.info(f"セッション #{session_count} {status} (デバイス: {device})")

            finally:
                ser.close()
                logger.info(f"シリアルポートクローズ: {device}")

            if args.once:
                logger.info("--once モード: 1回投入完了。終了します。")
                break

            logger.info("次のコンソールケーブル接続を待機します...\n")

        except serial.SerialException as e:
            logger.error(f"シリアルエラー: {e}")
            logger.info("5秒後にリトライします...")
            time.sleep(5)
        except Exception as e:
            logger.error(f"予期しないエラー: {e}", exc_info=True)
            logger.info("5秒後にリトライします...")
            time.sleep(5)

    logger.info(f"終了。合計 {session_count} 回のconfig投入を実行しました。")


if __name__ == "__main__":
    main()
