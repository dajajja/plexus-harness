import gzip, io, json, sys, os, re

path = sys.argv[1]
data = open(path, 'rb').read()
print("file size:", len(data))

# 扫描所有 gzip 流
positions = [m.start() for m in re.finditer(b'\x1f\x8b\x08', data)]
print("gzip streams found:", len(positions))

out_dir = os.path.splitext(os.path.basename(path))[0] + "_extracted"
os.makedirs(out_dir, exist_ok=True)

for i, pos in enumerate(positions):
    try:
        chunk = data[pos:]
        dec = gzip.GzipFile(fileobj=io.BytesIO(chunk))
        content = dec.read()
        fn = os.path.join(out_dir, f"stream_{i:02d}.bin")
        open(fn, 'wb').write(content)
        head = content[:120]
        print(f"[{i}] pos={pos} len={len(content)} head={head[:100]!r}")
    except Exception as e:
        print(f"[{i}] pos={pos} FAIL {e}")
