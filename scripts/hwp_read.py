"""한글 파일(HWP5 .hwp, HWPX .hwpx)에서 글과 표를 읽는다(표는 행·열·병합 정보 포함).

read(path) → [('p', 글) | ('t', {(행,열): (글, 행병합, 열병합)}, 행수, 열수)]  (문서 순서)
grid(cells, 행수, 열수) → 병합 칸을 펼친 표, 병합 여부
칸 안에 든 표(안쪽 표)는 바깥 칸 글에 '[안쪽 표: …]'로 붙이고, 표로도 따로 내보낸다.
표 캡션은 표 바로 앞에 '[표 캡션] …' 글로 내보낸다. 배포용 문서는 ViewText 를 풀어 읽는다.
olefile, cryptography 가 필요하다(pip install olefile cryptography).
"""
import struct, zlib, re, zipfile, olefile
CHAR1 = {0, 10, 13, 24, 25, 26, 27, 28, 29, 30, 31}

def para_text(data):
    out, i, n = [], 0, len(data) // 2
    while i < n:
        c = struct.unpack_from('<H', data, i * 2)[0]
        if c < 32:
            if c in CHAR1:
                if c in (10, 13): out.append('\n')
                i += 1
            else:
                i += 8
        else:
            out.append(chr(c) if not 0xD800 <= c <= 0xDFFF else ''); i += 1
    return ''.join(out).strip()

def records(buf):
    i = 0
    while i + 4 <= len(buf):
        h = struct.unpack_from('<I', buf, i)[0]; i += 4
        tag, level, size = h & 0x3FF, (h >> 10) & 0x3FF, h >> 20
        if size == 0xFFF:
            size = struct.unpack_from('<I', buf, i)[0]; i += 4
        yield tag, level, buf[i:i + size]; i += size

def undistribute(buf):
    """배포용 문서의 ViewText 구역을 푼다: 첫 레코드(256바이트)에서 열쇠를 꺼내 나머지를 AES-128(ECB)로 복호화."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    h = struct.unpack_from('<I', buf, 0)[0]
    size = h >> 20; start = 4
    if size == 0xFFF:
        size = struct.unpack_from('<I', buf, 4)[0]; start = 8
    data = bytearray(buf[start:start + 256])
    seed = struct.unpack_from('<I', data, 0)[0]
    state = seed
    def rand():
        nonlocal state
        state = (state * 214013 + 2531011) & 0xFFFFFFFF
        return (state >> 16) & 0x7FFF
    n = 0; key = 0
    for i in range(256):
        if n == 0:
            key = rand() & 0xFF; n = (rand() & 0xF) + 1
        if i >= 4: data[i] ^= key
        n -= 1
    off = 4 + (seed & 0xF)
    aes = bytes(data[off:off + 16])
    body = buf[start + size:]
    body = body[:len(body) // 16 * 16]
    d = Cipher(algorithms.AES(aes), modes.ECB()).decryptor()
    return d.update(body) + d.finalize()


def read_hwp(path):
    ole = olefile.OleFileIO(path)
    flags = struct.unpack_from('<I', ole.openstream('FileHeader').read(), 36)[0]
    dist = bool(flags & 4)          # 배포용 문서: 본문이 ViewText 에 암호화되어 있다
    secs = sorted((s for s in ole.listdir() if s[0] == ('ViewText' if dist else 'BodyText')), key=lambda s: int(re.sub(r'\D', '', s[1])))
    items = []
    for s in secs:
        buf = ole.openstream(s).read()
        if dist: buf = undistribute(buf)
        if flags & 1: buf = zlib.decompress(buf, -15)
        stack = []          # 열린 표: dict(level, cells, cur, rows, cols)
        def close(t):
            parent = stack[-1] if stack else None
            if t['cap']: items.append(('p', '[표 캡션] ' + t['cap']))
            if parent and parent['cur'] not in (None, 'cap'):
                flat = ' / '.join(c[0] for _, c in sorted(t['cells'].items()) if c[0])
                parent['cells'][parent['cur']][0] += (' ' if parent['cells'][parent['cur']][0] else '') + '[안쪽 표: ' + flat + ']'
                items.append(('t', {k: tuple(v) for k, v in t['cells'].items()}, t['rows'], t['cols']))
            else:
                items.append(('t', {k: tuple(v) for k, v in t['cells'].items()}, t['rows'], t['cols']))
        for tag, level, data in records(buf):
            while stack and level <= stack[-1]['level']:
                close(stack.pop())
            if tag == 71 and data[:4] == b' lbt':
                stack.append(dict(level=level, cells={}, cur=None, rows=0, cols=0, seen=False, cap=''))
            elif tag == 77 and stack and level == stack[-1]['level'] + 1:
                stack[-1]['rows'], stack[-1]['cols'] = struct.unpack_from('<HH', data, 4); stack[-1]['seen'] = True
            elif tag == 72 and stack and level == stack[-1]['level'] + 1 and not stack[-1]['seen']:
                stack[-1]['cur'] = 'cap'        # 표 레코드보다 앞에 오는 목록은 칸이 아니라 표 캡션이다
            elif tag == 72 and stack and level == stack[-1]['level'] + 1 and len(data) >= 16:
                col, row, cs, rs = struct.unpack_from('<HHHH', data, 8)
                stack[-1]['cur'] = (row, col); stack[-1]['cells'][(row, col)] = ['', rs, cs]
            elif tag == 67:
                t = para_text(data)
                if not t: continue
                if stack and stack[-1]['cur'] == 'cap':
                    stack[-1]['cap'] += (' ' if stack[-1]['cap'] else '') + t
                elif stack and stack[-1]['cur'] is not None:
                    c = stack[-1]['cells'][stack[-1]['cur']]; c[0] += ('\n' if c[0] else '') + t
                else:
                    items.append(('p', t))
        while stack: close(stack.pop())
    return items

def read_hwpx(path):
    import xml.etree.ElementTree as ET
    z = zipfile.ZipFile(path); items = []
    names = sorted((n for n in z.namelist() if re.match(r'Contents/section\d+\.xml', n)), key=lambda n: int(re.sub(r'\D', '', n)))
    local = lambda e: e.tag.split('}')[-1]
    def txt(e):
        out = []
        def rec(x):
            for ch in x:
                if local(ch) == 't': out.append(''.join(ch.itertext()))
                elif local(ch) == 'p': rec(ch); out.append('\n')
                else: rec(ch)
        rec(e)
        return re.sub(r'\n+', '\n', ''.join(out)).strip()
    def walk(e, in_table):
        for ch in e:
            tag = local(ch)
            if tag == 'tbl':
                cells, tcs = {}, []
                for tr in ch:
                    if local(tr) != 'tr': continue
                    for tc in tr:
                        if local(tc) != 'tc': continue
                        addr = next(x for x in tc if local(x) == 'cellAddr'); span = next(x for x in tc if local(x) == 'cellSpan')
                        cells[(int(addr.get('rowAddr')), int(addr.get('colAddr')))] = (txt(tc), int(span.get('rowSpan')), int(span.get('colSpan')))
                        tcs.append(tc)
                items.append(('t', cells, int(ch.get('rowCnt')), int(ch.get('colCnt'))))
                for tc in tcs: walk(tc, True)      # 칸 안의 표(안쪽 표)도 따로 내보낸다
            elif tag == 'p' and not any(local(x) == 'tbl' for x in ch.iter()):
                if not in_table:
                    t = txt(ch)
                    if t: items.append(('p', t))
            elif tag == 't':
                t = ''.join(ch.itertext()).strip()
                if not in_table and t: items.append(('p', t))
            else:
                walk(ch, in_table)
    for n in names:
        walk(ET.fromstring(z.read(n)), False)
    return items

def grid(cells, rows, cols):
    """병합 칸을 펼친 표(리스트의 리스트)와 병합 여부."""
    R, C = rows, cols
    if not R or not C or R * C > 200000:
        return [[' / '.join(t for _, (t, _, _) in sorted(cells.items()))]], [[False]]
    cells = {k: v for k, v in cells.items() if k[0] < R and k[1] < C}
    g = [[None] * C for _ in range(R)]; merged = [[False] * C for _ in range(R)]
    for (r, c), (t, rs, cs) in cells.items():
        for i in range(r, min(r + rs, R)):
            for j in range(c, min(c + cs, C)):
                g[i][j] = re.sub(r'\s+', ' ', t); merged[i][j] = (rs > 1 or cs > 1)
    return g, merged

def read(path):
    return read_hwpx(path) if str(path).endswith('.hwpx') else read_hwp(path)
