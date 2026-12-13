"""Drops this machine's page cache for the given files or folders (posix_fadvise DONTNEED, no root needed). On a DGX
Spark the GPU's free memory excludes the page cache, so a large model just downloaded or loaded once can keep a new
CUDA process from starting; evicting those files' clean pages gives the memory back. Files only; nothing is deleted.

    python scripts/evict_cache.py <path> [<path> ...]
"""
import os, sys

total = 0
for root in sys.argv[1:]:
    for dp, _, fn in (os.walk(root) if os.path.isdir(root) else [(os.path.dirname(root), [], [os.path.basename(root)])]):
        for f in fn:
            p = os.path.join(dp, f)
            try:
                fd = os.open(p, os.O_RDONLY)
                try:
                    os.fdatasync(fd) if os.access(p, os.W_OK) else None
                    os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                    total += os.fstat(fd).st_size
                finally:
                    os.close(fd)
            except OSError:
                pass
print(f"advised {total / 2**30:.1f} GiB of files out of the page cache")
