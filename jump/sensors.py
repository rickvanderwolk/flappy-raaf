"""Invoer-backends: toetsenbord, piezo module op GPIO, of analoge piezo via MCP3008.

Alle backends leveren hetzelfde op: Samples in een thread-veilige buffer die je
met drain() ophaalt. De JumpDetector maakt daar sprongen van.

  continuous = True   er komt constant een meting binnen (adc)
  continuous = False  er komt alleen iets binnen als er iets gebeurt (gpio, toets)
"""

import sys
import threading
import time

from .detector import Sample


class Sensor:
    name = "sensor"
    continuous = False
    detail = ""

    def __init__(self):
        self._lock = threading.Lock()
        self._buffer = []
        self._running = False

    def start(self):
        self._running = True

    def stop(self):
        self._running = False

    def drain(self):
        with self._lock:
            samples, self._buffer = self._buffer, []
        return samples

    def handle_pygame_event(self, event):
        """Alleen de toetsenbord-backend doet hier iets mee."""
        return False

    def describe(self):
        return self.name if not self.detail else "%s (%s)" % (self.name, self.detail)

    # -- intern -----------------------------------------------------------

    def _push(self, value, t=None):
        sample = Sample(time.monotonic() if t is None else t, float(value))
        with self._lock:
            self._buffer.append(sample)
            if len(self._buffer) > 5000:
                del self._buffer[:-2000]


class KeyboardSensor(Sensor):
    """Spatiebalk als vervanger van de sensor.

    source="pygame"  het spel voert de events aan (handle_pygame_event)
    source="stdin"   losse thread leest rechtstreeks van de terminal (monitor.py)
    """

    name = "toetsenbord"
    continuous = False

    def __init__(self, key="space", source="pygame"):
        super().__init__()
        self.key = key
        self.source = source
        self.detail = "spatiebalk" if key == "space" else key
        self.last_key = None
        self._thread = None

    def start(self):
        super().start()
        if self.source == "stdin":
            self._thread = threading.Thread(target=self._read_stdin, daemon=True)
            self._thread.start()

    def handle_pygame_event(self, event):
        import pygame

        if event.type != pygame.KEYDOWN:
            return False
        wanted = pygame.key.key_code(self.key) if self.key != "space" else pygame.K_SPACE
        if event.key == wanted:
            self._push(1.0)
            return True
        return False

    def _read_stdin(self):
        try:
            import termios
            import tty
        except ImportError:  # pragma: no cover - alleen op exotische platforms
            return
        if not sys.stdin.isatty():
            return
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)
            while self._running:
                char = sys.stdin.read(1)
                if not char:
                    break
                self.last_key = char
                if char in ("q", "\x03"):
                    break
                self._push(1.0)
        except Exception:
            pass
        finally:
            try:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
            except Exception:
                pass


class GpioSensor(Sensor):
    """Piezo module met digitale uitgang (DO) op een GPIO pin.

    De gevoeligheid stel je in met het potmetertje op de module zelf; de Pi
    ziet alleen nog "tik ja/nee". Reageert op de flank, dus ook op hele korte
    pulsen.
    """

    name = "gpio"
    continuous = False

    def __init__(self, pin=17, pull="down", active_high=True, bounce_ms=3):
        super().__init__()
        self.pin = int(pin)
        self.pull = str(pull).lower()
        self.active_high = bool(active_high)
        self.bounce_ms = float(bounce_ms)
        self.device = None
        self.detail = "GPIO%d" % self.pin

    def start(self):
        from gpiozero import DigitalInputDevice

        bounce = (self.bounce_ms / 1000.0) if self.bounce_ms else None

        if self.pull == "up":
            device = DigitalInputDevice(self.pin, pull_up=True, bounce_time=bounce)
            on_active = not self.active_high  # met pull-up is LOW de actieve stand
        elif self.pull == "down":
            device = DigitalInputDevice(self.pin, pull_up=False, bounce_time=bounce)
            on_active = self.active_high
        else:
            device = DigitalInputDevice(self.pin, pull_up=None,
                                        active_state=bool(self.active_high),
                                        bounce_time=bounce)
            on_active = True

        if on_active:
            device.when_activated = self._on_edge
        else:
            device.when_deactivated = self._on_edge

        self.device = device
        super().start()

    def _on_edge(self):
        self._push(1.0)

    def read_raw(self):
        """Huidige pinstand, handig om de bedrading te controleren."""
        return None if self.device is None else int(self.device.value)

    def stop(self):
        super().stop()
        if self.device is not None:
            try:
                self.device.close()
            except Exception:
                pass
            self.device = None


class AdcSensor(Sensor):
    """Analoge piezo via een MCP3008 op SPI.

    Levert een continue stroom metingen (0.0 - 1.0), zodat je ook kunt zien
    hoe hard er gesprongen wordt.
    """

    name = "adc"
    continuous = True

    def __init__(self, spi_bus=0, spi_device=0, channel=0, sample_rate_hz=800):
        super().__init__()
        self.spi_bus = int(spi_bus)
        self.spi_device = int(spi_device)
        self.channel = int(channel)
        self.sample_rate_hz = max(50, int(sample_rate_hz))
        self.spi = None
        self._thread = None
        self.detail = "MCP3008 kanaal %d" % self.channel

    def start(self):
        import spidev

        self.spi = spidev.SpiDev()
        self.spi.open(self.spi_bus, self.spi_device)
        self.spi.max_speed_hz = 1350000
        super().start()
        self._thread = threading.Thread(target=self._sample_loop, daemon=True)
        self._thread.start()

    def _read_channel(self):
        response = self.spi.xfer2([1, (8 + self.channel) << 4, 0])
        raw = ((response[1] & 3) << 8) | response[2]
        return raw / 1023.0

    def _sample_loop(self):
        interval = 1.0 / self.sample_rate_hz
        next_at = time.monotonic()
        while self._running:
            try:
                value = self._read_channel()
            except Exception:
                break
            self._push(value)
            next_at += interval
            delay = next_at - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_at = time.monotonic()

    def stop(self):
        super().stop()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        if self.spi is not None:
            try:
                self.spi.close()
            except Exception:
                pass
            self.spi = None


def create_sensor(config, backend=None, keyboard_source="pygame"):
    """Maak de sensor die in de config staat.

    backend "auto" probeert gpio, dan adc, en valt terug op het toetsenbord.
    Geeft (sensor, meldingen) terug.
    """
    backend = (backend or config.get("input.backend", "keyboard")).lower()
    notes = []

    def build(kind):
        if kind == "gpio":
            return GpioSensor(
                pin=config.get("input.gpio.pin", 17),
                pull=config.get("input.gpio.pull", "down"),
                active_high=config.get("input.gpio.active_high", True),
                bounce_ms=config.get("input.gpio.bounce_ms", 3),
            )
        if kind == "adc":
            return AdcSensor(
                spi_bus=config.get("input.adc.spi_bus", 0),
                spi_device=config.get("input.adc.spi_device", 0),
                channel=config.get("input.adc.channel", 0),
                sample_rate_hz=config.get("input.adc.sample_rate_hz", 800),
            )
        return KeyboardSensor(key=config.get("input.keyboard.key", "space"),
                              source=keyboard_source)

    order = ["gpio", "adc", "keyboard"] if backend == "auto" else [backend]

    for kind in order:
        try:
            sensor = build(kind)
            sensor.start()
            return sensor, notes
        except Exception as error:  # hardware ontbreekt of library niet geinstalleerd
            notes.append("backend '%s' lukt niet: %s" % (kind, error))
            if backend != "auto":
                break

    if backend != "auto":
        notes.append("terugval op toetsenbord (spatiebalk)")
    sensor = KeyboardSensor(key=config.get("input.keyboard.key", "space"),
                            source=keyboard_source)
    sensor.start()
    return sensor, notes


def make_detector(config, sensor):
    from .detector import JumpDetector

    return JumpDetector(
        threshold=config.get("detection.threshold", 0.12),
        release=config.get("detection.release", 0.05),
        cooldown_ms=config.get("detection.cooldown_ms", 250),
        auto_baseline=config.get("detection.auto_baseline", True),
        baseline_alpha=config.get("detection.baseline_alpha", 0.002),
        strength_max=config.get("detection.strength_max", 0.5),
        peak_window_ms=config.get("detection.peak_window_ms", 25),
        impulse_mode=not sensor.continuous,
    )
