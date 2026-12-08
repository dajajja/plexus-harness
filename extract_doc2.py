import sys, re

path = sys.argv[1]
data = open(path, 'rb').read()
print("file size:", len(data))

# WPS .doc 正文通常是 GB18030 编码。提取连续的中文/ASCII 字节段
def is_cjk(b):
    return b >= 0x81

out = []
i = 0
buf = bytearray()
while i < len(data):
    b = data[i]
    if 0x20 <= b <= 0x7E or b in (0x0D, 0x0A, 0x09):
        buf.append(b); i += 1
    elif b >= 0x81 and i+1 < len(data) and data[i+1] >= 0x40:
        buf.append(b); buf.append(data[i+1]); i += 2
    else:
        if len(buf) >= 6:
            out.append(bytes(buf))
        buf = bytearray(); i += 1
if len(buf) >= 6:
    out.append(bytes(buf))

print("segments:", len(out))
for seg in out:
    try:
        s = seg.decode('gb18030')
    except Exception:
        continue
    s = s.strip()
    if len(s) >= 4:
        print(s)
