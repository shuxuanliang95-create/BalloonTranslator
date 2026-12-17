"""Group adjacent OCR columns and find extra lettering room inside pale balloons."""

import re
import unicodedata

import cv2
import numpy as np

# Strong onomatopoeia can also be printed directly on an unframed white panel.
_SOUND = re.compile(
    r"(?:ドキ|ズキ|ワク|ゴゴ|ドド|ザワ|ギシ|ガタ|ズシ|ピシャ|バタ|パチン|パシ|バチ|"
    r"カシャ|ガシャ|ビリ|グシャ|メキ|ガチャ|カチャ|カチ|ポタ|"
    r"ドン|ドカ|ズド|バン|バキ|ガン|ダン|ドサ|ガサ|カサ|パチ|ピカ|ゴロ|"
    r"ゴク|ピク|ビク|クル|グル|フワ|ゾク|サラ|シャキ|キラ|キュ|ギュ|"
    r"グイ|グッ|グニ|シュ|ガッ|バッ|ズッ|サッ|ビシ|パタ|タタ|シン|ドス|"
    r"ドロ|ドガ|ドバ|ドッ|ブン|ガシ|カン|ガラ|ゴト|コト|コン|バシ|"
    r"ズバ|プル|ブル|ギャ|ガキ|バリ|ガツ|バサ|ピンポン|ザッ|パシャ|ズン)"
    r"[ァィゥェォャュョッンアオ]*"
)


def _sound_like(text):
    text = unicodedata.normalize("NFKC", text)
    word = re.sub(r"[\s!?…。、・~〜ー―♡♥♪☆★.]+", "", text)
    if not re.fullmatch(r"[ぁ-ゖァ-ヶ]{1,24}", word):
        return False
    kana = "".join(chr(ord(c) + 96) if "ぁ" <= c <= "ゖ" else c for c in word)
    # Keep short replies and names. A string of kana alone is not sufficient.
    if kana in {"ハイ", "エッ", "エエ", "アッ", "アア", "ウン", "イヤ", "ハッ", "ソウ", "オイ", "ウソ"}:
        return False
    return bool(
        _SOUND.fullmatch(kana)
        or re.fullmatch(r"([ァ-ヶ]{1,4})\1+", kana)
        or (len(kana) > 1 and kana.endswith("ッ") and word == kana)
        or (word == kana and re.search(r"[ー〜~]{2,}", text))
    )


def _inside_balloon(gray, box):
    """Look for a clear halo plus a surrounding outline, including on monochrome pages."""
    x, y, r, b = box
    height, width = gray.shape
    margin = max(3, min(14, round(min(r - x, b - y) * 0.28)))
    reach = max(20, int(min(width, height) * 0.14))
    sides = [
        gray[max(0, y - reach) : y, x:r][::-1],
        gray[b : b + reach, x:r],
        gray[y:b, max(0, x - reach) : x].T[::-1],
        gray[y:b, r : r + reach].T,
    ]
    light = dark = edges = 0
    for side in sides:
        if not side.size:
            continue
        halo = side[:margin]
        tone = np.median(halo)
        light += int(np.mean(halo >= 167) >= 0.68)
        dark += int(np.mean(halo <= 75) >= 0.72)
        contrast = np.abs(side.astype(np.int16) - tone) > 65
        edges += int(np.mean(contrast.any(axis=0)) >= 0.58)
    return (light >= 3 or dark >= 3) and edges >= 3


def dialogue_candidates(image, rows):
    """Skip likely unframed sound effects before OCR fragments are joined to dialogue."""
    gray = np.asarray(image.convert("L"))
    keep = []
    for row in rows:
        if row.get("locked") or row.get("zh") or row.get("kind") == "long":
            keep.append(row)
            continue
        text = str(row.get("text") or "").strip()
        l, t, r, b = row["box"]
        speck = (
            len(text) == 1
            and max(r - l, b - t) <= 0.013 * min(image.size)
            and min(r - l, b - t) < 10
            and text not in "!?！？…"
            and np.median(gray[t:b, l:r]) < 145
        )
        if not (speck or _sound_like(text)) or _inside_balloon(gray, row["box"]):
            keep.append(row)
    return keep


def _bounds(boxes):
    return [fn(b[axis] for b in boxes) for axis, fn in enumerate((min, min, max, max))]


def _members(row):
    return row.get("member_boxes") or [row["box"]]


def _vertical(row):
    members = _members(row)
    return sum(b - t >= 1.45 * (r - l) for l, t, r, b in members) > len(members) / 2


def _pitch(row):
    return float(np.median([min(r - l, b - t) for l, t, r, b in _members(row)]))


def _separate(gray, left, right):
    """A dark line through the gutter separates two balloons, even if their tops align."""
    l, t, r, b = left[2], max(left[1], right[1]), right[0], min(left[3], right[3])
    if r <= l:
        return False
    gap = gray[t:b, l:r]
    if not gap.size:
        return True
    return np.mean(gap >= 158) < 0.56 or np.max(np.mean(gap < 115, axis=0)) >= 0.55


def _same_balloon(gray, group, row):
    # Always compare with the nearest column. Limit drift relative to the first one.
    left, right = row["box"], group[-1]["box"]
    size = _pitch(row)
    prev = _pitch(group[-1])
    if min(size, prev) < 0.50 * max(size, prev):
        return False
    gap = right[0] - left[2]
    if not (-0.3 * min(size, prev) <= gap <= 0.82 * max(size, prev)):
        return False
    overlap = min(right[3], left[3]) - max(right[1], left[1])
    if overlap < 0.66 * min(left[3] - left[1], right[3] - right[1]):
        return False
    if abs(left[1] - group[0]["box"][1]) > max(7, 0.95 * max(size, prev)):
        return False
    if _separate(gray, left, right):
        return False
    l, t, r, b = _bounds([x["box"] for x in group] + [left])
    return (
        r - l <= gray.shape[1] * 0.27
        and b - t <= gray.shape[0] * 0.38
        and np.mean(gray[t:b, l:r] >= 165) >= 0.56
    )


def _expand(gray, box, step, obstacles):
    """Grow the typesetting rectangle, never the ink mask. Stop at outlines and nearby text."""
    l, t, r, b = box
    if step < 5 or np.mean(gray[t:b, l:r] >= 170) < 0.52:
        return list(box)
    h, w = gray.shape
    dx = int(min(w * 0.045, 1.35 * step))
    dy = int(min(h * 0.045, 1.65 * step))
    x0, y0 = max(0, l - dx - 3), max(0, t - dy - 3)
    x1, y1 = min(w, r + dx + 3), min(h, b + dy + 3)
    patch = gray[y0:y1, x0:x1]
    blocked = (patch < 168).astype(np.uint8)
    # Only the existing OCR rectangle is allowed to contain dark lettering.
    blocked[t - y0 : b - y0, l - x0 : r - x0] = 0
    for a, c, d, e in obstacles:
        if d > x0 and e > y0 and a < x1 and c < y1:
            blocked[max(0, c - y0) : e - y0, max(0, a - x0) : d - x0] = 1
    blocked = cv2.dilate(blocked, np.ones((5, 5), np.uint8))
    left, top, right, bottom = l - x0, t - y0, r - x0, b - y0

    # Test horizontal and vertical growth together, rather than taking a connected
    # component which might contain several joined lobes of a speech balloon.
    def room(strip):
        found = np.flatnonzero(strip)
        return int(found[0]) if len(found) else len(strip)

    up = min(dy, room(blocked[:top, left:right].any(axis=1)[::-1]))
    down = min(dy, room(blocked[bottom:, left:right].any(axis=1)))
    best_score = 0
    best = list(box)
    for f in (0, 0.25, 0.5, 0.75, 1):
        for g in (0, 0.25, 0.5, 0.75, 1):
            a, z = round(up * f), round(down * g)
            obstacles_x = blocked[top - a : bottom + z].any(axis=0)
            u = min(dx, room(obstacles_x[:left][::-1]))
            v = min(dx, room(obstacles_x[right:]))
            score = (r - l + u + v) * (b - t + a + z)
            if score > best_score:
                best_score = score
                best = [l - u, t - a, r + v, b + z]
    return best


def prepare_balloons(image, rows):
    """Automatic OCR only. Keep every original member for local erasure and re-OCR."""
    gray = np.asarray(image.convert("L"))
    clusters, fixed = [], []
    for row in sorted(rows, key=lambda item: -sum(item["box"][::2])):
        _, t, _, b = row["box"]
        text = row.get("text", "").strip()
        if (
            row.get("kind") == "long"
            or row.get("locked")
            or row.get("zh")
            or text.startswith("[OCR失败")
            or not text
        ):
            fixed.append(row)
            continue
        if not _vertical(row) or b - t > 0.38 * image.height:
            fixed.append(row)
            continue
        for group in reversed(clusters):
            if _same_balloon(gray, group, row):
                group.append(row)
                break
        else:
            clusters.append([row])

    merged = []
    for group in clusters:
        members = [list(b) for row in group for b in _members(row)]
        merged.append(
            dict(
                group[0],
                id=min(x["id"] for x in group),
                box=_bounds(members),
                text="".join(x["text"].strip() for x in group),
                member_boxes=members,
                kind="bubble",
            )
        )
    all_rows = fixed + merged
    for row in merged:
        obstacles = [x["box"] for x in all_rows if x is not row]
        row["box"] = _expand(gray, row["box"], _pitch(row), obstacles)
    return sorted(all_rows, key=lambda x: x["id"])
