import sys, zlib, re, io, gzip

path = sys.argv[1]
data = open(path, 'rb').read()
print("size", len(data))

# 暴力：对每个偏移尝试 raw deflate 解压
found = []
for pos in range(0, len(data)-2):
    if data[pos] == 0x1f and data[pos+1] == 0x8b:
        continue
    try:
        d = zlib.decompressobj(-15)
        out = d.decompress(data[pos:])
        if len(out) > 200:
            found.append((pos, out))
    except Exception:
        pass

print("raw deflate hits:", len(found))
for pos, out in found[:20]:
    print(f"pos={pos} len={len(out)} head={out[:80]!r}")
