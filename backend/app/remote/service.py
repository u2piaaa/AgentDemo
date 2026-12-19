"""Lifetime of the optional loopback visitor socket and its outbound connector."""

import asyncio
from contextlib import nullcontext, suppress
from pathlib import Path
import secrets
import time
from typing import Literal

from fastapi import HTTPException
import h11
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol

from app.core.config import get_settings
from app.core.loopback import listeners
from app.remote.gateway import VisitorGateway
from app.remote.localhost_run import LocalhostRunTunnel, valid_origin as lhr_origin
from app.remote.openssh import openssh_status
from app.remote.tunnel import (
    RESERVED_PORTS,
    QuickTransport,
    QuickTunnel,
    TunnelError,
    connector_status,
    install_connector,
)
from app.remote.tunnl_gg import TunnlGG, valid_origin as tunnl_origin
from app.remote.visits import Visit, public_origin, stamp
from app.services.workspace_turn import targets

SSH_PROVIDERS = {"localhost_run": "localhost.run", "tunnl_gg": "tunnl.gg"}

ISSUES = {
    "missing": "需要先下载并校验 cloudflared，或选择自管隧道。",
    "unverified": "本机已有的连接器未通过校验，请检查文件版本和路径。",
    "unsupported": "自动隧道目前支持 Windows x64。也可以选择自管隧道。",
    "storage": "无法读写本机连接器目录，请检查目录权限。",
    "rate_limit": "发行源暂时限制下载，请稍后重试或手动安装连接器。",
    "network": "下载未完成，请检查网络或手动安装连接器。",
    "release": "发行文件的地址或大小不符合预期，已取消安装。",
    "checksum": "下载内容未通过校验，未安装连接器。",
    "invalid_port": "无法确认转发端口属于当前访客服务。",
    "busy": "连接器正在使用，请稍后重试。",
    "launch": "连接器未能启动，请检查本机网络和程序权限。",
    "quick_rate_limit": "Cloudflare 暂时限制申请临时地址（429）。切换协议无法解除限制，请稍后重试，或手动选择 tunnl.gg、localhost.run 或自管隧道。",
    "quick_rejected": "Cloudflare 拒绝了临时地址申请。本次未开启，请核对网络策略或选择自管隧道。",
    "quick_unavailable": "暂时无法从 Cloudflare 申请临时地址。请检查网络，稍后重试或选择自管隧道。",
    "quick_setup": "连接器在建立隧道前退出。本次未开启，请检查网络和连接器版本，或选择自管隧道。",
    "timeout": "连接超时。请检查本机网络能否访问 Cloudflare 的 7844 端口。若网络策略允许，可尝试 TCP（HTTP/2）或选择自管隧道。",
    "timeout_http2": "TCP 连接超时。请确认网络允许向 Cloudflare 的 TCP 7844 端口发起出站连接，或选择自管隧道。",
    "ssh_missing": "未找到系统 OpenSSH 客户端。请在 Windows 可选功能中安装后刷新，或选择其他方式。",
    "ssh_unsupported": "这台电脑不支持通过系统 OpenSSH 连接 {provider}。可以选择自管隧道。",
    "ssh_unverified": "无法验证系统 OpenSSH 或 {provider} 的身份。本次访问已关闭，请核对后再试。",
    "ssh_connect": "未能连接 {provider}。请检查网络是否允许出站连接 TCP 22，或选择其他方式。",
    "ssh_timeout": "连接 {provider} 超时。请稍后手动重试或选择其他方式。",
    "ssh_address": "未取得可信的 {provider} 临时地址。本次访问已关闭，请稍后重试。",
    "disconnected": "隧道已断开，本次访问已结束。请重新开启并分享新地址。",
}


def _issue_message(reason: str, mode: str) -> str:
    # Never expose connector output or an arbitrary host from a failed handshake.
    return ISSUES.get(reason, ISSUES["launch"]).format(provider=SSH_PROVIDERS.get(mode, "远程服务"))


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Status(Command):
    refresh: bool = False


class Install(Command):
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit_consent(cls, value):
        if value is not True:
            raise ValueError("请明确确认本次操作。")
        return value


class CancelInstall(Command):
    install_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class Current(Command):
    share_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class Start(Install):
    mode: Literal["custom", "quick", "localhost_run", "tunnl_gg"]
    # Only Cloudflare understands this option. Omit the default on round-tripping.
    transport: QuickTransport = Field(default="auto", exclude_if=lambda value: value == "auto")
    minutes: Literal[15, 60, 240, 480] = 15
    model_id: str = Field(default="local", max_length=80)
    origin: str | None = None
    port: int | None = Field(default=None, ge=1024, le=65535)

    @field_validator("minutes", mode="before")
    @classmethod
    def duration(cls, minutes):
        if type(minutes) is not int:
            raise ValueError("请选择有效时长。")
        return minutes

    @model_validator(mode="after")
    def validate_mode(self):
        if self.mode != "quick" and "transport" in self.model_fields_set:
            raise ValueError("只有 Cloudflare 临时地址接受连接方式选项。")
        if self.mode == "custom":
            if self.port is None or not self.origin or self.port in RESERVED_PORTS:
                raise ValueError("需要独立的转发端口和公开域名。")
            self.origin = public_origin(self.origin)
        elif self.port is not None or self.origin is not None:
            raise ValueError("临时地址不接受自定义端口和域名。")
        return self


class VisitorHTTPProtocol(H11Protocol):
    def data_received(self, data: bytes) -> None:
        # A completed Proactor read can arrive after close() and before connection_lost().
        # Uvicorn has already closed h11 on shutdown or keep-alive timeout (uvicorn#3256).
        if self.transport.is_closing():
            return
        super().data_received(data)

    def send_400_response(self, msg: str) -> None:
        # Disconnect the request before the parser replies. Its ASGI task can be queued
        # ahead of connection_lost(), or still be waiting for the rest of the body.
        if self.cycle is not None and not self.cycle.response_complete:
            self.cycle.disconnected = True
            self.cycle.message_event.set()
        # A route can finish before a reader detects a broken request body.
        # In that case a second HTTP response is invalid even on an open socket.
        if self.conn.our_state not in (h11.IDLE, h11.SEND_RESPONSE):
            self.transport.close()
            return
        super().send_400_response(msg)


class VisitorServer(uvicorn.Server):
    @classmethod
    def for_gateway(cls, gateway: VisitorGateway):
        return cls(
            uvicorn.Config(
                gateway,
                host="127.0.0.1",
                proxy_headers=False,
                lifespan="off",
                http=VisitorHTTPProtocol,
                ws="none",
                interface="asgi3",
                log_config=None,
                access_log=False,
                server_header=False,
                timeout_keep_alive=3,
                timeout_graceful_shutdown=2,
                limit_concurrency=48,
                h11_max_incomplete_event_size=16384,
            )
        )

    async def serve(self, sockets=None):
        # A background Task must not propagate SystemExit to the desktop event loop.
        try:
            await super().serve(sockets)
        except SystemExit as exc:
            raise RuntimeError("Unable to start visitor server") from exc

    def capture_signals(self):
        # Only the main workspace process owns Ctrl+C and shutdown.
        return nullcontext()


async def first_or_stop(job, halt: asyncio.Event):
    """Abort pending discovery immediately if the host revokes permission."""
    task = asyncio.create_task(job)
    stopped = asyncio.create_task(halt.wait())
    try:
        done, _ = await asyncio.wait([task, stopped], return_when=asyncio.FIRST_COMPLETED)
        if stopped in done:
            return None
        return task.result()
    finally:
        for pending in (stopped, task):
            if not pending.done():
                pending.cancel()
        await asyncio.gather(stopped, task, return_exceptions=True)


class RemoteService:
    """One instance per desktop. Owner commands are serialized by LocalAccess.mutex."""

    def __init__(self, home: Path, dist: Path, reserved: tuple[int, ...]):
        self.home = home
        self.dist = dist
        self.reserved = reserved
        self.visit: Visit | None = None
        self.state = "off"
        self.message: str | None = None
        self._issue: str | None = None
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._closing = False
        self._connector: str | None = None
        self._checked = 0.0
        self._openssh: str | None = None
        self._ssh_checked = 0.0
        self.owner = None
        self._install_id: str | None = None
        self._progress = None

    async def connector(self, *, refresh=False) -> str:
        # Do not rehash a large executable at every status poll. start() verifies again.
        if self._connector is None or refresh or time.monotonic() - self._checked > 30:
            job, install_id = self._task, self._install_id
            result = await connector_status(self.home)
            # The download may have finished or been replaced during this disk check.
            if job is not self._task or install_id != self._install_id:
                return self._connector or result
            self._connector = result
            self._checked = time.monotonic()
        return self._connector

    async def openssh(self, *, refresh=False) -> str:
        # Local capability only. Opening settings must never launch ssh or contact a relay.
        if self._openssh is None or refresh or time.monotonic() - self._ssh_checked > 30:
            try:
                self._openssh = await openssh_status()
            except Exception:
                # A broken optional Windows feature must not prevent a host from stopping.
                self._openssh = "unverified"
            self._ssh_checked = time.monotonic()
        return self._openssh

    async def status(self, code=None, *, refresh=False):
        openssh = await self.openssh(refresh=refresh)
        connector = await self.connector(refresh=refresh)
        visit = self.visit
        if visit:
            visit.prune()
            if not visit.active:
                self.revoke()
                visit = None
        data = {
            "state": self.state if visit or self.state in {"installing", "error"} else "off",
            "connector": connector,
            "openssh": openssh,
            "message": self.message,
            "issue": self._issue,
            "install_id": self._install_id if self.state == "installing" else None,
            "download": self._progress if self.state == "installing" else None,
            "share_id": visit.share_id if visit else None,
            "mode": visit.mode if visit else None,
            "transport": visit.transport if visit else None,
            "url": visit.origin if visit else None,
            "port": visit.port if visit else None,
            "model_id": visit.model.key if visit else None,
            "guests": len(visit.visitors) if visit else 0,
            "expires_at": stamp(visit.expires) if visit else None,
            "invite_expires_at": stamp(visit.invite_until) if visit else None,
            "invite_id": visit.invite_id if visit else None,
        }
        if code and visit and visit.invite_until:
            data["code"] = code
        return data

    def _available(self):
        if self._closing:
            raise HTTPException(409, "客户端正在关闭。")
        if self._task and not self._task.done():
            raise HTTPException(409, "已有操作进行中，请刷新远程访问状态。")

    async def install(self):
        self._available()
        if await self.connector(refresh=True) != "missing":
            raise HTTPException(409, "连接器状态已变化，请刷新核对，不会覆盖已有文件。")
        self._available()
        self._install_id = secrets.token_hex(16)
        self._progress = None
        self._issue = None
        self.state, self.message = "installing", None
        self._task = asyncio.create_task(self._install())
        return await self.status()

    def _finish_install(self, state: str, message: str | None):
        self.state, self.message = state, message
        self._install_id = None
        self._progress = None

    async def cancel_install(self, install_id: str):
        job = self._task
        # The owner may have already cancelled and restarted from another window.
        if self.state != "installing" or install_id != self._install_id or not job or job.done():
            return await self.status()
        job.cancel()
        message = None
        try:
            await asyncio.gather(job, return_exceptions=True)
            if self._task is job:
                ready = await self.connector(refresh=True) == "ready"
                message = "连接器已完成安装。" if ready else "已取消下载。"
        finally:
            if self._task is job:
                # If the request itself was interrupted, the next poll must check the file.
                if message is None:
                    self._connector = None
                self._finish_install("off", message)
        return await self.status()

    async def _install(self):
        current = asyncio.current_task()

        def progress(received, total):
            if current is self._task and self.state == "installing":
                self._progress = {"received": received, "total": total}

        try:
            await install_connector(self.home, progress=progress)
            if await self.connector(refresh=True) != "ready":
                raise TunnelError("checksum")
            self._finish_install("off", "连接器已安装并通过校验。请确认后手动开启访问。")
        except TunnelError as exc:
            self._finish_install("error", ISSUES.get(exc.code, ISSUES["network"]))
        except Exception:
            self._finish_install("error", ISSUES["storage"])

    async def start(self, config: Start, owner=None):
        self._available()
        if config.port in self.reserved:
            raise HTTPException(400, "请为访客入口选择独立的本机端口。")
        model = targets(get_settings()).get(config.model_id)
        if not model:
            raise HTTPException(400, "选择的模型已不可用，请刷新设置。")
        status = await self.connector()
        if config.mode == "quick" and status != "ready":
            status = await self.connector(refresh=True)
            if status != "ready":
                raise HTTPException(409, ISSUES[status])
        if config.mode in SSH_PROVIDERS:
            ssh = await self.openssh(refresh=True)
            if ssh != "ready":
                reason = f"ssh_{ssh}" if ssh in {"missing", "unsupported"} else "ssh_unverified"
                raise HTTPException(409, _issue_message(reason, config.mode))
        self._available()
        visit = Visit(config.mode, config.minutes, model, transport=config.transport)
        try:
            gateway = VisitorGateway(visit, self.dist)
        except (OSError, ValueError):
            raise HTTPException(503, "访客入口文件不完整，请更新应用或重新构建前端。") from None
        self._stop = asyncio.Event()
        self.state, self.message = "starting", None
        self._issue = None
        self.visit, self.owner = visit, owner
        code = visit.invite()
        self._task = asyncio.create_task(self._serve(visit, config, gateway))
        return await self.status(code)

    async def _serve(self, visit: Visit, config: Start, gateway: VisitorGateway):
        final, note = "off", None
        try:
            with listeners(config.port or 0) as sockets:
                visit.port = sockets[0].getsockname()[1]
                if visit.port in self.reserved or visit.port in RESERVED_PORTS:
                    raise OSError("Reserved port")
                await self._run(visit, config, gateway, sockets)
                if time.time() >= visit.expires or time.monotonic() >= visit.deadline:
                    note = "本次远程访问已到期。"
        except TunnelError as exc:
            self._checked = self._ssh_checked = 0
            reason = exc.code
            if reason == "timeout" and visit.transport == "http2":
                reason = "timeout_http2"
            self._issue = reason if reason in ISSUES else "launch"
            final, note = "error", _issue_message(self._issue, config.mode)
        except OSError:
            final, note = "error", "端口不可用，请更换本机转发端口或检查端口占用。"
        except Exception:
            final, note = "error", "访客服务意外停止，已关闭访问。"
        finally:
            visit.close()
            self.visit, self.owner = None, None
            self.state, self.message = final, note

    async def _run(self, visit, config, gateway, sockets):
        server = VisitorServer.for_gateway(gateway)
        tunnel = None
        runner = asyncio.create_task(server.serve(sockets=sockets))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if runner.done() or self._stop.is_set():
                        return
                    await asyncio.sleep(0.02)
            origin = config.origin
            if config.mode != "custom":
                if config.mode == "quick":
                    tunnel = QuickTunnel(self.home)
                    start = tunnel.start(visit.port, transport=config.transport)
                else:
                    if config.mode == "localhost_run":
                        tunnel, valid_url = LocalhostRunTunnel(self.home), lhr_origin
                    elif config.mode == "tunnl_gg":
                        tunnel, valid_url = TunnlGG(self.home), tunnl_origin
                    else:
                        raise TunnelError("launch")
                    start = tunnel.start(visit.port)
                url = await first_or_stop(start, self._stop)
                if not url:
                    return
                try:
                    origin = public_origin(url)
                except ValueError:
                    raise TunnelError("disconnected") from None
                allowed = (
                    origin.endswith(".trycloudflare.com")
                    if config.mode == "quick"
                    else valid_url(url)
                )
                if not allowed or not tunnel.running:
                    raise TunnelError("disconnected")
            if self._stop.is_set() or not visit.active:
                return
            visit.origin = origin
            self.state = "active"
            while visit.active and not self._stop.is_set():
                if runner.done():
                    raise RuntimeError("Visitor listener exited")
                if tunnel and not tunnel.running:
                    raise TunnelError("disconnected")
                visit.prune()
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=0.5)
        finally:
            visit.close()
            # Terminate our connector before releasing its dedicated socket.
            try:
                if tunnel:
                    await tunnel.stop()
            finally:
                server.should_exit = True
                await runner

    def _current(self, share_id: str) -> Visit:
        visit = self.visit
        if not visit or not visit.active or visit.share_id != share_id:
            raise HTTPException(409, "远程访问状态已变化，请刷新后重试。")
        return visit

    async def invite(self, share_id: str):
        visit = self._current(share_id)
        if self.state != "active":
            raise HTTPException(409, "请等待连接建立。")
        return await self.status(visit.invite())

    def revoke(self):
        """Synchronously fence every pending/active visitor, including in-flight turns."""
        if self.visit:
            self.visit.close()
            self._stop.set()

    async def stop(self, share_id: str):
        self._current(share_id)
        self.revoke()
        await asyncio.shield(self._task)
        return await self.status()

    def begin_shutdown(self):
        if not self._closing:
            self._closing = True
            self.revoke()
            if self.state == "installing" and self._task and not self._task.done():
                self._task.cancel()
                self._finish_install("off", None)

    async def shutdown(self):
        self.begin_shutdown()
        if self._task is not None:
            await asyncio.gather(self._task, return_exceptions=True)
