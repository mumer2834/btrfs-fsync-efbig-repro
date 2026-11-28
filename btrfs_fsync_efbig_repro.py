#!/usr/bin/env python3
"""
Reproducer: btrfs fast fsync falls back to a full transaction commit with
half as many stale extent maps as before.

Commit 4ef2c403d2 ("btrfs: increment extent count once when logging extents
during fast fsync", v7.4-rc1) changed btrfs_log_changed_extents() from

    if (++num > 32768) -> -EFBIG      (every em)
    ... num++                          (only ems actually logged)
to
    if (++num > SZ_16K) -> -EFBIG      (every em)

For logged extents the limit is unchanged (2/32K == 1/16K), but extent maps
that are skipped because em->generation < trans->transid now count against a
limit half the size.  Those stale entries stay on modified_extents across
transaction commits until the next fsync, so a file with 16K-32K extents
written since its last fsync (in earlier transactions) now gets a full
transaction commit on fsync instead of a log sync.

Procedure (per N):
  mkfs + mount (commit=900, nodiscard)
  write (N+1)*8K densely, fsync         (clears NEEDS_FULL_SYNC and
                                         empties modified_extents)
  N x 4K overwrites at 8K stride        (exactly N extent maps on the list)
  sync                                  (commit: those ems become stale;
                                         skipped with STALE=0)
  4K overwrite at offset 0 + fsync      <- measured
Reported: transaction commits during that fsync (from
/sys/fs/btrfs/<fsid>/commit_stats) and its wall time.

Run as root:  python3 -I btrfs_fsync_efbig_repro.py MKFS_BTRFS [workdir]
"""
import os, re, subprocess, sys, time

MKFS = sys.argv[1] if len(sys.argv) > 1 else "mkfs.btrfs"
WORK = sys.argv[2] if len(sys.argv) > 2 else "/tmp/btrfs-efbig"
IMG, MNT = f"{WORK}/fs.img", f"{WORK}/mnt"
# STALE=0: skip the sync, so the N extent maps are from the current
# transaction and all get logged (control for the logged-extent limit)
STALE = os.environ.get("STALE", "1") != "0"
NS = [int(x) for x in os.environ.get("NS", "8000 12000 20000 28000 40000").split()]


def sh(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"FAILED: {cmd}\n{r.stdout}{r.stderr}")
    return r.stdout


def commits(fsid):
    s = open(f"/sys/fs/btrfs/{fsid}/commit_stats").read()
    return int(re.search(r"commits (\d+)", s)[1])


def run(n):
    sh(f"umount {MNT} 2>/dev/null || true")
    os.makedirs(MNT, exist_ok=True)
    sh(f"rm -f {IMG}; truncate -s 2G {IMG}")
    sh(f"{MKFS} -q -f {IMG}")
    sh(f"mount -o loop,commit=900,nodiscard {IMG} {MNT}")
    fsid = sh(f"findmnt -n -o UUID {MNT}").strip() or \
        re.search(r"uuid: (\S+)", sh(f"blkid -p -o udev {IMG}") or "")[1]
    path = f"{MNT}/file"
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    blk = b"\xab" * 4096
    # dense region written and fsynced first: the fsync empties
    # modified_extents, so splitting these extent maps later adds nothing
    os.pwrite(fd, b"\xab" * ((n + 1) * 8192), 0)
    os.fsync(fd)
    # N non-adjacent 4K overwrites -> N separate ordered extents -> exactly
    # N extent maps on modified_extents
    for k in range(1, n + 1):
        os.pwrite(fd, b"\xef" * 4096, k * 8192)
    if STALE:
        os.sync()       # commit: the N extent maps become past-transaction
    c0 = commits(fsid)
    os.pwrite(fd, b"\xcd" * 4096, 0)
    t0 = time.perf_counter()
    os.fsync(fd)
    dt = time.perf_counter() - t0
    c1 = commits(fsid)
    os.close(fd)
    sh(f"umount {MNT}")
    return c1 - c0, dt


def main():
    if os.geteuid():
        sys.exit("run as root")
    os.makedirs(WORK, exist_ok=True)
    print(f"kernel {os.uname().release}")
    kind = "stale" if STALE else "logged"
    print(f"{kind + ' extent maps':>17}   commits during fsync   fsync time")
    for n in NS:
        c, dt = run(n)
        print(f"{n:>17}   {c:>20}   {dt * 1000:8.1f} ms")


if __name__ == "__main__":
    main()
