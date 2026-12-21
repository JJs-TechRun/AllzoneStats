#!/usr/bin/env python3
"""Decode captured 1-bit scorebug crops (gzip+base64 chunks in tool-result files) and read the
period label + game clock with tesseract. Writes ocr_raw.json entry {gid: {segs: [[p, clock, vFirst, vLast, n], ...]}}.

Usage: ocr_bits.py GID OUTDIR FILE...
"""
import json, re, base64, gzip, struct, sys, os, subprocess
import numpy as np, cv2

CW, CH = 165, 17
NB = (CW * CH + 7) // 8
RS = 10 + NB
SC = 3          # upscale for tesseract
GAP = 14        # blank rows between tiles (in upscaled px)
BATCH = 160


def load(files):
    """Records from capture chunks. Each tag (e.g. 'r') is one capture; chunks <<Ctag_i>>...<<Etag_i>>.
    Newer captures start with b'PW1' + uint16 width + uint16 height; older ones are 165x17."""
    txt = ''
    for f in files:
        raw = open(f).read()
        try:
            txt += ''.join(x.get('text', '') for x in json.loads(raw))
        except Exception:
            txt += raw
    groups = {}
    for m in re.finditer(r'<<C(\w+)_(\d+)>>([A-Za-z0-9+/=]*)<<E\1_\2>>', txt):
        groups.setdefault(m.group(1), {})[int(m.group(2))] = m.group(3)
    recs = []
    for g, parts in groups.items():
        raw = gzip.decompress(base64.b64decode(''.join(parts[k] for k in sorted(parts))))
        cw, ch, o = CW, CH, 0
        if raw[:3] == b'PW1':
            cw, ch = struct.unpack_from('<HH', raw, 3)
            o = 7
        nb = (cw * ch + 7) // 8
        rs = 10 + nb
        while o + rs <= len(raw):
            t0, t1, n = struct.unpack_from('<ffH', raw, o)
            bits = np.frombuffer(raw, np.uint8, nb, o + 10)
            img = np.unpackbits(bits, bitorder='little')[:cw * ch].reshape(ch, cw)
            recs.append((t0, t1, n, img))
            o += rs
        print('capture', g, 'chunks', sorted(parts), 'size', cw, 'x', ch, 'records so far', len(recs))
    recs.sort(key=lambda r: r[0])
    return recs


def tile(imgs):
    ch = max(im.shape[0] for im in imgs); cw = max(im.shape[1] for im in imgs)
    h = ch * SC
    H = len(imgs) * (h + GAP) + GAP
    W = cw * SC + 40
    can = np.full((H, W), 255, np.uint8)
    for i, im in enumerate(imgs):
        y = GAP + i * (h + GAP)
        big = cv2.resize((1 - im).astype(np.uint8) * 255, (im.shape[1] * SC, im.shape[0] * SC), interpolation=cv2.INTER_NEAREST)
        can[y:y + big.shape[0], 20:20 + big.shape[1]] = big
    return can, h


def ocr_batch(imgs, path):
    can, h = tile(imgs)
    cv2.imwrite(path, can)
    r = subprocess.run(['tesseract', path, '-', '--psm', '6', '-c',
                        'tessedit_char_whitelist=0123456789:.STNDRO', 'tsv'],
                       capture_output=True, text=True)
    lines = [''] * len(imgs)
    words = {}
    for row in r.stdout.splitlines()[1:]:
        f = row.split('\t')
        if len(f) < 12 or not f[11].strip():
            continue
        left, top, hh = int(f[6]), int(f[7]), int(f[9])
        cy = top + hh / 2
        i = int((cy - GAP) // (h + GAP))
        if 0 <= i < len(imgs):
            words.setdefault(i, []).append((left, f[11].strip()))
    for i, ws in words.items():
        lines[i] = ' '.join(w for _, w in sorted(ws))
    return lines


LBL = {'1ST': 1, '2ND': 2, '3RD': 3, 'OT': 4}


def parse(s):
    s2 = s.replace('O', '0') if False else s
    m = re.search(r'(1ST|2ND|3RD|0T|OT)', s)
    if not m:
        return None
    p = LBL.get(m.group(1).replace('0T', 'OT'))
    rest = s[m.end():].replace('O', '0').replace(' ', '')
    c = re.match(r'^[^0-9:]*?(\d{1,2}):(\d{2})(?!\d)', rest)
    if c:
        mm, ss = int(c.group(1)), int(c.group(2))
        if ss < 60 and mm <= 20:
            return p, mm * 60 + ss
    c = re.match(r'^[^0-9:]*?:?(\d{1,2})\.(\d)(?!\d)', rest)
    if c:
        return p, int(c.group(1)) + int(c.group(2)) / 10
    c = re.match(r'^[^0-9]*?:(\d{2})(?!\d)', rest)
    if c:
        return p, int(c.group(1))
    return None


if __name__ == '__main__':
    # ocr_bits.py OUTDIR FILE...  ->  OUTDIR/rows.json  [[t0, t1, n, text, parsed], ...]
    outdir, files = sys.argv[1], sys.argv[2:]
    os.makedirs(outdir, exist_ok=True)
    recs = load(files)
    if not recs:
        sys.exit('no capture records found')
    print('records', len(recs), 'span', round(recs[0][0], 1), round(recs[-1][1], 1))
    texts = []
    for b in range(0, len(recs), BATCH):
        texts += ocr_batch([r[3] for r in recs[b:b + BATCH]], os.path.join(outdir, f'tile{b // BATCH:03d}.png'))
    rows = [[round(t0, 2), round(t1, 2), n, s, None] for (t0, t1, n, _), s in zip(recs, texts)]
    json.dump(rows, open(os.path.join(outdir, 'rows.json'), 'w'))
    print('read text on', sum(1 for r in rows if r[3]), 'of', len(rows))
