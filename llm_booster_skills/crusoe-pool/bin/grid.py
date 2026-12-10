import json, os, time, subprocess

POOL = "/shared_nfs/crusoe-pool"
st = json.load(open(os.path.join(POOL, "state.json")))
now = time.time()
holds = (st.get("holds") or {}).get("nodes", {})
leases = list(st.get("leases", {}).values())
FRESH = 180
LET = {"yuhzhu": "Y", "ygan": "G", "zhiyan": "Z", "xiaobizh": "B", "xingjche": "X",
       "zejchen": "E", "lingzha": "L", "zwan": "W", "perzhang": "P", "mengqing.cao": "M",
       "yajizhan": "J", "hexwang": "H", "junyan.yang": "U"}


def letter(u):
    if u not in LET:
        c = u[0].upper()
        used = set(LET.values())
        while c in used:
            c = chr(ord(c) + 1)
        LET[u] = c
    return LET[u]


def fmt_rem(ts):
    if not ts:
        return ""
    s = int(ts - now)
    if s <= 0:
        return "ended"
    d, r = divmod(s, 86400)
    h, r = divmod(r, 3600)
    m = r // 60
    return ("%dd%02dh" % (d, h)) if d else ("%dh%02dm" % (h, m))


def probe(n):
    try:
        d = json.load(open(os.path.join(POOL, "probe", n + ".json")))
        if now - d["ts"] > FRESH:
            return None
        return {int(k): tuple(v) for k, v in d["gpus"].items()}
    except Exception:
        return None


nodes = sorted(set(holds) | {al["node"] for L in leases for al in L["alloc"]})
rows, summary = [], {"idle": [], "busy": [], "unknown": []}
for n in nodes:
    h = holds.get(n) or {}
    pr = probe(n)
    cover = {}
    names = []
    for L in leases:
        for al in L["alloc"]:
            if al["node"] != n:
                continue
            for g in al["gpus"]:
                cover[g] = L
            names.append("%s %s %s \"%s\"" % (letter(L["user"]), L["user"], L["id"],
                                             (("[P0] " if L.get("prio") == "p0" else "") + L["purpose"])[:44]))
    cells = []
    for g in range(8):
        if g in cover:
            cells.append(letter(cover[g]["user"]))
        elif pr is None:
            cells.append("?")
        else:
            vram, gfx = pr.get(g, (0, 0))
            cells.append("#" if (vram > 2048 or gfx > 0) else ".")
    if pr is None:
        summary["unknown"].append(n)
    elif all(c in ".:" for c in cells):
        summary["idle"].append(n)
    else:
        summary["busy"].append(n)
    hold = ""
    if h:
        succ = "+" if h.get("succ") else "!"
        hold = "%s %s %s%s" % (h.get("user", "?"), h.get("job", ""), fmt_rem(h.get("end")), succ)
    rows.append((n, cells, hold, names))

print("NODE   GPU 0-7          HOLD (owner job remaining)     谁在用")
for n, cells, hold, names in rows:
    line = "%-6s %s   %-30s " % (n, " ".join(c * 1 for c in cells), hold)
    print(line + (names[0] if names else ""))
    for x in names[1:]:
        print(" " * 47 + x)
print()
print("图例: 字母=该卡被租约占用(Y yuhzhu, G ygan, Z zhiyan, B xiaobizh, X xingjche, ...)  "
      "# 无租约但在用(显存>2GB 或有计算)  . 空闲  ? 无遥测(盲节点, 未知)")
print("HOLD 后缀: + 有后继  ! 无后继(到期退出池子)")
print()
print("空闲(可开发): %s" % (", ".join(summary["idle"]) or "无"))
print("在用: %s" % (", ".join(summary["busy"]) or "无"))
print("未知(无遥测): %s" % (", ".join(summary["unknown"]) or "无"))
try:
    out = subprocess.run(["/shared_nfs/crusoe-pool/bin/cgp", "status"], capture_output=True, text=True,
                         timeout=60).stdout
    sec = out.split("QUEUE", 1)
    if len(sec) == 2:
        q = sec[1].split("\nUSER", 1)[0].strip().splitlines()
        print()
        print("排队:")
        for l in q[:12]:
            print(l)
except Exception as e:
    print("queue unavailable: %s" % e)
