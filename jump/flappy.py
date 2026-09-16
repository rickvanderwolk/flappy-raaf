"""Het spel: een Flappy Bird variant waarbij een sprong op de trampoline
gelijk staat aan een vleugelslag.

Alles wordt getekend met vormen, er zijn geen plaatjes of fonts nodig.
De tekencode werkt op een vaste 1280x720 "logische" resolutie; pygame schaalt
dat zelf naar het scherm (SCALED), dus het vult elk beeldscherm netjes.
"""

import json
import math
import os
import random
import sys
import time

import pygame

from .layout import BIRD_R, BIRD_X, GROUND_H, HEIGHT, PIPE_W, WIDTH
from .tempo import neutral_cycle, player_cycle, settings_for_player
from .sound import Sounds
from .theme import get_theme

WHITE = (255, 255, 255)

HIGHSCORE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "highscore.json")


def load_highscore():
    try:
        with open(HIGHSCORE_FILE, "r", encoding="utf-8") as handle:
            return int(json.load(handle).get("best", 0))
    except Exception:
        return 0


def save_highscore(best):
    try:
        with open(HIGHSCORE_FILE, "w", encoding="utf-8") as handle:
            json.dump({"best": int(best)}, handle)
    except Exception:
        pass




class Pipe:
    def __init__(self, x, gap_y, gap):
        self.x = float(x)
        self.gap_y = float(gap_y)
        self.gap = float(gap)
        self.scored = False

    @property
    def top_rect(self):
        return pygame.Rect(int(self.x), 0, PIPE_W, int(self.gap_y - self.gap / 2))

    @property
    def bottom_rect(self):
        top = int(self.gap_y + self.gap / 2)
        return pygame.Rect(int(self.x), top, PIPE_W, HEIGHT - GROUND_H - top)



class FlappyGame:
    def __init__(self, config, sensor, detector):
        self.config = config
        self.sensor = sensor
        self.detector = detector

        self.gravity = float(config.get("game.gravity", 1000))
        self.flap_speed = float(config.get("game.flap_speed", 550))
        self.use_strength = bool(config.get("game.use_strength", False)) and sensor.continuous
        self.flap_min = float(config.get("game.flap_speed_min", 420))
        self.flap_max = float(config.get("game.flap_speed_max", 650))
        self.max_fall = float(config.get("game.max_fall_speed", 750))
        self.base_speed = float(config.get("game.pipe_speed", 160))
        self.base_gap = float(config.get("game.pipe_gap", 260))
        self.spacing = float(config.get("game.pipe_spacing", 460))
        self.max_gap_step = float(config.get("game.max_gap_step", 130))
        self.speed_per_point = float(config.get("game.speed_per_point", 2.0))
        self.max_speed = float(config.get("game.max_pipe_speed", 280))
        self.gap_shrink = float(config.get("game.gap_shrink_per_point", 1.5))
        self.min_gap = float(config.get("game.min_pipe_gap", 190))
        self.gap_notice = ""
        self.restart_delay = float(config.get("game.restart_delay_ms", 1000)) / 1000.0
        self.min_playroom = float(config.get("game.min_playroom", 90))
        self.allow_keyboard = bool(config.get("controls.keyboard_always_works", True))

        # Zelf inregelen op de speler. Het neutrale ritme (waarbij je precies
        # op hoogte blijft) ligt vast in gravity en flap_speed, maar het ritme
        # van een speler niet: een kind bouncet rond 0.5s, een volwassene rond
        # 0.6-0.7s, wie dieper in het doek zakt rond 1.0s. Op een vaste
        # afstelling heeft de helft van je publiek dus geen enkele controle.
        # Daarom meten we bij elke beurt de eerste sprongen en stellen we het
        # spel daarop af - en daarna niet meer, zodat het tijdens het spelen
        # niet onder je vandaan beweegt.
        self.auto_tempo = (bool(config.get("game.auto_tempo", True))
                           and sensor.name != "toetsenbord")
        self.arc_height = float(config.get("game.arc_height", 97.0))
        self.tempo_bias = float(config.get("game.tempo_bias", 1.15))
        self.cooldown_ratio = float(config.get("detection.cooldown_ratio", 0.65))

        # Je boogje zit *in* het gat: je gaat er per sprong arc_height doorheen
        # en de vogel is zelf ook 2*BIRD_R hoog. Wat overblijft is de ruimte
        # waarin je ernaast mag zitten, en alleen dat getal bepaalt of een gat
        # te halen is. Vergeet je dat, dan wordt het spel stiekem onspeelbaar
        # zodra arc_height omhoog gaat of de score het gat laat krimpen: bij een
        # gat van 200 en een boog van 140 blijft er 12 px over.
        krap = self.arc_height + 2 * BIRD_R + self.min_playroom
        if self.min_gap < krap or self.base_gap < krap + 60:
            self.gap_notice = ("gaten opgerekt naar %d/%d: bij een boog van %d px "
                               "bleef er te weinig ruimte over"
                               % (max(self.base_gap, krap + 60), max(self.min_gap, krap),
                                  self.arc_height))
        self.min_gap = max(self.min_gap, krap)
        self.base_gap = max(self.base_gap, krap + 60)
        self.warmup_jumps = max(3, int(config.get("game.warmup_jumps", 6)))
        self.warmup_timeout = float(config.get("game.warmup_timeout_ms", 20000)) / 1000.0
        # De waarden uit config.json: hiermee wordt gemeten, en hierop valt hij
        # terug als het meten niets bruikbaars oplevert.
        self._config_tempo = {
            "gravity": self.gravity,
            "flap_speed": self.flap_speed,
            "max_fall": self.max_fall,
            "flap_min": self.flap_min,
            "flap_max": self.flap_max,
        }
        self.measured_cycle = None
        self._warmup_times = []
        self._warmup_started = 0.0

        self.theme = get_theme(config.get("display.theme", "ravenstein"))
        self.show_debug = bool(config.get("display.show_debug", False))
        self.fps = int(config.get("display.fps", 60))
        self.fullscreen = bool(config.get("display.fullscreen", True))

        self.screen = None
        self.clock = None
        self.running = True
        self.state = "menu"
        self.score = 0
        self.best = load_highscore()
        self.toast = ""
        self.toast_until = 0.0
        self.flash = 0.0
        self.scroll = 0.0
        self.dead_at = 0.0

        self.bird_y = HEIGHT / 2
        self.bird_vy = 0.0
        self.last_flap_t = -99.0
        self.pipes = []

    # -- opstarten ---------------------------------------------------------

    def setup_display(self):
        if sys.platform == "darwin":
            # Zonder dit verhuist macOS een fullscreen venster naar een eigen
            # Space. Je terminal blijft dan gewoon in beeld en het lijkt alsof
            # er niets gebeurt, terwijl het spel op een ander bureaublad draait.
            os.environ.setdefault("SDL_VIDEO_MAC_FULLSCREEN_SPACES", "0")
        pygame.init()
        pygame.display.set_caption("Flappy Raaf")
        flags = pygame.SCALED
        if self.fullscreen:
            flags |= pygame.FULLSCREEN
        self.screen = self._open_window(flags)
        if self.config.get("display.hide_mouse", True):
            pygame.mouse.set_visible(False)
        self.clock = pygame.time.Clock()
        self.background = self.theme.make_background()
        self.bird_frames = [f.convert_alpha() for f in self.theme.make_bird_frames()]
        self._rotated = {}          # gedraaide vogels onthouden per hoek
        self.font_huge = pygame.font.Font(None, 120)
        self.font_big = pygame.font.Font(None, 64)
        self.font = pygame.font.Font(None, 36)
        self.font_small = pygame.font.Font(None, 26)
        self.sounds = Sounds(self.config.get("sound.enabled", True),
                             self.config.get("sound.style", "trampoline"))

    def _open_window(self, flags):
        """Open het venster, met steeds simpelere pogingen als het niet lukt."""
        attempts = (
            lambda: pygame.display.set_mode((WIDTH, HEIGHT), flags, vsync=1),
            lambda: pygame.display.set_mode((WIDTH, HEIGHT), flags),
            lambda: pygame.display.set_mode((WIDTH, HEIGHT)),
        )

        def try_all():
            problem = None
            for attempt in attempts:
                try:
                    return attempt(), None
                except pygame.error as error:
                    problem = error
            return None, problem

        screen, problem = try_all()
        if screen is not None:
            return screen

        # Een van buitenaf opgelegde SDL_VIDEODRIVER die hier niet bestaat
        # (bijvoorbeeld kmsdrm op een Mac) blokkeert alles. Weggooien en de
        # standaard van SDL laten kiezen.
        driver = os.environ.pop("SDL_VIDEODRIVER", None)
        if driver:
            print("  ! SDL_VIDEODRIVER=%s werkt hier niet (%s), val terug op de standaard"
                  % (driver, problem))
            pygame.display.quit()
            pygame.display.init()
            screen, problem = try_all()
            if screen is not None:
                return screen
        raise problem

    # -- spelverloop -------------------------------------------------------

    def reset(self):
        self.score = 0
        self.bird_y = HEIGHT / 2
        self.bird_vy = 0.0
        self.pipes = [Pipe(WIDTH + 200, self.random_gap_y(self.base_gap, HEIGHT / 2), self.base_gap)]
        self.state = "playing"

    def begin_run(self):
        """Start een beurt: eerst even meten, of meteen spelen."""
        if not self.auto_tempo:
            self.reset()
            return
        self.score = 0
        self.bird_y = HEIGHT / 2
        self.bird_vy = 0.0
        self.pipes = []
        self._warmup_times = []
        self._warmup_started = time.monotonic()
        # Altijd vanaf dezelfde basis meten, anders meet speler 2 op de
        # afstelling van speler 1 en loopt het scheef.
        self._apply_tempo(self._config_tempo)
        self.state = "warmup"

    def _apply_tempo(self, values):
        self.gravity = float(values["gravity"])
        self.flap_speed = float(values["flap_speed"])
        self.max_fall = float(values["max_fall"])
        self.flap_min = float(values["flap_min"])
        self.flap_max = float(values["flap_max"])

    def finish_warmup(self):
        cycle = player_cycle(b - a for a, b in
                             zip(self._warmup_times, self._warmup_times[1:]))
        if cycle:
            found = settings_for_player(cycle, self.arc_height, self.tempo_bias)
            self._apply_tempo({
                "gravity": found["game.gravity"],
                "flap_speed": found["game.flap_speed"],
                "max_fall": found["game.max_fall_speed"],
                "flap_min": found["game.flap_speed_min"],
                "flap_max": found["game.flap_speed_max"],
            })
            self.measured_cycle = cycle
            # De cooldown moet meeschalen met de speler. Vast op 400 ms gooit
            # hij bij een snelle bouncer echte sprongen weg, en laat hij bij een
            # trage het natrillen er juist doorheen. Uitgedrukt in het ritme
            # klopt hij voor iedereen: natrillen zit rond 0.57 keer het ritme,
            # echte sprongen op 0.96 keer.
            if self.cooldown_ratio > 0:
                self.detector.cooldown = cycle * self.cooldown_ratio
            self.set_toast("jouw ritme: %.2fs per sprong" % cycle, 2.5)
        else:
            # Niets bruikbaars gemeten (te weinig of te grillig): dan maar op
            # de afstelling uit config.json spelen.
            self.measured_cycle = None
        self.reset()

    @property
    def neutral_cycle(self):
        """Het sprongritme waarbij de vogel precies op hoogte blijft."""
        return neutral_cycle(self.gravity, self.flap_speed, self.max_fall)

    def random_gap_y(self, gap, previous=None):
        """Kies de hoogte van het volgende gat.

        Op een trampoline kun je maar ongeveer een keer per seconde
        "klapperen", dus je hoogte verandert langzaam. Daarom mag het gat
        maar een beperkt stuk verspringen ten opzichte van de vorige pijp,
        anders is het spel simpelweg niet te halen.
        """
        margin = 90
        low = margin + gap / 2
        high = max(low + 1, HEIGHT - GROUND_H - margin - gap / 2)
        if previous is not None and self.max_gap_step > 0:
            low = max(low, previous - self.max_gap_step)
            high = min(high, previous + self.max_gap_step)
            if high <= low:
                high = low + 1
        return random.uniform(low, high)

    @property
    def speed(self):
        return min(self.max_speed, self.base_speed + self.speed_per_point * self.score)

    @property
    def gap(self):
        return max(self.min_gap, self.base_gap - self.gap_shrink * self.score)

    def flap(self, strength=1.0):
        if self.use_strength:
            speed = self.flap_min + (self.flap_max - self.flap_min) * max(0.0, min(1.0, strength))
        else:
            speed = self.flap_speed
        self.bird_vy = -speed
        self.last_flap_t = time.monotonic()
        self.sounds.play("flap")

    def on_jump(self, strength=1.0):
        now = time.monotonic()
        if self.state == "dead" and (now - self.dead_at) < self.restart_delay:
            return

        if self.state in ("menu", "dead"):
            self.begin_run()

        if self.state == "warmup":
            self._warmup_times.append(now)
        self.flap(strength)

    def die(self):
        if self.state != "playing":
            return
        self.state = "dead"
        self.dead_at = time.monotonic()
        self.flash = 1.0
        self.sounds.play("crash")
        if self.score > self.best:
            self.best = self.score
            save_highscore(self.best)

    # -- hoofdlus ----------------------------------------------------------

    # De natuurkunde loopt in vaste stapjes, los van de framerate. Anders
    # speelt het spel op 30 fps meetbaar anders dan op 60: bij een grotere
    # stap zakt het vogeltje per seconde verder weg, en verschuift dus het
    # ritme waarmee je op hoogte blijft.
    PHYSICS_DT = 1.0 / 120.0

    def run(self):
        if self.gap_notice:
            print("  ! %s" % self.gap_notice)
        self.setup_display()
        opgespaard = 0.0
        try:
            while self.running:
                dt = self.clock.tick(self.fps) / 1000.0
                dt = min(dt, 0.25)   # na een hapering niet eindeloos inhalen
                self.handle_events()
                self.handle_sensor(dt)

                opgespaard += dt
                while opgespaard >= self.PHYSICS_DT:
                    self.update(self.PHYSICS_DT)
                    opgespaard -= self.PHYSICS_DT

                self.draw()
                pygame.display.flip()
        finally:
            pygame.quit()

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                continue

            if self.sensor.handle_pygame_event(event):
                continue

            if event.type != pygame.KEYDOWN:
                continue

            if event.key in (pygame.K_ESCAPE, pygame.K_q):
                self.running = False
            elif event.key == pygame.K_SPACE and self.allow_keyboard:
                self.on_jump(1.0)
            elif event.key == pygame.K_d:
                self.show_debug = not self.show_debug
            elif event.key == pygame.K_f:
                pygame.display.toggle_fullscreen()
            elif event.key in (pygame.K_UP, pygame.K_DOWN):
                step = 0.005 if event.key == pygame.K_UP else -0.005
                self.detector.set_threshold(self.detector.threshold + step)
                self.show_debug = True
            elif event.key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
                step = 0.05 if event.key == pygame.K_PAGEUP else -0.05
                self.detector.set_threshold(self.detector.threshold + step)
                self.show_debug = True
            elif event.key == pygame.K_s:
                self.config.set("detection.threshold", round(self.detector.threshold, 4))
                self.config.set("detection.release", round(self.detector.release, 4))
                path = self.config.save()
                self.set_toast("drempel opgeslagen in %s" % os.path.basename(path))

    def handle_sensor(self, dt):
        for hit in self.detector.feed(self.sensor.drain()):
            self.on_jump(hit.strength)
        self.detector.decay_peak(dt)

    def set_toast(self, text, seconds=2.0):
        self.toast = text
        self.toast_until = time.monotonic() + seconds

    def update(self, dt):
        self.scroll += self.speed * dt
        self.flash = max(0.0, self.flash - dt * 2.5)

        if self.state == "menu":
            # onder het menupaneel, zodat het vogeltje er niet achter verdwijnt
            self.bird_y = 566 + 14 * math.sin(time.monotonic() * 3.0)
            return

        self.bird_vy = min(self.max_fall, self.bird_vy + self.gravity * dt)
        self.bird_y += self.bird_vy * dt

        if self.state == "warmup":
            # Tijdens het meten geen pijpen en niet doodgaan: je bent nog aan
            # het inkomen, en wie hier al afgaat leert nooit zijn eigen ritme.
            top = float(BIRD_R)
            floor = HEIGHT - GROUND_H - BIRD_R
            if self.bird_y < top:
                self.bird_y, self.bird_vy = top, 0.0
            elif self.bird_y > floor:
                self.bird_y, self.bird_vy = floor, 0.0
            if (len(self._warmup_times) >= self.warmup_jumps
                    or time.monotonic() - self._warmup_started >= self.warmup_timeout):
                self.finish_warmup()
            return

        if self.state == "dead":
            floor = HEIGHT - GROUND_H - BIRD_R
            if self.bird_y > floor:
                self.bird_y = floor
                self.bird_vy = 0.0
            return

        for pipe in self.pipes:
            pipe.x -= self.speed * dt

        self.pipes = [p for p in self.pipes if p.x + PIPE_W > -20]
        if not self.pipes or (WIDTH - self.pipes[-1].x) >= self.spacing:
            previous = self.pipes[-1].gap_y if self.pipes else HEIGHT / 2
            self.pipes.append(Pipe(WIDTH + 40, self.random_gap_y(self.gap, previous), self.gap))

        for pipe in self.pipes:
            if not pipe.scored and pipe.x + PIPE_W < BIRD_X - BIRD_R:
                pipe.scored = True
                self.score += 1
                self.sounds.play("score")

        if self.bird_y - BIRD_R < 0:
            self.bird_y = BIRD_R
            self.bird_vy = 0.0
        if self.bird_y + BIRD_R >= HEIGHT - GROUND_H:
            self.bird_y = HEIGHT - GROUND_H - BIRD_R
            self.die()
            return

        bird_rect = pygame.Rect(0, 0, BIRD_R * 2 - 8, BIRD_R * 2 - 8)
        bird_rect.center = (BIRD_X, int(self.bird_y))
        for pipe in self.pipes:
            if bird_rect.colliderect(pipe.top_rect) or bird_rect.colliderect(pipe.bottom_rect):
                self.die()
                return

    # -- tekenen -----------------------------------------------------------

    def draw(self):
        screen = self.screen
        screen.blit(self.background, (0, 0))
        self.theme.draw_far(screen, self.scroll)

        for pipe in self.pipes:
            self.theme.draw_obstacle(screen, pipe)

        self.theme.draw_ground(screen, self.scroll)
        self.draw_bird(screen)

        if self.state == "playing":
            self.draw_score(screen)
        elif self.state == "menu":
            self.draw_menu(screen)
        elif self.state == "warmup":
            self.draw_warmup(screen)
        else:
            self.draw_gameover(screen)

        if self.flash > 0:
            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((255, 255, 255, int(180 * self.flash)))
            screen.blit(overlay, (0, 0))

        if self.show_debug:
            self.draw_debug(screen)

        if self.toast and time.monotonic() < self.toast_until:
            label = self.font.render(self.toast, True, WHITE)
            box = label.get_rect(midtop=(WIDTH // 2, 24))
            pygame.draw.rect(screen, self.theme.ink, box.inflate(28, 16), border_radius=8)
            screen.blit(label, box)

    def draw_bird(self, screen):
        angle = max(-70.0, min(25.0, -self.bird_vy * 0.05))
        if self.state == "menu":
            angle = 0.0
        # net na een sprong de slag omlaag, dan omhoog, daarna zweven
        since = time.monotonic() - self.last_flap_t
        frame = 1 if since < 0.10 else 2 if since < 0.24 else 0
        # de hoek afronden op 5 graden, dan hoeft hij maar een keer per stand
        # gedraaid te worden in plaats van elk frame opnieuw
        key = (frame, int(round(angle / 5.0)))
        rotated = self._rotated.get(key)
        if rotated is None:
            rotated = pygame.transform.rotate(self.bird_frames[frame], key[1] * 5.0)
            self._rotated[key] = rotated
        screen.blit(rotated, rotated.get_rect(center=(BIRD_X, int(self.bird_y))))

    def _text(self, screen, font, text, center, color=None, shadow=True):
        color = self.theme.text if color is None else color
        if shadow:
            shadow = self.theme.ink
            label = font.render(text, True, shadow)
            screen.blit(label, label.get_rect(center=(center[0] + 3, center[1] + 3)))
        label = font.render(text, True, color)
        screen.blit(label, label.get_rect(center=center))

    def draw_score(self, screen):
        self._text(screen, self.font_huge, str(self.score), (WIDTH // 2, 90))

    def draw_panel(self, screen, rect):
        panel = pygame.Surface(rect.size, pygame.SRCALPHA)
        panel.fill(self.theme.panel)
        screen.blit(panel, rect.topleft)
        pygame.draw.rect(screen, WHITE, rect, 3, border_radius=14)

    def draw_menu(self, screen):
        rect = pygame.Rect(0, 0, 760, 320)
        rect.center = (WIDTH // 2, HEIGHT // 2 - 70)
        self.draw_panel(screen, rect)
        self._text(screen, self.font_big, self.theme.title, (WIDTH // 2, rect.top + 66))
        prompt = "SPRING om te starten" if self.sensor.name != "toetsenbord" else "SPATIEBALK om te starten"
        self._text(screen, self.font, prompt, (WIDTH // 2, rect.top + 140))
        self._text(screen, self.font_small, "invoer: %s" % self.sensor.describe(),
                   (WIDTH // 2, rect.top + 190), self.theme.text_dim, False)
        self._text(screen, self.font_small, "beste score: %d" % self.best,
                   (WIDTH // 2, rect.top + 222), self.theme.text_dim, False)
        self._text(screen, self.font_small, "D = meter   F = volledig scherm   Esc = stoppen",
                   (WIDTH // 2, rect.top + 268), self.theme.text_faint, False)

    def draw_warmup(self, screen):
        rect = pygame.Rect(0, 0, 720, 236)
        rect.center = (WIDTH // 2, HEIGHT // 2 - 60)
        self.draw_panel(screen, rect)
        self._text(screen, self.font_big, "even je ritme meten", (WIDTH // 2, rect.top + 60))
        self._text(screen, self.font, "blijf rustig doorspringen",
                   (WIDTH // 2, rect.top + 122))

        # bolletjes die vollopen, zodat je ziet hoe lang het nog duurt
        done = len(self._warmup_times)
        step, radius = 36, 10
        left = WIDTH // 2 - (self.warmup_jumps - 1) * step // 2
        y = rect.top + 180
        for i in range(self.warmup_jumps):
            middle = (left + i * step, y)
            if i < done:
                pygame.draw.circle(screen, self.theme.text, middle, radius)
            else:
                pygame.draw.circle(screen, self.theme.text_faint, middle, radius, 2)

    def draw_gameover(self, screen):
        rect = pygame.Rect(0, 0, 620, 300)
        rect.center = (WIDTH // 2, HEIGHT // 2 - 20)
        self.draw_panel(screen, rect)
        self._text(screen, self.font_big, "GAME OVER", (WIDTH // 2, rect.top + 62))
        self._text(screen, self.font_huge, str(self.score), (WIDTH // 2, rect.top + 150))
        self._text(screen, self.font_small, "beste score: %d" % self.best,
                   (WIDTH // 2, rect.top + 210), self.theme.text_dim, False)
        wait = self.restart_delay - (time.monotonic() - self.dead_at)
        if wait > 0:
            self._text(screen, self.font, "even wachten...", (WIDTH // 2, rect.top + 258))
        else:
            prompt = ("SPRING om opnieuw te spelen" if self.sensor.name != "toetsenbord"
                      else "SPATIEBALK om opnieuw te spelen")
            self._text(screen, self.font, prompt, (WIDTH // 2, rect.top + 258))

    def draw_debug(self, screen):
        detector = self.detector
        rect = pygame.Rect(24, HEIGHT - 236, 470, 212)
        self.draw_panel(screen, rect)

        gemeten = ("%.2fs" % self.measured_cycle) if self.measured_cycle else "-"
        lines = [
            "invoer: %s" % self.sensor.describe(),
            "fps: %d   sprongen/min: %.0f" % (self.clock.get_fps(), detector.hits_per_minute()),
            "ritme: %s gemeten   %.2fs neutraal" % (gemeten, self.neutral_cycle),
            "cooldown: %d ms   geblokkeerd: %d" % (int(detector.cooldown * 1000),
                                                   detector.blocked),
        ]
        if not detector.impulse_mode:
            lines.append("drempel: %.3f   nullijn: %.3f" % (detector.threshold, detector.baseline or 0.0))
            lines.append("niveau: %.3f   piek: %.3f" % (detector.level, detector.peak))
        elif self.sensor.name == "gpio":
            lines.append("drempel: op de module zelf (potmeter)")
        else:
            lines.append("drempel: niet van toepassing")

        y = rect.top + 16
        for line in lines:
            label = self.font_small.render(line, True, WHITE)
            screen.blit(label, (rect.left + 18, y))
            y += 24

        bar = pygame.Rect(rect.left + 18, rect.bottom - 58, rect.width - 36, 26)
        pygame.draw.rect(screen, (10, 14, 20), bar, border_radius=6)
        scale = max(0.05, detector.threshold * 2.5, detector.peak * 1.1)
        level_w = int(bar.width * min(1.0, detector.level / scale))
        peak_x = bar.left + int(bar.width * min(1.0, detector.peak / scale))
        color = (240, 96, 84) if detector.level >= detector.threshold else (120, 210, 140)
        if level_w > 0:
            pygame.draw.rect(screen, color, (bar.left, bar.top, level_w, bar.height), border_radius=6)
        pygame.draw.line(screen, (250, 220, 120), (peak_x, bar.top), (peak_x, bar.bottom), 2)
        if not detector.impulse_mode:
            thr_x = bar.left + int(bar.width * min(1.0, detector.threshold / scale))
            pygame.draw.line(screen, WHITE, (thr_x, bar.top - 4), (thr_x, bar.bottom + 4), 3)
        pygame.draw.rect(screen, WHITE, bar, 2, border_radius=6)

        hint = ("pijltjes = drempel bijstellen   S = opslaan"
                if not detector.impulse_mode else "D = meter uit")
        label = self.font_small.render(hint, True, self.theme.text_faint)
        screen.blit(label, (rect.left + 18, rect.bottom - 26))

        since = time.monotonic() - detector.last_hit_t
        if since < 0.35:
            pygame.draw.circle(screen, (250, 220, 120), (rect.right - 30, rect.top + 28), 12)
