import asyncio
import runpy

wait = runpy.run_path("0x01-python_async_function/0-basic_async_syntax.py")[
    "wait_random"
]


async def main():
    ticks = []
    asyncio.get_running_loop().call_soon(ticks.append, True)
    result = await wait(0)
    assert result == 0
    assert ticks, "Delay blocked the event loop"


asyncio.run(main())
