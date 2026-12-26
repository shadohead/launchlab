"""Splash screen requests over USB for the HIL rig (docs/FIRMWARE_SPLASH.md):
frame a `D` request as splash_image.h does, send it the way the website does,
and read the `B` line. firmware/tests/check_splash_pipeline.py checks the frames
against the firmware's own encoder."""
import base64
import struct
import time

from hil_device import DeviceError

WIDTH, HEIGHT, MAX_COLORS = 135, 240, 168
MAGIC = 0x01534C4C  # "LLS\1"
PUT, SELECT, CLEAR = 1, 2, 3
OFF, LAUNCHLAB, CUSTOM = 0, 1, 2


def fnv1a(data):
    h = 2166136261
    for b in data:
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return h


def picture(colors=MAX_COLORS, seed=0):
    """A picture's bytes: the palette (RGB565, low byte first), then a pixel a byte."""
    palette = b''.join(struct.pack('<H', (i * 40503 + seed * 7919) & 0xFFFF) for i in range(colors))
    return palette + bytes((x * 7 + y * 13 + seed) % colors for y in range(HEIGHT) for x in range(WIDTH))


def pixels(image):
    """What `!panel` must read while `image` is up: RGB565, high byte first."""
    colors = len(image) - WIDTH * HEIGHT
    return b''.join(image[2 * i + 1:2 * i + 2] + image[2 * i:2 * i + 1] for i in image[colors:])


def frame(op, mode, image=b''):
    colors = (len(image) - WIDTH * HEIGHT) // 2 if image else 0
    body = struct.pack('<IBBHI', MAGIC, op, mode, colors, len(image)) + image
    return body + struct.pack('<I', fnv1a(body))


def request(dev, data, timeout=15):
    """Sends one framed `D` request; returns the SPLASH_OK / SPLASH_ERROR line."""
    time.sleep(0.05)  # a guarded command starts after input quiet
    start = dev.mark()
    dev.write('D\n')
    if not dev.wait('SPLASH_READY', 5, since=start):
        raise DeviceError('no SPLASH_READY')
    text = base64.b64encode(data).decode()
    for i in range(0, len(text), 96):
        mark = dev.mark()
        dev.write(text[i:i + 96] + '\n')
        reply = dev.wait(lambda l: l.text.startswith(('SPLASH_CHUNK', 'SPLASH_ERROR')), 5, since=mark)
        if reply is None:
            raise DeviceError('no SPLASH_CHUNK')
        if reply.text.startswith('SPLASH_ERROR'):
            return reply
    mark = dev.mark()
    dev.write('.\n')
    reply = dev.wait(lambda l: l.text.startswith(('SPLASH_OK', 'SPLASH_ERROR')), timeout, since=mark)
    if reply is None:
        raise DeviceError('no SPLASH_OK/SPLASH_ERROR')
    return reply


def put(dev, image, timeout=15):
    return request(dev, frame(PUT, CUSTOM, image), timeout)


def select(dev, mode):
    return request(dev, frame(SELECT, mode))


def clear(dev):
    return request(dev, frame(CLEAR, OFF))


def state(dev):
    """The `B` line's fields."""
    time.sleep(0.05)
    start = dev.mark()
    dev.write('B\n')
    line = dev.wait('SPLASH_LIST', 5, since=start)
    if line is None:
        raise DeviceError('no SPLASH_LIST')
    return line.f
