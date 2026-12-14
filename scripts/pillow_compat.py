"""Read pixels in scanline order across supported Pillow releases."""


def image_pixels(image):
    reader = getattr(image, "get_flattened_data", None)
    return reader() if reader is not None else image.getdata()
