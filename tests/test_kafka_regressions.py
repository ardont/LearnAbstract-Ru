import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import services.ml_service.main as ml_main


def make_event():
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": "explanation.requested",
        "correlation_id": str(uuid.uuid4()),
        "payload": {
            "max_user_id": "12345",
            "topic": "Теорема Пифагора"
        }
    }


def make_kafka_mocks(event):
    consumer = MagicMock()
    consumer.start = AsyncMock()
    consumer.stop = AsyncMock()
    consumer.commit = AsyncMock()

    async def getone():
        ml_main.is_running = False
        return SimpleNamespace(value=event)

    consumer.getone = getone

    producer = MagicMock()
    producer.start = AsyncMock()
    producer.stop = AsyncMock()
    producer.send_and_wait = AsyncMock()
    return consumer, producer


async def run_failed_worker(event, dlq_result):
    consumer, producer = make_kafka_mocks(event)
    send_to_dlq = AsyncMock(return_value=dlq_result)
    ml_main.is_running = True

    try:
        with patch.object(ml_main, "AIOKafkaConsumer", return_value=consumer), \
                patch.object(ml_main, "AIOKafkaProducer", return_value=producer), \
                patch.object(
                    ml_main,
                    "generate_explanation",
                    new=AsyncMock(side_effect=RuntimeError("processing failed"))
                ), \
                patch.object(ml_main, "send_to_dlq", new=send_to_dlq):
            await ml_main.kafka_worker()
    finally:
        ml_main.is_running = True

    send_to_dlq.assert_awaited_once()
    assert send_to_dlq.await_args.args[0] == event
    assert str(send_to_dlq.await_args.args[1]) == "processing failed"
    return consumer


@pytest.mark.asyncio
async def test_worker_does_not_commit_when_dlq_write_fails():
    consumer = await run_failed_worker(make_event(), dlq_result=False)

    consumer.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_worker_commits_after_confirmed_dlq_write():
    consumer = await run_failed_worker(make_event(), dlq_result=True)

    consumer.commit.assert_awaited_once()
