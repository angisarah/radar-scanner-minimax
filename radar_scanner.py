"""
Modern Radar Scanner
====================
A pygame-based real-time radar visualizer that plots targets from
(angle, distance) pairs — typically a laser rangefinder + motor angle setup.

Run:
    pip install pygame
    python radar_scanner.py

Controls
--------
  a,d     : rotate motor angle manually (steer the sweep)
  s       : stop / start the auto-sweep
  + / -   : change sweep speed
  c       : clear all targets
  ENTER   : add a target. Type as:  angle,distance   e.g.  45,3.2
  ESC / Q : quit

You can also pre-load targets by editing TARGETS at the bottom of the file,
or by sending data over stdin: one line per reading, e.g. "12.5 1.8".
"""

import math
import sys
import os
import collections
import pygame

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
WIDTH, HEIGHT = 1100, 760
SIDEBAR_W = 320
SCAN_CENTER = ((WIDTH - SIDEBAR_W) // 2, HEIGHT // 2)
SCAN_RADIUS = min(SCAN_CENTER[0], SCAN_CENTER[1]) - 40
MAX_DISTANCE = 10.0          # meters, the outer ring
TARGET_LIFETIME = 8.0        # seconds a target blip lingers / fades
SWEEP_PERIOD = 4.0           # seconds per full revolution
FPS = 60

# Palette (modern ops / sci-fi green-cyan)
BG          = (5, 10, 14)
PANEL_BG    = (10, 18, 24)
GRID        = (0, 80, 70)
GRID_BRIGHT = (0, 140, 120)
RING        = (0, 110, 95)
SWEEP       = (0, 255, 180)
SWEEP_FADE  = (0, 255, 180, 60)
TARGET      = (255, 80, 80)
TARGET_TRAIL= (255, 200, 80)
HUD_FG      = (180, 255, 230)
HUD_DIM     = (90, 140, 130)
TEXT        = (220, 240, 235)
ACCENT      = (0, 255, 200)
WARN        = (255, 180, 60)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def polar_to_xy(angle_deg, distance, cx, cy, radius, max_dist):
    """Polar (angle in deg, distance in meters) -> screen (x, y).
    Angle 0° points UP (North). Increases clockwise (compass-style)."""
    a = math.radians(angle_deg - 90)  # -90 so 0° is up
    r = (distance / max_dist) * radius
    return cx + r * math.cos(a), cy + r * math.sin(a)


def angle_diff(a, b):
    """Smallest signed difference b -> a, in degrees, range (-180, 180]."""
    d = (a - b + 540) % 360 - 180
    return d


# ---------------------------------------------------------------------------
# Radar
# ---------------------------------------------------------------------------
class Radar:
    def __init__(self):
        self.targets = []  # list of (angle_deg, distance, t_added)
        self.sweep_angle = 0.0
        self.sweep_speed = 360.0 / SWEEP_PERIOD     # deg/sec
        self.auto_sweep = True
        self.motor_angle = 0.0                      # current physical motor
        self.input_buffer = ""
        self.input_active = False
        self.last_sweep_ping = {}                   # angle -> time, for flash

    # ---- data in -----------------------------------------------------------
    def add_target(self, angle, distance):
        angle %= 360
        distance = max(0.0, min(distance, MAX_DISTANCE))
        self.targets.append([angle, distance, pygame.time.get_ticks() / 1000.0])

    def load_from_stdin(self, lines):
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                parts = line.replace(",", " ").split()
                a = float(parts[0]); d = float(parts[1])
                self.add_target(a, d)
            except Exception:
                pass

    # ---- update ------------------------------------------------------------
    def update(self, dt):
        if self.auto_sweep:
            self.sweep_angle = (self.sweep_angle + self.sweep_speed * dt) % 360
        # cull old targets
        now = pygame.time.get_ticks() / 1000.0
        self.targets = [t for t in self.targets if now - t[2] < TARGET_LIFETIME]

    # ---- input -------------------------------------------------------------
    def handle_key(self, event):
        if event.key == pygame.K_RETURN:
            if self.input_buffer.strip():
                self._parse_and_add(self.input_buffer)
                self.input_buffer = ""
                self.input_active = False
            else:
                self.input_active = True
        elif event.key == pygame.K_BACKSPACE:
            self.input_buffer = self.input_buffer[:-1]
        elif event.key == pygame.K_a:
            self.motor_angle = (self.motor_angle - 5) % 360
        elif event.key == pygame.K_d:
            self.motor_angle = (self.motor_angle + 5) % 360
        elif event.key == pygame.K_s:
            self.auto_sweep = not self.auto_sweep
        elif event.key in (pygame.K_PLUS, pygame.K_KP_PLUS, pygame.K_EQUALS):
            self.sweep_speed = min(720, self.sweep_speed * 1.15)
        elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.sweep_speed = max(30, self.sweep_speed / 1.15)
        elif event.key == pygame.K_c:
            self.targets.clear()
            self.last_sweep_ping.clear()
        elif event.unicode and event.unicode.isprintable() and self.input_active:
            if event.unicode in "0123456789.-+, ":
                self.input_buffer += event.unicode

    def _parse_and_add(self, text):
        text = text.strip().replace(",", " ")
        parts = text.split()
        if len(parts) >= 2:
            try:
                a = float(parts[0]); d = float(parts[1])
                self.add_target(a, d)
            except ValueError:
                pass

    # ---- drawing -----------------------------------------------------------
    def draw(self, surface, font, font_big, font_hud, font_small):
        cx, cy = SCAN_CENTER
        r = SCAN_RADIUS
        now = pygame.time.get_ticks() / 1000.0

        # --- background plate for the radar ---
        radar_surf = pygame.Surface((r * 2 + 80, r * 2 + 80), pygame.SRCALPHA)
        pygame.draw.circle(radar_surf, (8, 18, 22, 255),
                           (radar_surf.get_width() // 2, radar_surf.get_height() // 2),
                           r + 4)
        pygame.draw.circle(radar_surf, (12, 28, 32, 255),
                           (radar_surf.get_width() // 2, radar_surf.get_height() // 2),
                           r)
        surface.blit(radar_surf, (cx - r - 40, cy - r - 40))

        # --- distance rings + labels ---
        for i, frac in enumerate([0.25, 0.5, 0.75, 1.0]):
            rr = int(r * frac)
            color = GRID_BRIGHT if i == 3 else GRID
            pygame.draw.circle(surface, color, (cx, cy), rr, 1)
            dist = MAX_DISTANCE * frac
            label = f"{dist:.1f}m"
            ts = font_small.render(label, True, GRID_BRIGHT)
            surface.blit(ts, (cx + 6, cy - rr - 14))

        # --- crosshairs (N/E/S/W) ---
        pygame.draw.line(surface, GRID, (cx - r, cy), (cx + r, cy), 1)
        pygame.draw.line(surface, GRID, (cx, cy - r), (cx, cy + r), 1)
        for frac in (0.25, 0.5, 0.75):
            d = int(r * frac)
            pygame.draw.line(surface, (0, 50, 45), (cx - d, cy), (cx - d + 6, cy), 1)
            pygame.draw.line(surface, (0, 50, 45), (cx + d - 6, cy), (cx + d, cy), 1)
            pygame.draw.line(surface, (0, 50, 45), (cx, cy - d), (cx, cy - d + 6), 1)
            pygame.draw.line(surface, (0, 50, 45), (cx, cy + d - 6), (cx, cy + d), 1)

        # --- angle labels ---
        cardinal = {0: "N", 90: "E", 180: "S", 270: "W"}
        for deg in range(0, 360, 30):
            x, y = polar_to_xy(deg, MAX_DISTANCE * 1.02, cx, cy, r, MAX_DISTANCE)
            label = cardinal.get(deg, f"{deg}°")
            ts = font_small.render(label, True, GRID_BRIGHT)
            surface.blit(ts, ts.get_rect(center=(int(x), int(y))))

        # --- sweep beam (gradient wedge) ---
        self._draw_sweep(surface, cx, cy, r)

        # --- target trails (fading) ---
        for ang, dist, t0 in self.targets:
            age = now - t0
            if age < 0:
                continue
            alpha = max(0, 1 - age / TARGET_LIFETIME)
            x, y = polar_to_xy(ang, dist, cx, cy, r, MAX_DISTANCE)
            # trail ring
            trail_surf = pygame.Surface((r * 2 + 80, r * 2 + 80), pygame.SRCALPHA)
            pygame.draw.circle(trail_surf, (*TARGET_TRAIL, int(120 * alpha)),
                               (int(x - cx + (r + 40)), int(y - cy + (r + 40))),
                               int(4 + 10 * (1 - alpha)))
            surface.blit(trail_surf, (cx - r - 40, cy - r - 40))

        # --- targets (blips) ---
        for ang, dist, t0 in self.targets:
            age = now - t0
            if age < 0:
                continue
            x, y = polar_to_xy(ang, dist, cx, cy, r, MAX_DISTANCE)
            # crosshair on the blip
            pulse = 1 + 0.4 * math.sin(now * 6 + ang)
            sz = int(5 * pulse)
            pygame.draw.line(surface, TARGET, (int(x) - sz, int(y)), (int(x) + sz, int(y)), 2)
            pygame.draw.line(surface, TARGET, (int(x), int(y) - sz), (int(x), int(y) + sz), 2)
            pygame.draw.circle(surface, TARGET, (int(x), int(y)), 3)

            # coordinate readout next to blip
            tx = math.radians(ang)  # math angle
            dx = dist * math.cos(tx)
            dy = -dist * math.sin(tx)  # up is +
            coord_txt = f"({dx:+.2f}, {dy:+.2f})"
            ts = font_small.render(coord_txt, True, TARGET)
            surface.blit(ts, (int(x) + 10, int(y) - 8))

            # flash ping when sweep just passed
            last_ping = self.last_sweep_ping.get(round(ang, 1), -10)
            if abs(angle_diff(self.sweep_angle, ang)) < 4 and now - last_ping > 0.5:
                self.last_sweep_ping[round(ang, 1)] = now
                # brief expanding ring
                self._spawn_ping(surface, x, y)

        # --- center hub ---
        pygame.draw.circle(surface, ACCENT, (cx, cy), 5)
        pygame.draw.circle(surface, (0, 60, 50), (cx, cy), 9, 1)
        pygame.draw.line(surface, ACCENT, (cx - 12, cy), (cx + 12, cy), 1)
        pygame.draw.line(surface, ACCENT, (cx, cy - 12), (cx, cy + 12), 1)

        # --- HUD overlay ---
        self._draw_hud(surface, font, font_big, font_hud, font_small, now)

    def _spawn_ping(self, surface, x, y):
        # visual-only; rely on redraw to fade
        pass

    def _draw_sweep(self, surface, cx, cy, r):
        # Build a fading wedge behind the leading edge
        wedge = pygame.Surface((r * 2 + 80, r * 2 + 80), pygame.SRCALPHA)
        steps = 60
        span = 70  # degrees of trail
        for i in range(steps):
            t = i / steps
            a = self.sweep_angle - t * span
            rad = math.radians(a - 90)
            x1 = r + 40 + r * math.cos(rad)
            y1 = r + 40 + r * math.sin(rad)
            alpha = int(180 * (1 - t) ** 1.6)
            pygame.draw.line(wedge, (*SWEEP, alpha),
                             (r + 40, r + 40), (int(x1), int(y1)), 2)
        surface.blit(wedge, (cx - r - 40, cy - r - 40))

        # leading bright line
        rad = math.radians(self.sweep_angle - 90)
        ex = cx + r * math.cos(rad)
        ey = cy + r * math.sin(rad)
        pygame.draw.line(surface, (200, 255, 240), (cx, cy), (int(ex), int(ey)), 2)
        # bright tip
        pygame.draw.circle(surface, (220, 255, 245), (int(ex), int(ey)), 3)

    def _draw_hud(self, surface, font, font_big, font_hud, font_small, now):
        cx, cy = SCAN_CENTER
        r = SCAN_RADIUS
        # top-left status block
        lines = [
            ("RADAR  /  ACTIVE", ACCENT),
            (f"SWEEP  {self.sweep_angle:6.1f}°", HUD_FG),
            (f"MOTOR  {self.motor_angle:6.1f}°", HUD_FG),
            (f"RANGE  0 – {MAX_DISTANCE:.1f} m", HUD_FG),
            (f"TARGETS {len(self.targets):3d}", HUD_FG),
        ]
        x0, y0 = cx - r + 10, cy - r + 10
        for i, (txt, col) in enumerate(lines):
            ts = font.render(txt, True, col)
            surface.blit(ts, (x0, y0 + i * 18))

        # bottom telemetry
        bt = [
            f"SWEEP SPD  {self.sweep_speed:6.1f} °/s",
            f"PERIOD     {360.0 / max(self.sweep_speed, 0.1):5.2f} s",
            f"AUTO       {'ON' if self.auto_sweep else 'OFF'}",
        ]
        for i, txt in enumerate(bt):
            ts = font_small.render(txt, True, HUD_DIM)
            surface.blit(ts, (x0, cy + r - 12 - (len(bt) - i) * 14))


# ---------------------------------------------------------------------------
# Sidebar (targets list + input + help)
# ---------------------------------------------------------------------------
def draw_sidebar(surface, radar, font, font_big, font_hud, font_small):
    x0 = WIDTH - SIDEBAR_W
    pygame.draw.rect(surface, PANEL_BG, (x0, 0, SIDEBAR_W, HEIGHT))
    pygame.draw.line(surface, GRID, (x0, 0), (x0, HEIGHT), 1)

    y = 20
    surface.blit(font_big.render("TARGET LOG", True, ACCENT), (x0 + 20, y))
    y += 38

    # recent targets, newest first
    rows = sorted(radar.targets, key=lambda t: -t[2])[:14]
    headers = ["#", "ANGLE", "DIST", "AGE"]
    cols = [x0 + 20, x0 + 60, x0 + 130, x0 + 200]
    for h, cx in zip(headers, cols):
        surface.blit(font_small.render(h, True, HUD_DIM), (cx, y))
    y += 18
    pygame.draw.line(surface, GRID, (x0 + 16, y - 4), (x0 + SIDEBAR_W - 16, y - 4), 1)
    now = pygame.time.get_ticks() / 1000.0
    for i, (a, d, t0) in enumerate(rows):
        age = now - t0
        for txt, cx, col in [
            (f"{i+1:02d}", cols[0], HUD_DIM),
            (f"{a:6.1f}°", cols[1], TEXT),
            (f"{d:5.2f} m", cols[2], TEXT),
            (f"{age:4.1f}s", cols[3], HUD_DIM),
        ]:
            surface.blit(font_small.render(txt, True, col), (cx, y))
        y += 18

    # input line
    y2 = HEIGHT - 150
    pygame.draw.line(surface, GRID, (x0 + 16, y2 - 8), (x0 + SIDEBAR_W - 16, y2 - 8), 1)
    surface.blit(font.render("ADD READING", True, ACCENT), (x0 + 20, y2))
    surface.blit(font_small.render("format: angle,distance", True, HUD_DIM),
                 (x0 + 20, y2 + 22))
    prompt = "> " + radar.input_buffer + ("|" if radar.input_active else "")
    surface.blit(font_hud.render(prompt, True, TEXT), (x0 + 20, y2 + 46))

    # help
    y3 = HEIGHT - 70
    help_lines = [
        "[A/D] motor  [S] auto  [+/-] speed",
        "[C] clear    [ENTER] input   [Q] quit",
    ]
    for i, t in enumerate(help_lines):
        surface.blit(font_small.render(t, True, HUD_DIM), (x0 + 20, y3 + i * 16))


# ---------------------------------------------------------------------------
# Title bar
# ---------------------------------------------------------------------------
def draw_title_bar(surface, font_big, font):
    bar_h = 36
    pygame.draw.rect(surface, (8, 14, 18), (0, 0, WIDTH, bar_h))
    pygame.draw.line(surface, GRID, (0, bar_h), (WIDTH, bar_h), 1)
    surface.blit(font_big.render("◉  RADAR SCANNER  v1.0", True, ACCENT), (16, 6))
    right = font.render("LASER + MOTOR  ·  LIVE", True, HUD_DIM)
    surface.blit(right, right.get_rect(topright=(WIDTH - SIDEBAR_W - 16, 12)))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    pygame.init()
    pygame.display.set_caption("Radar Scanner")
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    clock = pygame.time.Clock()

    # font
    def F(size, bold=False):
        path = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" \
            if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
        if os.path.exists(path):
            return pygame.font.Font(path, size)
        return pygame.font.SysFont("monospace", size, bold=bold)

    font       = F(14)
    font_small = F(12)
    font_big   = F(18, bold=True)
    font_hud   = F(15, bold=True)

    radar = Radar()

    # Optional: feed initial sample targets so the first frame isn't empty.
    # Replace or remove these once your real sensor feed is wired in.
    sample = [
        (0,    6.2),  (15,   4.8),  (32,  7.5),
        (45,   3.1),  (60,   5.4),  (78,  2.0),
        (95,   6.9),  (120,  4.2),  (145, 8.0),
        (170,  3.7),  (200,  5.5),  (235, 6.1),
        (270,  4.4),  (310,  7.8),  (340, 3.3),
    ]
    for a, d in sample:
        radar.add_target(a, d)

    # Also pick up anything piped on stdin (e.g. `python radar_scanner.py < log.txt`)
    if not sys.stdin.isatty():
        radar.load_from_stdin(sys.stdin.readlines())

    running = True
    while running:
        dt = clock.tick(FPS) / 1000.0
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False
                else:
                    radar.handle_key(event)

        radar.update(dt)

        screen.fill(BG)
        draw_title_bar(screen, font_big, font)
        radar.draw(screen, font, font_big, font_hud, font_small)
        draw_sidebar(screen, radar, font, font_big, font_hud, font_small)

        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()
