# btrfs-fsync-efbig-repro

Reproducer for a btrfs fast fsync regression from commit 4ef2c403d24c
("btrfs: increment extent count once when logging extents during fast
fsync", v7.4-rc1), fixed by the patch "btrfs: don't count skipped extent
maps towards the fast fsync limit" on linux-btrfs@vger.kernel.org.

Extent maps from past transactions are skipped by fast fsync but still
count towards the -EFBIG limit, which that commit halved from 32K to 16K.
A file with more than 16K of them now gets a full transaction commit on
fsync instead of a log sync.

## Requirements

root, python3, btrfs-progs, util-linux. Uses a 2 GiB sparse loop image
in /tmp/btrfs-efbig (or the directory given as the second argument).

## Usage

```
sudo NS="8000 15000 18000 25000 31000 34000" \
    python3 -I btrfs_fsync_efbig_repro.py $(which mkfs.btrfs)
```

## Results (transaction commits during the final fsync)

| N | 7.2.15 | 7.2.15 + 4ef2c403d24c | + fix |
|---|---|---|---|
| 15000 | 0 | 0 | 0 |
| 18000 | 0 | 1 | 0 |
| 31000 | 0 | 1 | 0 |
| 34000 | 1 | 1 | 0 |

Same pattern on v6.18 / v7.4-rc3 / v7.4-rc3 + fix. Full output in `output/`.
