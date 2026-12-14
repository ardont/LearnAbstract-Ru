import os
import sys
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.ml_service.dlq import send_to_dlq


@pytest.mark.asyncio
async def test_dlq_payload_formatting():
    orig_event = {
        "event_id": str(uuid.uuid4()),
        "event_type": "explanation.requested",
        "correlation_id": str(uuid.uuid4()),
        "payload": {
            "max_user_id": "test_user_dlq",
            "topic": "Сложная тема"
        }
    }
    producer = MagicMock()
    producer.send_and_wait = AsyncMock()

    with patch(
        "services.ml_service.dlq.get_dlq_producer",
        new=AsyncMock(return_value=producer)
    ):
        result = await send_to_dlq(
            orig_event,
            ValueError("Симуляция фатального сбоя ML модели"),
            service_name="ml_service_test"
        )

    assert result is True
    producer.send_and_wait.assert_awaited_once()
    topic, envelope = producer.send_and_wait.await_args.args
    assert topic == "education.events.dlq"
    assert envelope["event_type"] == "education.events.dlq"
    assert envelope["correlation_id"] == orig_event["correlation_id"]
    assert envelope["causation_id"] == orig_event["event_id"]
    assert envelope["producer"] == "ml_service_test"
    assert envelope["payload"]["original_event"] == orig_event
    assert envelope["payload"]["error"] == "Симуляция фатального сбоя ML модели"


@pytest.mark.asyncio
async def test_send_to_dlq_returns_false_on_producer_failure():
    producer = MagicMock()
    producer.send_and_wait = AsyncMock(side_effect=RuntimeError("Kafka unavailable"))

    with patch(
        "services.ml_service.dlq.get_dlq_producer",
        new=AsyncMock(return_value=producer)
    ):
        result = await send_to_dlq(
            {"event_id": str(uuid.uuid4()), "event_type": "explanation.requested"},
            ValueError("processing failed")
        )

    assert result is False
    producer.send_and_wait.assert_awaited_once()
