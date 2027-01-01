from __future__ import annotations

import contextlib
import io
import threading
import time
import types
import unittest

try:
    import paho.mqtt.client  # noqa: F401

    HAVE_PAHO = True
except ImportError:
    HAVE_PAHO = False

from c1pro_bridge import mqtt_bridge


class FakeInfo:
    def wait_for_publish(self, timeout=None) -> None:
        return None


class FakeClient:
    def __init__(self) -> None:
        self.published: list[tuple[str, object, int, bool]] = []
        self.subscribed: list[tuple[str, int]] = []

    def publish(self, topic, payload=None, qos=0, retain=False):
        self.published.append((topic, payload, qos, retain))
        return FakeInfo()

    def subscribe(self, topic, qos=0):
        self.subscribed.append((topic, qos))
        return (0, 1)

    def disconnect(self):
        return None

    def loop_stop(self):
        return None


class FakeState:
    def __init__(self, profile: str = "home") -> None:
        self.profile = profile
        self.sn = "SN1234"
        self.model = "C1Pro-BLE-V3"
        self.device_name = "NAS plug"
        self.pending = False
        self.value = 1
        self.requests: list[int] = []
        self.polls = 0
        self.fail = False

    def current_state(self):
        return self.value, {"cached": True, "pending": self.pending, "age_ms": 0, "source": "cloud"}

    def request_state(self, value: int):
        self.requests.append(value)
        self.value = value
        self.pending = True
        return value, {"cached": True, "pending": True, "age_ms": 0, "source": "optimistic"}

    def poll_status(self, force: bool = False):
        self.polls += 1
        if self.fail:
            raise RuntimeError("cloud offline")
        return self.value, {"cached": not force, "pending": False, "age_ms": 0, "source": "cloud"}


class FakePool:
    def __init__(self, state: FakeState) -> None:
        self.state = state

    def all_states(self):
        return [self.state]

    def get(self, profile):
        if profile != self.state.profile:
            raise KeyError(profile)
        return self.state


@unittest.skipUnless(HAVE_PAHO, "paho-mqtt is not installed")
class MqttBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.state = FakeState()
        self.pool = FakePool(self.state)
        self.config = mqtt_bridge.MqttConfig(
            host="127.0.0.1",
            port=1883,
            topic_prefix="c1pro-test",
            discovery_prefix="homeassistant",
            discovery=True,
            bridge_version="1.0.2",
        )
        self.bridge = mqtt_bridge.MqttBridge(self.pool, self.config)
        self.client = FakeClient()
        self.bridge.client = self.client

    def test_discovery_payload_and_topics(self) -> None:
        payload = self.bridge._discovery_payload(self.state)
        self.assertEqual(payload["name"], "NAS plug")
        self.assertEqual(payload["device_class"], "outlet")
        self.assertTrue(payload["state_topic"].endswith("/state"))
        self.assertTrue(payload["command_topic"].endswith("/set"))
        self.assertEqual(
            payload["availability_topic"], "c1pro-test/availability"
        )
        self.assertEqual(payload["device"]["model"], "C1Pro-BLE-V3")
        self.assertIn("c1pro_bridge_", payload["unique_id"])
        node_id = self.bridge._node_id(self.state)
        self.assertEqual(
            payload["unique_id"], f"c1pro_bridge_{node_id}"
        )

    def test_publish_dedupes_and_force(self) -> None:
        self.bridge.publish_if_changed(self.state)
        self.assertTrue(self.client.subscribed)
        discovery = [p for p in self.client.published if p[0].endswith("/config")]
        self.assertEqual(len(discovery), 1)
        states = [p for p in self.client.published if p[0].endswith("/state")]
        self.assertEqual(states, [(states[0][0], "ON", 1, True)])
        self.client.published.clear()
        self.bridge.publish_if_changed(self.state)
        self.assertEqual(self.client.published, [])
        self.state.value = 0
        self.bridge.publish_if_changed(self.state)
        self.assertEqual(self.client.published[-1][1], "OFF")
        self.client.published.clear()
        self.bridge.publish_if_changed(self.state, force=True)
        self.assertEqual(self.client.published[-1][1], "OFF")

    def test_command_message_updates_state(self) -> None:
        self.bridge._ensure_discovered(self.state)
        topic = self.bridge._topics(self.state)[2]
        message = types.SimpleNamespace(topic=topic, payload=b"OFF", retain=False)
        self.bridge._on_message(None, None, message)
        self.assertEqual(self.state.requests, [0])
        self.assertEqual(self.state.value, 0)
        self.assertTrue(self.state.pending)
        retained = types.SimpleNamespace(topic=topic, payload=b"ON", retain=True)
        self.bridge._on_message(None, None, retained)
        self.assertEqual(self.state.requests, [0])

    def test_command_does_not_publish_optimistic_state(self) -> None:
        self.bridge._ensure_discovered(self.state)
        self.client.published.clear()
        topic = self.bridge._topics(self.state)[2]
        message = types.SimpleNamespace(topic=topic, payload=b"OFF", retain=False)
        self.bridge._on_message(None, None, message)
        state_topics = [p for p in self.client.published if p[0].endswith("/state")]
        self.assertEqual(state_topics, [])
        self.state.pending = False
        self.bridge.publish_if_changed(self.state)
        state_topics = [p for p in self.client.published if p[0].endswith("/state")]
        self.assertEqual(state_topics[-1][1], "OFF")

    def test_on_connect_publishes_online_and_state(self) -> None:
        reason = types.SimpleNamespace(is_failure=False)
        with contextlib.redirect_stdout(io.StringIO()):
            self.bridge._on_connect(None, None, None, reason, None)
        topics = [p[0] for p in self.client.published]
        self.assertIn("c1pro-test/availability", topics)
        self.assertTrue(any(t.endswith("/config") for t in topics))
        self.assertTrue(any(t.endswith("/state") for t in topics))
        self.assertTrue(self.client.subscribed)

    def test_poll_loop_polls_authenticated_state(self) -> None:
        config = mqtt_bridge.MqttConfig(
            host="127.0.0.1",
            port=1883,
            topic_prefix="c1pro-test",
            discovery_prefix="homeassistant",
            discovery=True,
            poll_interval=0.01,
            bridge_version="1.0.2",
        )
        bridge = mqtt_bridge.MqttBridge(self.pool, config)
        bridge.client = self.client
        thread = threading.Thread(target=bridge._poll_loop, daemon=True)
        thread.start()
        deadline = time.time() + 2
        while time.time() < deadline and self.state.polls < 1:
            time.sleep(0.01)
        bridge._stop_event.set()
        thread.join(timeout=2)
        self.assertGreaterEqual(self.state.polls, 1)
        self.assertTrue(self.client.published)
        self.assertEqual(bridge.poll_interval, mqtt_bridge.MIN_MQTT_POLL_INTERVAL)

    def test_poll_loop_backs_off_after_failure(self) -> None:
        self.state.fail = True
        config = mqtt_bridge.MqttConfig(
            host="127.0.0.1",
            port=1883,
            topic_prefix="c1pro-test",
            discovery_prefix="homeassistant",
            discovery=True,
            poll_interval=0.01,
            bridge_version="1.0.2",
        )
        bridge = mqtt_bridge.MqttBridge(self.pool, config)
        bridge.client = self.client
        thread = threading.Thread(target=bridge._poll_loop, daemon=True)
        thread.start()
        deadline = time.time() + 2
        while time.time() < deadline and self.state.polls < 1:
            time.sleep(0.01)
        bridge._stop_event.set()
        thread.join(timeout=2)
        self.assertEqual(bridge._poll_failures.get("home"), 1)
        self.assertGreater(bridge._poll_next.get("home", 0), time.monotonic())

    def test_poll_loop_skips_pending_state(self) -> None:
        self.state.pending = True
        config = mqtt_bridge.MqttConfig(
            host="127.0.0.1",
            port=1883,
            topic_prefix="c1pro-test",
            discovery_prefix="homeassistant",
            discovery=True,
            poll_interval=0.01,
            bridge_version="1.0.2",
        )
        bridge = mqtt_bridge.MqttBridge(self.pool, config)
        bridge.client = self.client
        thread = threading.Thread(target=bridge._poll_loop, daemon=True)
        thread.start()
        time.sleep(0.05)
        bridge._stop_event.set()
        thread.join(timeout=2)
        self.assertEqual(self.state.polls, 0)


if __name__ == "__main__":
    unittest.main()
