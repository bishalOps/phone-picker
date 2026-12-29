"""The check that tells a tap that did nothing from one that only ticked something."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ios"))
from sim import pixels, same_picture  # noqa: E402


def bitmap(dots: dict, width: int = 30, height: int = 100, up: bool = True) -> bytes:
    rows = []
    for y in range(height):
        row = b"".join(bytes([dots.get((x, y), 0)] * 3) for x in range(width))
        rows.append(row + b"\0" * (-len(row) % 4))
    if up:
        rows.reverse()
    head = bytearray(54)
    head[10:14] = (54).to_bytes(4, "little")
    head[18:22] = width.to_bytes(4, "little")
    head[22:26] = (height if up else -height).to_bytes(4, "little", signed=True)
    head[28:30] = (24).to_bytes(2, "little")
    return bytes(head) + b"".join(rows)


def test_a_tick_is_a_change_and_the_clock_is_not():
    empty = pixels(bitmap({}))
    tick = pixels(bitmap({(x, y): 200 for x in range(5, 12) for y in range(50, 57)}))
    clock = pixels(bitmap({(x, y): 200 for x in range(20) for y in range(6)}))
    assert not same_picture(empty, tick)
    assert same_picture(empty, clock)


def test_both_ways_of_storing_rows_read_the_same():
    dots = {(3, 40): 255, (9, 90): 80}
    assert pixels(bitmap(dots)) == pixels(bitmap(dots, up=False))


def test_no_picture_counts_as_changed():
    assert not same_picture(b"", b"")
