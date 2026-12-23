"""Detect loss of frame or clock progress during device runs."""
import re


FRAME_LINE = re.compile(r"^tl: v (\d+) ready (\d+) shown (\d+) done (\d+)", re.M)
# Only Mach-clock microseconds can be compared with a completed frame. Some TL
# records end in a frame number, GPU counter, or a decimal backtrace word.
TL_TIME = re.compile(r"^tl: (?:[^\r\n]+? at |c before \d+ seen \d+ read |"
                     r"src \d+ begin \d+ end |R clock ao \d+ mach )(\d+)(?=[:\s]|$)", re.M)
STILL_NO_FRAMES = re.compile(r"framewatch: still no frames, (\d+) s(?: at (\d+))?")
METAL_HEARTBEAT = re.compile(r"(?:^|[ \t])annibalemetal\[(?:SpringBoard|backboardd) \d+\]: "
                            r"tl: cnt (?:\d+ ){5}(\d+)\r?$", re.M)
BACKLIGHT_WRITE = re.compile(r"^MiniAppleARMBacklight: [^\r\n]*?; (panel off \((?:value )?0\), keeping|"
                             r"value \d+, [\d.]+ nits, level \d+ of \d+)[^\r\n]*", re.M)


def frame_progress(path):
    """Read frame completions, the latest uptime timestamp and the last applied backlight request."""
    if not path.is_file():
        return None
    text = path.read_text(errors="replace")
    panel_off = False
    for write in BACKLIGHT_WRITE.finditer(text):
        if ", not written" not in write.group():
            panel_off = write[1].startswith("panel off")
    frames = FRAME_LINE.findall(text)
    ids = [int(f[0]) for f in frames]
    done = [int(f[3]) for f in frames]
    last = max(range(len(done)), key=done.__getitem__) if done else None
    frame_done = done[last] if last is not None else 0
    quiet = 0
    quiet_at = 0
    for sample in STILL_NO_FRAMES.finditer(text):
        quiet_at = int(sample[2] or 0)
        quiet = int(sample[1]) if not quiet_at or quiet_at > frame_done else 0
    newest = max(frame_done, quiet_at, max(map(int, TL_TIME.findall(text)), default=0))
    if panel_off:
        # Compositors still publish their uptime heartbeat while scanout is idle.
        newest = max(newest, max(map(int, METAL_HEARTBEAT.findall(text)), default=0))
    gaps = [(b - a) / 1e6 for a, b in zip(done, done[1:]) if b >= a]
    return {"frame_id": ids[last] if last is not None else None, "frame_done_us": frame_done or None,
            "newest_tl_us": newest, "panel_off": panel_off, "log_tail": hash(text[-2000:]),
            "max_gap_seconds": round(max(gaps), 3) if gaps else 0.0, "quiet_seconds": quiet}


# With the panel off nothing draws and the compositors keep quiet; the kernel still says something at
# least once a minute (the summary of the buttons' reads).
PANEL_OFF_SECONDS = 90


class FrameWatchdog:
    def __init__(self):
        self.frame_id = None
        self.last_progress = None
        self.panel_off = False
        self.last_clock = 0
        self.last_tail = None
        self.wake_clock = 0
        self.wake_wall = None

    def observe(self, reading, now, timeout):
        clock = reading["newest_tl_us"]
        off = reading["panel_off"]
        if self.panel_off and not off:
            self.wake_wall, self.wake_clock = now, clock
            self.last_progress = now
        tail = reading.get("log_tail")
        if off and (not self.panel_off or clock > self.last_clock or tail != self.last_tail):
            self.last_progress = now
        self.last_tail = tail
        self.panel_off = off
        self.last_clock = max(self.last_clock, clock)
        if reading["frame_id"] is not None and self.frame_id != reading["frame_id"]:
            self.frame_id = reading["frame_id"]
            self.last_progress = now

        no_new = None if self.last_progress is None else now - self.last_progress
        frame_done = reading["frame_done_us"]
        trailing = 0 if off or frame_done is None else max(0, clock - max(frame_done, self.wake_clock)) / 1e6
        quiet = 0 if off else reading["quiet_seconds"]
        if self.wake_wall is not None:
            quiet = min(quiet, now - self.wake_wall)
        if off:
            timeout = max(timeout, PANEL_OFF_SECONDS)
        if max(no_new or 0, trailing, quiet) < timeout:
            return None
        return {"last_frame_id": self.frame_id, "no_new_frame_seconds": None if no_new is None else round(no_new, 2),
                "frame_trailing_seconds": round(trailing, 2), "framewatch_quiet_seconds": quiet,
                "max_frame_gap_seconds": reading["max_gap_seconds"], "panel_off": off}
