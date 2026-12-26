"""Luật Tiến lên miền Nam (2-4 người, tính điểm cho vui). Chỉ có luật, không đụng tới mạng hay cơ sở dữ liệu.

Mỗi lá là một số 0..51: hạng = lá // 4 (0 là quân 3 ... 11 là át, 12 là hai), chất = lá % 4 (0 bích, 1 chuồn, 2 rô, 3 cơ).
"""
import random, time

BOT, TWO = "Máy ", 12
TURN_SECONDS, BOT_SECONDS = 45, 1.2      # hết giờ thì tự bỏ lượt / máy nghĩ bao lâu

def combo(cards):
    """Trả về (loại, độ dài, lá cao nhất) hoặc None nếu không phải bộ hợp lệ. Loại: don, doi, ba, tu, sanh, thong (đôi thông)."""
    cards = sorted(set(cards))
    n, ranks = len(cards), [c // 4 for c in cards]
    if not n:
        return None
    if len(set(ranks)) == 1:
        return {1: "don", 2: "doi", 3: "ba", 4: "tu"}[n], n, cards[-1]
    if TWO in ranks:
        return None
    if n >= 3 and ranks == list(range(ranks[0], ranks[0] + n)):
        return "sanh", n, cards[-1]
    if n >= 6 and n % 2 == 0 and ranks[::2] == ranks[1::2] == list(range(ranks[0], ranks[0] + n // 2)):
        return "thong", n, cards[-1]
    return None

def beats(new, old):
    """Bộ `new` có chặn được bộ `old` không (cả hai là kết quả của combo)."""
    (kind, n, high), (okind, on, ohigh) = new, old
    if kind == okind and n == on:
        return high > ohigh
    big = kind == "tu" or (kind == "thong" and n >= 8)            # tứ quý, bốn đôi thông
    if okind == "don" and ohigh // 4 == TWO:
        return big or kind == "thong"
    if okind == "doi" and ohigh // 4 == TWO:
        return big
    if okind == "thong" and on == 6:
        return big
    return okind == "tu" and kind == "thong" and n >= 8

def options(hand, old=None):
    """Các bộ đánh được từ bài trên tay (đủ dùng cho máy chơi), từ nhỏ tới lớn."""
    by = {}
    for c in sorted(hand):
        by.setdefault(c // 4, []).append(c)
    found = [[c] for c in hand]
    for cards in by.values():
        found += [[cards[0], c] for c in cards[1:]] + ([cards[:2] + [c] for c in cards[2:]]) + ([cards] if len(cards) == 4 else [])
    for start in by:
        run, pairs = [], []
        for rank in range(start, TWO):
            if rank not in by:
                break
            if len(run) >= 2:
                found += [run + [c] for c in by[rank]]
            if len(pairs) >= 4 and len(by[rank]) >= 2:
                found.append(pairs + [by[rank][0], by[rank][-1]])
            run = run + [by[rank][0]]
            pairs = pairs + by[rank][:2] if len(by[rank]) >= 2 and len(pairs) == 2 * (rank - start) else []
    out = [(combo(x), x) for x in found]
    return [x for c, x in sorted(out, key=lambda o: (o[0][2], o[0][1])) if old is None or beats(c, old)]

def deal(players, scores=None, leader=None, rng=random.SystemRandom()):
    deck = list(range(52))
    rng.shuffle(deck)
    hands = [sorted(deck[i * 13:i * 13 + 13]) for i in range(len(players))]
    low = min(min(h) for h in hands)
    first = leader is None       # ván đầu: ai có lá nhỏ nhất đi trước và phải đánh lá đó; ván sau người thắng đi trước
    return {"players": list(players), "hands": hands, "turn": next(i for i, h in enumerate(hands) if low in h) if first else leader,
            "must": low if first else None, "table": [], "last": None, "passed": [], "order": [], "over": False, "note": "",
            "scores": {p: (scores or {}).get(p, 0) for p in players}, "time": time.time()}

def _advance(s, after):
    n, last = len(s["players"]), s["last"]
    for k in range(1, n + 1):
        q = (after + k) % n
        if q == last:
            break
        if s["hands"][q] and q not in s["passed"]:
            s["turn"] = q
            return
    s.update(table=[], passed=[])          # mọi người đã bỏ lượt: người đánh cuối được đi tiếp (nếu đã hết bài thì tới người kế)
    s["turn"] = next(q % n for q in range(last, last + n) if s["hands"][q % n])

def play(s, i, cards):
    if s["over"] or s["turn"] != i:
        raise ValueError("Chưa tới lượt bạn")
    if not cards or len(set(cards)) != len(cards) or not set(cards) <= set(s["hands"][i]):
        raise ValueError("Hãy chọn lá bài trên tay bạn")
    new = combo(cards)
    if not new:
        raise ValueError("Bộ bài này không hợp lệ")
    if s["must"] is not None and s["must"] not in cards:
        raise ValueError("Lượt đầu phải đánh kèm lá nhỏ nhất của bạn")
    if s["table"] and not beats(new, combo(s["table"])):
        raise ValueError("Bộ này không chặn được bài trên bàn")
    chop = s["table"] and new[0] in ("tu", "thong") and combo(s["table"])[0] != new[0]
    s["hands"][i] = [c for c in s["hands"][i] if c not in cards]
    s.update(table=sorted(cards), last=i, must=None, time=time.time(), note=s["players"][i] + (" chặt!" if chop else " vừa đánh"))
    if not s["hands"][i]:
        s["order"].append(i)
        s["note"] = s["players"][i] + (" về nhất!" if len(s["order"]) == 1 else " đã hết bài")
    left = [q for q, h in enumerate(s["hands"]) if h]
    if len(left) <= 1:
        s["order"] += left
        s["over"] = True
        for place, q in enumerate(s["order"]):
            s["scores"][s["players"][q]] += len(s["players"]) - 1 - place
        return
    _advance(s, i)

def skip(s, i):
    if s["over"] or s["turn"] != i:
        raise ValueError("Chưa tới lượt bạn")
    if not s["table"]:
        raise ValueError("Bạn được đi đầu, hãy đánh một bộ")
    s["passed"].append(i)
    s.update(time=time.time(), note=s["players"][i] + " bỏ lượt")
    _advance(s, i)

def auto(s):
    """Đánh thay người đang tới lượt (máy, người đã rời, hoặc hết giờ)."""
    i, hand = s["turn"], s["hands"][s["turn"]]
    if s["table"]:
        can = options(hand, combo(s["table"]))
        if can and (can[0][0] // 4 != TWO or len(hand) <= 6):      # giữ quân hai khi còn nhiều bài
            return play(s, i, can[0])
        return skip(s, i)
    low = min(hand) if s["must"] is None else s["must"]
    play(s, i, max((x for x in options(hand) if low in x and combo(x)[0] != "tu"), key=len))

def tick(s, present):
    """Tự đi một nước nếu tới lượt máy, người đã rời phòng, hoặc quá giờ. Trả về True nếu bàn thay đổi."""
    if s["over"]:
        return False
    name, waited = s["players"][s["turn"]], time.time() - s["time"]
    if waited < (BOT_SECONDS if name.startswith(BOT) or name not in present else TURN_SECONDS):
        return False
    if name in present and s["table"]:
        skip(s, s["turn"])                 # hết giờ: bỏ lượt chứ không đánh thay
    else:
        auto(s)
    return True

def view(s, name):
    """Những gì `name` được thấy: bài của mình và SỐ LÁ của người khác."""
    i = s["players"].index(name) if name in s["players"] else -1
    return {"players": [{"name": p, "count": len(h), "passed": q in s["passed"], "score": s["scores"][p],
                         "place": s["order"].index(q) + 1 if q in s["order"] else 0} for q, (p, h) in enumerate(zip(s["players"], s["hands"]))],
            "hand": s["hands"][i] if i >= 0 else [], "turn": s["players"][s["turn"]], "table": s["table"], "note": s["note"], "over": s["over"],
            "by": s["players"][s["last"]] if s["last"] is not None else "", "left": max(0, round(TURN_SECONDS - (time.time() - s["time"])))}
