import gzip, io, json, sys, os, re, zlib

path = sys.argv[1]
data = open(path, 'rb').read()
print("file size:", len(data))

# Axure rp: 头部是索引，之后是若干 gzip 流。逐个尝试从每个 1f8b 位置解压
positions = [m.start() for m in re.finditer(b'\x1f\x8b\x08', data)]
print("candidate gzip positions:", positions)

results = []
for pos in positions:
    try:
        dec = gzip.GzipFile(fileobj=io.BytesIO(data[pos:]))
        content = dec.read()
        results.append((pos, content))
    except Exception as e:
        pass

print("successfully decompressed:", len(results))
for pos, content in results:
    print(f"--- pos={pos} len={len(content)} ---")
    try:
        txt = content.decode('utf-8')
        print("UTF-8 OK, first 300 chars:")
        print(txt[:300])
        # 尝试 JSON
        try:
            obj = json.loads(txt)
            print(">>> valid JSON, top keys:", list(obj.keys())[:20])
        except Exception as e:
            print("not pure JSON:", e)
    except Exception as e:
        print("not utf-8:", e, content[:80])
