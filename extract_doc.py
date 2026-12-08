import sys, re, os

path = sys.argv[1]
data = open(path, 'rb').read()
print("file size:", len(data))

# 尝试从 WordDocument 流中提取 UTF-16LE 中文/ASCII 文本
# 简单启发式：找连续的可打印 UTF-16LE 序列
texts = []
i = 0
buf = []
while i + 1 < len(data):
    ch = data[i] | (data[i+1] << 8)
    if (0x4E00 <= ch <= 0x9FFF) or (0x20 <= ch <= 0x7E) or ch in (0x0D, 0x0A, 0x09) or (0x3000 <= ch <= 0x303F) or (0xFF00 <= ch <= 0xFFEF):
        buf.append(chr(ch))
        i += 2
    else:
        if len(buf) >= 4:
            texts.append(''.join(buf))
        buf = []
        i += 1
if len(buf) >= 4:
    texts.append(''.join(buf))

print("segments:", len(texts))
for t in texts:
    t = t.strip()
    if len(t) >= 4:
        print(t)
