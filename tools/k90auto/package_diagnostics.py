"""Source inputs and build options for the optional device log probes."""
from dataclasses import dataclass
import json


@dataclass
class LogProbe:
    name: str
    source: str
    processes: list[str]
    flags: list[str]
    includes: tuple[str, ...] = ()

    @property
    def filename(self):
        return f"libannibale-{self.name}.dylib"


def enabled_probes(env):
    probes = []
    for name in ("xpcwatch", "oslog", "bbtrace", "sgtrace", "cstrace"):
        processes = env.get(name.upper(), "").split()
        if not processes:
            continue
        flags = ["-Os", "-Wall", "-Wextra", "-Werror"]
        if name in ("bbtrace", "cstrace"):
            flags.extend(["-framework", "CoreFoundation", "-framework", "IOKit"])
        if name == "oslog":
            if env.get("OSLOG_MASK_PRIVATE") == "1":
                flags.append("-DOSLOG_MASK_PRIVATE")
            if env.get("OSLOG_DEBUG") == "1":
                flags.append("-DOSLOG_LEVEL=OS_LOG_TYPE_DEBUG")
            if env.get("OSLOG_LINES"):
                flags.append(f"-DOSLOG_LINES={int(env['OSLOG_LINES'])}")
            if env.get("OSLOG_MATCH"):
                flags.append("-DOSLOG_MATCH=" + json.dumps(env["OSLOG_MATCH"]))
        source = "oslogwatch" if name == "oslog" else name
        includes = ("userland/src/inject/cstrace_g35e.inc",) if name == "cstrace" else ()
        probes.append(LogProbe(name, f"userland/src/inject/{source}.c", processes, flags, includes))
    return probes


def extension_environment(env):
    settings = {}
    for item in env.get("EXT_ENV", "").split():
        name, _, value = item.partition(":")
        if not name or "/" in name or name in (".", "..") or "=" not in value or value.startswith("="):
            raise SystemExit(f"EXT_ENV item {item!r} is not NAME:KEY=VALUE")
        settings.setdefault(name, []).append(value)
    return settings
