import asyncio

import pytest

import ota_update


class FakeDoneClient:
    def __init__(self, write):
        self._write = write
        self.calls = []

    async def write_gatt_char(self, uuid, data, response=True):
        self.calls.append((uuid, bytes(data), response))
        await self._write()


def test_done_ack_wins_while_response_write_is_pending():
    async def scenario():
        loop = asyncio.get_running_loop()
        loop_errors = []
        loop.set_exception_handler(lambda _loop, context: loop_errors.append(context))
        write_gate = loop.create_future()

        async def write():
            await write_gate

        client = FakeDoneClient(write)
        queue = asyncio.Queue()
        request = asyncio.create_task(ota_update._send_done_and_wait(client, queue))
        await asyncio.sleep(0)

        await queue.put("ack2")
        assert await request == "ack2"
        assert client.calls == [
            (
                ota_update.OTA_CONTROL_UUID,
                bytes(ota_update.SVR_CHR_OTA_CONTROL_DONE),
                True,
            )
        ]

        # Reboot commonly fails the response-backed write after DONE_ACK.
        # Its late exception must be consumed rather than reported unhandled.
        write_gate.set_exception(RuntimeError("device rebooted"))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert loop_errors == []

    asyncio.run(scenario())


def test_done_write_failure_before_ack_propagates():
    async def scenario():
        async def write():
            raise RuntimeError("write rejected")

        with pytest.raises(RuntimeError, match="write rejected"):
            await ota_update._send_done_and_wait(FakeDoneClient(write), asyncio.Queue())

    asyncio.run(scenario())


def test_completed_done_write_still_waits_for_ack():
    async def scenario():
        async def write():
            pass

        queue = asyncio.Queue()
        request = asyncio.create_task(
            ota_update._send_done_and_wait(FakeDoneClient(write), queue)
        )
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert not request.done()

        await queue.put("nak2")
        assert await request == "nak2"

    asyncio.run(scenario())
