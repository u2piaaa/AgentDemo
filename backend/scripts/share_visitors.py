"""Start the isolated visitor page for an operator-managed HTTPS tunnel."""

import argparse
import asyncio
from pathlib import Path
import select
import sys

from fastapi import HTTPException
from pydantic import ValidationError

from app.core.config import get_settings
from app.remote.service import RemoteService, Start
from app.services.workspace_turn import targets

ROOT = Path(__file__).resolve().parents[2]


def options(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="dedicated public HTTPS origin, no path")
    parser.add_argument("--port", type=int, default=17837, help="loopback visitor port (17837)")
    parser.add_argument("--minutes", type=int, choices=(15, 60, 240, 480), default=15)
    parser.add_argument(
        "--model",
        choices=("local", "default"),
        default="local",
        help="local excerpts, or explicitly allow your primary model",
    )
    return parser.parse_args(argv)


def key():
    """Never leave a blocked console reader behind after the server expires."""
    if sys.platform == "win32":
        import msvcrt

        if not msvcrt.kbhit():
            return None
        value = msvcrt.getwch()
        if value in ("\x00", "\xe0"):
            msvcrt.getwch()
            return None
        return value.lower()
    if select.select([sys.stdin], [], [], 0)[0]:
        value = sys.stdin.readline()
        return value.strip().lower() if value else "q"
    return None


async def serve(remote: RemoteService, config: Start):
    try:
        status = await remote.start(config)
        first = status.pop("code")
        while status["state"] == "starting":
            await asyncio.sleep(0.1)
            status = await remote.status()
        if status["state"] != "active":
            raise HTTPException(503, status["message"] or "访客入口未能启动。")
        print(f"本机入口就绪。请自行核对 HTTPS 转发，然后分开发送网址和安全码。\n{status['url']}")
        print("一次性安全码（最长 10 分钟有效）", first, flush=True)
        del first
        print("输入 N 换码，S 查看人数，Q 退出。非 Windows 终端按回车确认。", flush=True)
        while remote.visit and remote.visit.active:
            command = key()
            if command in {"q", "\x03", "\x1a", "\x04"}:
                break
            if command == "n":
                try:
                    invite = await remote.invite(status["share_id"])
                    print("一次性安全码", invite.pop("code"), flush=True)
                except HTTPException as exc:
                    print(exc.detail, flush=True)
            elif command == "s":
                print("当前访客数", (await remote.status())["guests"], flush=True)
            await asyncio.sleep(0.15)
        if remote.state == "error":
            raise HTTPException(503, remote.message)
    finally:
        await remote.shutdown()


def main(argv=None):
    args = options(argv)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("请在自己的交互终端运行，安全码不会写入管道或重定向日志。")
    try:
        config = Start(
            mode="custom",
            model_id=args.model,
            minutes=args.minutes,
            port=args.port,
            origin=args.origin,
            confirmed=True,
        )
        model = targets(get_settings()).get(args.model)
    except (ValidationError, ValueError):
        raise SystemExit("请核对独立 HTTPS 域名、访客端口和本机配置。") from None
    if not model:
        raise SystemExit("主模型不可用。请先配置服务，或改用默认的本地摘录。")
    print(f"将为 {config.origin} 提供 http://127.0.0.1:{config.port}，时长 {config.minutes} 分钟。")
    print("只转发此端口。访客临时使用各自的资料。请勿转发 5173、8000 或数据库端口。")
    print("HTTPS 隧道由你管理。中继可能处理来访者的安全码、Cookie、资料与对话。")
    if args.model == "default":
        print("访客问题、最多三轮历史和相关摘录会发给主模型服务，可能使用你的额度。")
        print("服务主机", ascii(model.host))
    else:
        print("本地摘录和图谱，不调用生成模型。")
    try:
        if input("确认开启请键入 START，其他输入取消。\n").strip() != "START":
            return
        remote = RemoteService(ROOT, ROOT / "frontend/dist", (5173, 8000))
        asyncio.run(serve(remote, config))
    except HTTPException as exc:
        raise SystemExit(exc.detail) from None
    except (KeyboardInterrupt, EOFError):
        pass
    print("本机访客入口已关闭。请同时停止自管隧道。")


if __name__ == "__main__":
    main()
