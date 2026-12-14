"""Check GIF block boundaries independently of a decoder's end-of-frame signal."""


def gif_structure(raw, *, max_frames, max_pixels):
    if not raw.startswith((b"GIF87a", b"GIF89a")):
        raise ValueError("GIF_FORMAT_INVALID")
    pos = 6

    def take(count):
        nonlocal pos
        pos += count
        if pos > len(raw):
            raise ValueError("GIF_DECODE_FAILED")
        return raw[pos-count:pos]

    def word():
        return int.from_bytes(take(2), "little")

    def palette(flags):
        if flags & 0x80:
            take(3 * (2 << (flags & 7)))

    def subblocks(*, required=False):
        length = take(1)[0]
        if required and not length:
            raise ValueError("GIF_DECODE_FAILED")
        while length:
            take(length)
            length = take(1)[0]

    width, height = word(), word()
    if not width or not height or width * height > max_pixels:
        raise ValueError("GIF_DECODE_LIMIT")
    palette(take(3)[0])
    frames = 0
    pending_control = False
    while True:
        tag = take(1)[0]
        if tag == 0x3B:  # Trailer at a block boundary, never inside data.
            if pos != len(raw) or pending_control or not frames:
                raise ValueError("GIF_DECODE_FAILED")
            return (width, height), frames
        if tag == 0x21:
            label = take(1)[0]
            if label == 0xF9:  # Graphic control, followed by a rendering block.
                if pending_control or take(1)[0] != 4 or take(5)[-1] != 0:
                    raise ValueError("GIF_DECODE_FAILED")
                pending_control = True
            else:
                if label in (0x01, 0xFF):  # Plain text or application header.
                    length = 12 if label == 0x01 else 11
                    if take(1)[0] != length:
                        raise ValueError("GIF_DECODE_FAILED")
                    take(length)
                    if label == 0x01:
                        pending_control = False
                subblocks()
            continue
        if tag != 0x2C:
            raise ValueError("GIF_DECODE_FAILED")
        left, top, w, h = word(), word(), word(), word()
        frames += 1
        if not w or not h:
            raise ValueError("GIF_DECODE_FAILED")
        if (left + w > width or top + h > height or frames > max_frames
                or width * height * frames > max_pixels):
            raise ValueError("GIF_DECODE_LIMIT")
        palette(take(1)[0])
        if not 1 <= take(1)[0] <= 8:  # LZW minimum code size
            raise ValueError("GIF_DECODE_FAILED")
        subblocks(required=True)
        pending_control = False
