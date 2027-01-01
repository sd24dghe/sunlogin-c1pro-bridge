from __future__ import annotations

import hashlib
import json
import logging
import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

LOGGER = logging.getLogger("c1pro_bridge.mqtt")

# The MQTT poller talks to the Sunlogin cloud for every profile, independently
# of HA's own 30-second poll. Keep a floor and a bounded worker pool so a large
# profile set or a short --mqtt-poll-interval cannot flood the cloud API.
MIN_MQTT_POLL_INTERVAL = 30.0
MAX_MQTT_POLL_BACKOFF = 300.0
MAX_MQTT_POLL_WORKERS = 4


@dataclass(frozen=True)
class MqttConfig:
    host: str = "127.0.0.1"
    port: int = 1883
    username: str = ""
    password: str = ""
    topic_prefix: str = "c1pro-bridge"
    discovery_prefix: str = "homeassistant"
    discovery: bool = True
    tls: bool = False
    poll_interval: float = 30.0
    client_id: str = ""
    bridge_version: str = ""
    ca_certs: str = ""
    certfile: str = ""
    keyfile: str = ""
    tls_insecure: bool = False


class MqttBridge:
    """Optional MQTT publisher/consumer with Home Assistant discovery."""

    def __init__(self, pool: Any, config: MqttConfig) -> None:
        self.pool = pool
        self.config = config
        self._lock = threading.RLock()
        self._discovered: set[str] = set()
        self._command_map: dict[str, str] = {}
        self._published: dict[str, str] = {}
        self._stop_event = threading.Event()
        self._poll_thread: threading.Thread | None = None
        try:
            import paho.mqtt.client as mqtt
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise RuntimeError(
                "paho-mqtt is not installed; install with: pip install '.[mqtt]'"
            ) from exc
        self._mqtt = mqtt
        client_id = config.client_id or self._default_client_id()
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=mqtt.MQTTv311,
        )
        if config.username:
            self.client.username_pw_set(config.username, config.password or None)
        if config.tls:
            self.client.tls_set(
                ca_certs=config.ca_certs or None,
                certfile=config.certfile or None,
                keyfile=config.keyfile or None,
            )
            if config.tls_insecure:
                self.client.tls_insecure_set(True)
        self.client.reconnect_delay_set(min_delay=1, max_delay=60)
        self.poll_interval = max(
            MIN_MQTT_POLL_INTERVAL, float(config.poll_interval or 0.0)
        )
        if self.poll_interval > float(config.poll_interval or 0.0):
            LOGGER.info(
                "MQTT poll interval raised to %.0fs (minimum); requested %.1fs",
                self.poll_interval,
                float(config.poll_interval or 0.0),
            )
        self._poll_next: dict[str, float] = {}
        self._poll_failures: dict[str, int] = {}
        self.client.will_set(
            self.availability_topic, "offline", qos=1, retain=True
        )
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.on_disconnect = self._on_disconnect

    @property
    def availability_topic(self) -> str:
        prefix = self.config.topic_prefix.strip("/")
        return f"{prefix}/availability"

    def _default_client_id(self) -> str:
        host = socket.gethostname() or "c1pro"
        digest = hashlib.sha1(f"{host}-{os.getpid()}".encode("utf-8")).hexdigest()[:8]
        return f"c1pro-bridge-{digest}"

    def start(self) -> None:
        self.client.connect_async(self.config.host, self.config.port, keepalive=60)
        self.client.loop_start()
        self._poll_thread = threading.Thread(
            target=self._poll_loop, name="c1pro-mqtt-poll", daemon=True
        )
        self._poll_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._poll_thread is not None:
            self._poll_thread.join(timeout=5)
        try:
            info = self.client.publish(
                self.availability_topic, "offline", qos=1, retain=True
            )
            try:
                info.wait_for_publish(timeout=1.0)
            except Exception:
                pass
        except Exception:
            pass
        try:
            self.client.disconnect()
        except Exception:
            pass
        try:
            self.client.loop_stop()
        except Exception:
            pass

    def _node_id(self, state: Any) -> str:
        raw = str(getattr(state, "sn", "") or getattr(state, "profile", ""))
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
        return f"{getattr(state, 'profile', 'default')}_{digest}"

    def _topics(self, state: Any) -> tuple[str, str, str]:
        prefix = self.config.topic_prefix.strip("/")
        node_id = self._node_id(state)
        base = f"{prefix}/{node_id}"
        return node_id, f"{base}/state", f"{base}/set"

    def _discovery_topic(self, node_id: str) -> str:
        prefix = self.config.discovery_prefix.strip("/") or "homeassistant"
        return f"{prefix}/switch/c1pro_bridge_{node_id}/config"

    def _discovery_payload(self, state: Any) -> dict[str, Any]:
        node_id, state_topic, command_topic = self._topics(state)
        name = str(
            getattr(state, "device_name", "")
            or f"C1Pro {getattr(state, 'profile', 'default')}"
        )
        model = str(getattr(state, "model", "") or "C1Pro")
        return {
            "name": name,
            "unique_id": f"c1pro_bridge_{node_id}",
            "state_topic": state_topic,
            "command_topic": command_topic,
            "availability_topic": self.availability_topic,
            "payload_on": "ON",
            "payload_off": "OFF",
            "state_on": "ON",
            "state_off": "OFF",
            "device_class": "outlet",
            "device": {
                "identifiers": [f"c1pro_bridge_{node_id}"],
                "name": name,
                "manufacturer": "Sunlogin / Oray",
                "model": model,
                "sw_version": self.config.bridge_version,
            },
        }

    def _ensure_discovered(self, state: Any) -> None:
        if not getattr(state, "sn", ""):
            return
        node_id, _state_topic, command_topic = self._topics(state)
        with self._lock:
            if node_id in self._discovered:
                return
        if self.config.discovery:
            payload = json.dumps(
                self._discovery_payload(state),
                ensure_ascii=False,
                separators=(",", ":"),
            )
            self.client.publish(
                self._discovery_topic(node_id), payload, qos=1, retain=True
            )
        self.client.subscribe(command_topic, qos=1)
        with self._lock:
            self._discovered.add(node_id)
            self._command_map[command_topic] = str(state.profile)

    def publish_if_changed(self, state: Any, force: bool = False) -> None:
        if not getattr(state, "sn", ""):
            return
        self._ensure_discovered(state)
        value, meta = state.current_state()
        if value is None:
            return
        # Publish only confirmed state. The REST API exposes pending:true for
        # optimistic commands; MQTT consumers must not see an invented state
        # before the bridge has confirmed it with the cloud.
        if bool(meta.get("pending")) or bool(getattr(state, "pending", False)):
            return
        node_id, state_topic, _command_topic = self._topics(state)
        payload = "ON" if value else "OFF"
        with self._lock:
            if not force and self._published.get(node_id) == payload:
                return
            self._published[node_id] = payload
        self.client.publish(state_topic, payload, qos=1, retain=True)

    def _on_connect(
        self,
        client: Any,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any = None,
    ) -> None:
        failure = getattr(reason_code, "is_failure", reason_code != 0)
        if failure:
            print(f"mqtt=connect_failed:{reason_code}", flush=True)
            return
        self.client.publish(self.availability_topic, "online", qos=1, retain=True)
        print("mqtt=connected", flush=True)
        with self._lock:
            self._discovered.clear()
            self._command_map.clear()
            self._published.clear()
        for state in self.pool.all_states():
            try:
                self._ensure_discovered(state)
                self.publish_if_changed(state, force=True)
            except Exception:
                LOGGER.exception("MQTT discovery failed for %s", getattr(state, "profile", "?"))

    def _on_disconnect(self, *args: Any) -> None:
        LOGGER.info("MQTT disconnected")

    def _on_message(self, client: Any, userdata: Any, message: Any) -> None:
        if getattr(message, "retain", False):
            return
        with self._lock:
            profile = self._command_map.get(message.topic)
        if not profile:
            return
        payload = message.payload.decode("utf-8", "replace").strip().lower()
        if payload in ("on", "1", "true"):
            target = 1
        elif payload in ("off", "0", "false"):
            target = 0
        else:
            return
        try:
            state = self.pool.get(profile)
            state.request_state(target)
        except Exception:
            LOGGER.exception("MQTT command failed for profile %s", profile)

    def _poll_loop(self) -> None:
        interval = self.poll_interval
        with ThreadPoolExecutor(
            max_workers=MAX_MQTT_POLL_WORKERS,
            thread_name_prefix="c1pro-mqtt-poll",
        ) as executor:
            while not self._stop_event.is_set():
                now = time.monotonic()
                due: list[tuple[Any, str]] = []
                for state in self.pool.all_states():
                    profile = str(getattr(state, "profile", "") or "")
                    if not profile or not getattr(state, "sn", ""):
                        continue
                    if bool(getattr(state, "pending", False)):
                        continue
                    next_poll = self._poll_next.get(profile)
                    if next_poll is not None and now < next_poll:
                        continue
                    due.append((state, profile))
                futures = {
                    executor.submit(state.poll_status, True): (state, profile)
                    for state, profile in due
                }
                for future, (state, profile) in list(futures.items()):
                    try:
                        future.result()
                    except Exception as exc:
                        failures = self._poll_failures.get(profile, 0) + 1
                        self._poll_failures[profile] = failures
                        delay = min(
                            MAX_MQTT_POLL_BACKOFF,
                            interval * (2 ** (failures - 1)),
                        )
                        self._poll_next[profile] = time.monotonic() + delay
                        LOGGER.debug(
                            "MQTT state poll failed for profile %s "
                            "(failure %s, retry in %.0fs): %s",
                            profile,
                            failures,
                            delay,
                            exc,
                        )
                        continue
                    self._poll_failures.pop(profile, None)
                    self._poll_next[profile] = time.monotonic() + interval
                    try:
                        self.publish_if_changed(state)
                    except Exception:
                        LOGGER.exception(
                            "MQTT publish failed for profile %s", profile
                        )
                if self._stop_event.wait(interval):
                    break
