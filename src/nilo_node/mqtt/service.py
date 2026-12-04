"""MQTT broker integration for remote commands and node notifications."""

from __future__ import annotations

import asyncio
import json
import logging
import ssl
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from pydantic import BaseModel

from nilo_node.config.models import AppConfig, MqttConfig
from nilo_node.mqtt.identity import resolve_node_mac, topic_format_kwargs
from nilo_node.mqtt.notifications import build_notification_payload

logger = logging.getLogger(__name__)

CommandHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class MqttStatus(BaseModel):
    enabled: bool
    connected: bool = False
    mock: bool = False
    subscribe_topic: str | None = None
    events_topic: str | None = None
    mac_address: str | None = None
    mac_compact: str | None = None
    last_error: str | None = None
    messages_received: int = 0


@dataclass
class MqttService:
    config: AppConfig
    node_id: str
    adapter_mac: str | None = None
    _handlers: dict[str, CommandHandler] = field(default_factory=dict)
    _task: asyncio.Task[None] | None = None
    _connected: bool = False
    _mock: bool = False
    _last_error: str | None = None
    _messages_received: int = 0
    _client: Any = None

    @property
    def mqtt(self) -> MqttConfig:
        return self.config.mqtt

    def set_adapter_mac(self, mac: str | None) -> None:
        self.adapter_mac = mac

    def _format_kwargs(self) -> dict[str, str]:
        return topic_format_kwargs(
            node_id=self.node_id,
            adapter_mac=self.adapter_mac,
            mqtt=self.mqtt,
        )

    def node_mac_address(self) -> str:
        return resolve_node_mac(
            node_id=self.node_id,
            adapter_mac=self.adapter_mac,
            mqtt=self.mqtt,
        )[0]

    def subscribe_topic(self) -> str:
        return self.mqtt.topic_template.format(**self._format_kwargs())

    def events_topic(self) -> str:
        return self.mqtt.events_topic_template.format(**self._format_kwargs())

    def register_handler(self, action: str, handler: CommandHandler) -> None:
        self._handlers[action] = handler

    def get_status(self) -> MqttStatus:
        mac, compact = resolve_node_mac(
            node_id=self.node_id,
            adapter_mac=self.adapter_mac,
            mqtt=self.mqtt,
        )
        return MqttStatus(
            enabled=self.mqtt.enabled,
            connected=self._connected,
            mock=self._mock,
            subscribe_topic=self.subscribe_topic() if self.mqtt.enabled else None,
            events_topic=self.events_topic() if self.mqtt.enabled else None,
            mac_address=mac,
            mac_compact=compact,
            last_error=self._last_error,
            messages_received=self._messages_received,
        )

    async def start(self) -> None:
        if not self.mqtt.enabled or self._task is not None:
            return

        if not self.mqtt.username or not self.mqtt.password:
            if self.mqtt.mock_when_unavailable:
                self._mock = True
                self._connected = True
                logger.warning("MQTT mock mode — set mqtt.username and mqtt.password")
                return
            logger.error("MQTT enabled but credentials missing")
            return

        self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self._connected = False
        self._client = None

    async def publish_notification(
        self,
        code: str,
        *,
        message: str | None = None,
        trace: str | None = None,
        meta: dict[str, Any] | None = None,
        occurred_at: datetime | None = None,
    ) -> dict[str, Any]:
        """Publica notificación v1 hacia nilo/nodes/{mac}/events."""
        if not self.mqtt.enabled:
            raise RuntimeError("MQTT deshabilitado")
        occurred = occurred_at or datetime.now(timezone.utc)
        mac = self.node_mac_address()
        body = build_notification_payload(
            code,
            mac_address=mac,
            message=message,
            trace=trace,
            meta=meta,
            occurred_at=occurred.isoformat(),
        )
        topic = self.events_topic()
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")

        if self._mock:
            logger.info("MQTT mock notification %s → %s: %s", code, topic, body)
            return {"ok": True, "mock": True, "topic": topic, "body": body}

        if self._client is None:
            raise RuntimeError("MQTT sin conexión activa — espera al broker o usa mock")

        try:
            await self._client.publish(topic, raw, qos=self.mqtt.qos)
            logger.info("MQTT notification published code=%s topic=%s", code, topic)
            return {"ok": True, "mock": False, "topic": topic, "body": body}
        except Exception as exc:
            logger.warning("MQTT publish notification failed: %s", exc)
            raise RuntimeError(str(exc)) from exc

    async def publish_event(self, event: str, payload: dict[str, Any] | None = None) -> None:
        """Obsoleto — usar publish_notification(code=...). Solo log en debug."""
        logger.debug("publish_event(%s) ignorado — usar publish_notification: %s", event, payload)

    def _validate_message_token(self, data: dict[str, Any]) -> bool:
        if not self.mqtt.require_message_token:
            return True
        expected = self.config.local_api.auth_token
        if not expected:
            return True
        token = data.get("token") or data.get("auth_token")
        return token == expected

    async def _dispatch(self, raw: bytes) -> None:
        self._messages_received += 1
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            logger.warning("MQTT invalid JSON on command topic")
            return

        if not self._validate_message_token(data):
            logger.warning("MQTT unauthorized command")
            return

        action = str(data.get("action") or "").strip()
        request_id = data.get("request_id")
        handler = self._handlers.get(action)
        if handler is None:
            logger.warning("MQTT unknown action: %s", action)
            return

        try:
            result = await handler(data.get("payload") or {})
            logger.info("MQTT action %s ok request_id=%s", action, request_id)
            if result:
                logger.debug("MQTT handler result: %s", result)
        except Exception as exc:
            logger.exception("MQTT handler %s failed", action)

    async def _run_loop(self) -> None:
        try:
            import aiomqtt
        except ImportError:
            if self.mqtt.mock_when_unavailable:
                self._mock = True
                self._connected = True
                logger.warning("aiomqtt not installed — MQTT mock mode")
                return
            self._last_error = "aiomqtt not installed"
            logger.error(self._last_error)
            return

        tls_context = ssl.create_default_context() if self.mqtt.use_tls else None
        topic = self.subscribe_topic()

        while True:
            try:
                async with aiomqtt.Client(
                    hostname=self.mqtt.broker_host,
                    port=self.mqtt.broker_port,
                    username=self.mqtt.username,
                    password=self.mqtt.password,
                    tls_context=tls_context,
                ) as client:
                    self._client = client
                    self._connected = True
                    self._last_error = None
                    await client.subscribe(topic, qos=self.mqtt.qos)
                    logger.info(
                        "MQTT connected — subscribe %s · publish %s",
                        topic,
                        self.events_topic(),
                    )

                    async for message in client.messages:
                        await self._dispatch(message.payload)

            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._connected = False
                self._client = None
                self._last_error = str(exc)
                logger.warning(
                    "MQTT disconnected (%s) — retry in %ss",
                    exc,
                    self.mqtt.reconnect_interval_sec,
                )
                await asyncio.sleep(self.mqtt.reconnect_interval_sec)