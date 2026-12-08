import json, os

sessions_dir = r"D:\后端项目\万象互联\plexus-harness\backend\sessions"
for d in sorted(os.listdir(sessions_dir)):
    hp = os.path.join(sessions_dir, d, "header.json")
    lp = os.path.join(sessions_dir, d, "log.jsonl")
    if not os.path.exists(hp):
        continue
    h = json.load(open(hp, encoding="utf-8"))
    has_tool_call = False
    max_step = 0
    with open(lp, encoding="utf-8") as f:
        for line in f:
            o = json.loads(line)
            if o["kind"] == "tool_call":
                has_tool_call = True
            max_step = max(max_step, o.get("step", 0) or 0)
    title = h.get("title", "?")
    print(f"{d:25s} title={title:<20s} rev={h['revision']:>2} max_step={max_step} tool_calls={'YES' if has_tool_call else 'NO '}")