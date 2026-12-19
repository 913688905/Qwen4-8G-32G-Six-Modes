"""Windows launcher for the dedicated, local Xiaoqian desktop-pet backend."""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import sys

from access import secret

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
EXAMPLE = ROOT / "config" / "xiaoqian.example.json"


class SetupError(Exception):
    pass


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SetupError("設定欄位重複。")
        result[key] = value
    return result


def settings(runtime=RUNTIME, *, create=False):
    path = runtime / "xiaoqian.json"
    if create and not path.exists():
        runtime.mkdir(exist_ok=True, parents=True)
        try:
            with path.open("x", encoding="utf-8") as out:
                out.write(EXAMPLE.read_text(encoding="utf-8"))
        except FileExistsError:
            pass
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    except (OSError, ValueError, RecursionError):
        raise SetupError("無法讀取 runtime/xiaoqian.json。請執行 init，或檢查 UTF-8 JSON。") from None
    if isinstance(data, dict):
        data.setdefault("allow_search", False)
    expected = {"port", "qwen_base", "name", "persona", "idle_seconds", "allow_images", "allow_search",
                "gpu_reader", "release_after_view", "voice_text", "voice_locale"}
    if not isinstance(data, dict) or set(data) != expected:
        raise SetupError("設定欄位不完整或不支援，請對照 config/xiaoqian.example.json。")
    port = data["port"]
    if type(port) is not int or not 1024 <= port <= 65535 or port in (8080, 18080, 18081):
        raise SetupError("port 需為 1024 至 65535，避開 8080、18080、18081。")
    if type(data["idle_seconds"]) is not int or not 1 <= data["idle_seconds"] <= 1800:
        raise SetupError("idle_seconds 需為 1 至 1800 的整數。")
    for key in ("allow_images", "allow_search", "gpu_reader", "release_after_view", "voice_text"):
        if type(data[key]) is not bool:
            raise SetupError(f"{key} 需為 true 或 false。")
    for key, limit in (("name", 48), ("persona", 1500), ("voice_locale", 35), ("qwen_base", 1024)):
        value = data[key]
        if (not isinstance(value, str) or len(value) > limit or "\0" in value
                or (key != "qwen_base" and not value.strip())):
            raise SetupError(f"請檢查 {key} 欄位。")
    if not re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", data["voice_locale"]):
        raise SetupError("voice_locale 請使用語言代碼，例如 zh-TW。")
    if data["qwen_base"] and not Path(data["qwen_base"]).is_absolute():
        raise SetupError("qwen_base 請留空或填入完整的本機路徑。")
    return data


def pet_secret(runtime=RUNTIME, *, create=False):
    try:
        key = secret(runtime / "xiaoqian.dpapi", create=create)
        if not re.fullmatch(r"[a-f0-9]{64}", key):
            raise ValueError
        return key
    except Exception:
        raise SetupError("專用金鑰無法讀取。請用原 Windows 帳戶操作，首次使用請執行 init。") from None


def check_install(config):
    # paths.py loads the registry at import time. No module depending on it above here.
    if config["qwen_base"]:
        os.environ["QW4_BASE"] = config["qwen_base"]
    if " " in str(RUNTIME) or RUNTIME.resolve() != RUNTIME.absolute():
        raise SetupError("模型暫存目錄須為無空格的本機實體路徑。")
    try:
        from paths import arg, verified_switcher_path
        verified_switcher_path()
    except Exception:
        raise SetupError("請檢查 qwen_base、modes_registry.json 和相符版本的模式切換器。") from None
    try:
        from catalog import candidate
        from contract import ObservationCount
        profile = candidate("6", 4096)
        cfg = profile.cfg
        ObservationCount.version(profile.base)
        for file in (cfg["exe"], arg(cfg, "--native"), arg(cfg, "--native-dense-gguf"),
                     arg(cfg, "--ple-gguf")):
            if not Path(file).is_file():
                raise FileNotFoundError
        if not Path(arg(cfg, "--pack")).is_dir():
            raise FileNotFoundError
    except Exception:
        raise SetupError("請檢查 ①③ Strata 設定、IQ3 模型、專家包、PLE、視覺投影及分詞檔。") from None


def probe(port, key):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        client.request("GET", "/health", headers={"Authorization": "Bearer " + key})
        response = client.getresponse()
        if response.status != 200:
            raise SetupError("小千後端拒絕連線，請檢查專用金鑰與埠號。")
        status = json.loads(response.read(4096))
        if status.get("service") != "xiaoqian" or status.get("api_version") != 1:
            raise SetupError("埠號未對應小千後端。")
        return {"online": True, "loaded": status["loaded"] is True, "busy": status["busy"] is True}
    finally:
        client.close()


def cloud_command(cmd):
    from xiaoqian_cloud_api import init_cloud, grant, read_cloud, save_provider_key
    if cmd == "cloud-init":
        init_cloud(RUNTIME)
        print("請編輯 runtime/xiaoqian-cloud.json，然後執行 cloud-key。")
        return
    if not sys.stdout.isatty() or not sys.stdin.isatty():
        raise SetupError("雲端密鑰僅可在互動終端設定或顯示。")
    if cmd == "show-cloud-key":
        print(grant(RUNTIME))
        return
    import getpass
    cfg = read_cloud(RUNTIME, configuring=True)
    print(f"將綁定 {cfg['provider']} / {cfg['model']} / {cfg['endpoint']}")
    key = getpass.getpass("Provider API key: ")
    save_provider_key(RUNTIME, cfg, key)
    print("已加密保存。請確認 enabled 設定並重啟後端。")


def serve(config, key, cloud):
    from xiaoqian_pet_api import open_server
    with open_server(config, key, cloud=cloud) as server:
        print(f"小千  http://127.0.0.1:{server.server_port}/v1  ·  qwen4-mode-6", flush=True)
        print("按 Ctrl+C 停止。用另一個終端執行 Xiaoqian-Backend.cmd probe 可檢查連線。", flush=True)
        try:
            server.run()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="serve",
                        choices=("init", "check", "serve", "show-key", "probe",
                                 "cloud-init", "cloud-key", "show-cloud-key"))
    cmd = parser.parse_args().command
    try:
        create = cmd in ("init", "serve")
        config = settings(create=create)
        key = pet_secret(create=create)
        if cmd in ("cloud-init", "cloud-key", "show-cloud-key"):
            cloud_command(cmd)
        elif cmd == "init":
            print("專用設定與金鑰已就緒。設定在 runtime/xiaoqian.json，現有內容保持不變。")
        elif cmd == "show-key":
            if not sys.stdout.isatty():
                raise SetupError("請在互動終端顯示金鑰，勿寫入日誌。")
            print(key)
        elif cmd == "probe":
            print(json.dumps(probe(config["port"], key)))
        else:
            check_install(config)
            from xiaoqian_cloud_api import load_cloud
            try:
                cloud = load_cloud(RUNTIME)
            except Exception:
                msg = "雲端未啟用。請檢查目的地、模型和設定，再用 cloud-key 綁定金鑰。"
                if cmd == "check":
                    raise SetupError(msg) from None
                print(msg, file=sys.stderr)
                cloud = None
            print("雲端轉交已配置，需逐次確認。" if cloud else "雲端轉交已關閉。")
            if cmd == "check":
                print(f"本機設定與必要檔案檢查通過。埠號 {config['port']}。未載入模型。")
            else:
                serve(config, key, cloud)
        return 0
    except SetupError as exc:
        print(exc, file=sys.stderr)
    except OSError as exc:
        print("本機連接埠或檔案無法使用。請確認服務狀態和埠號。", type(exc).__name__, file=sys.stderr)
    except Exception as exc:
        print("小千後端操作失敗。", type(exc).__name__, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
