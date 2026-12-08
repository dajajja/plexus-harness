import json

with open(r"D:\后端项目\万象互联\plexus-harness\backend\sessions\741ec2185afd\log.jsonl", "r", encoding="utf-8") as f:
    for line in f:
        obj = json.loads(line.strip())
        print(f"step={obj.get('step','?'):>3} kind={obj['kind']:<12} text={obj.get('text','')[:120]}")

print("\n" + "="*60)
print("header.json:")
with open(r"D:\后端项目\万象互联\plexus-harness\backend\sessions\741ec2185afd\header.json", "r", encoding="utf-8") as f:
    print(f.read())