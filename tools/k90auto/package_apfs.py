"""Read the finished APFS images and verify packaging changes."""
import hashlib

from apfs import Container, pick_volume, walk, ROOT_DIR_INO_NUM
from mkapfs import DT_REG, UF_COMPRESSED


def records(path):
    """Every path in a root image, with the metadata mkapfs.py would have to reproduce."""
    container = Container(str(path))
    volume = pick_volume(container, None)
    meta, bodies = {}, {}
    for name, _, fid, kind in [("/", "", ROOT_DIR_INO_NUM, 4), *walk(volume, ROOT_DIR_INO_NUM)]:
        inode = volume.inode(fid)
        data = inode.contents() if kind == 8 else inode.symlink_target_bytes() if kind == 10 else b""
        bodies[name] = data
        meta[name] = {"kind": kind, "sha256": hashlib.sha256(data).hexdigest(),
                      **{k: getattr(inode, k) for k in
                         ["mode", "owner", "group", "create_time", "mod_time", "change_time",
                          "access_time", "protection_class", "bsd_flags", "internal_flags", "nlink"]},
                      "xattrs": {n: hashlib.sha256(volume.xattr_bytes(fid, n, inode.xattrs)).hexdigest()
                                 for n in inode.xattrs}}
    container.close()
    return meta, bodies


def check_change(name, diff, before, after):
    allowed = {"sha256", "xattrs", "internal_flags", "nlink"}
    if "bsd_flags" in diff:
        # mkapfs uses decmpfs only when the compressed file saves blocks.
        # A different signed payload may cross that threshold in either direction.
        a, b = diff["bsd_flags"]
        assert a ^ b == UF_COMPRESSED and "sha256" in diff, (name, "unexpected BSD flags", a, b)
        for meta in (before, after):
            assert meta["kind"] == DT_REG, (name, "non-file changed compression")
            assert bool(meta["bsd_flags"] & UF_COMPRESSED) == ("com.apple.decmpfs" in meta["xattrs"]), name
        allowed.add("bsd_flags")
    assert set(diff) <= allowed, (name, sorted(diff))
