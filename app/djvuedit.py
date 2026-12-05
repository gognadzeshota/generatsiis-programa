# -*- coding: utf-8 -*-
"""DjVu-ს გვერდების წაშლა, მობრუნება და გადალაგება — მთლიანად ადგილობრივად, ინტერნეტისა და გარე პროგრამების გარეშე.

რატომ ცალკე მოდული: djvu_rs-ს (რომლითაც პროგრამა DjVu-ს კითხულობს) გვერდის წაშლა არ შეუძლია, DjVuLibre-ის
პროგრამები (djvm) კი Windows-ზე დაყენებული არ არის. ამიტომ მრავალგვერდიან (bundled) DjVu ფაილს თავად ვაწყობთ:
ფაილი IFF კონტეინერია — FORM:DJVM, შიგნით DIRM (კომპონენტების სია) და კომპონენტები (FORM:DJVU — გვერდი,
FORM:DJVI — საერთო ლექსიკონი/ანოტაცია, FORM:THUM — მინიატიურები). წაშლილი გვერდის კომპონენტი ამოდის,
DIRM ხელახლა იწერება. DIRM-ის ნაწილი BZZ-ით არის შეკუმშული — BZZ (ZP-კოდერი + Burrows–Wheeler) აქ
გადმოტანილია DjVuLibre-დან (ZPCodec.cpp, BSByteStream.cpp, BSEncodeByteStream.cpp; GPL), ცვლილების გარეშე.
გვერდების გამოსახულებები (JB2/IW44) არ იცვლება — ხარისხი არ იკარგება."""
import os
import struct

_P = (
    0x8000, 0x8000, 0x8000, 0x6BBD, 0x6BBD, 0x5D45, 0x5D45, 0x51B9, 0x51B9, 0x4813, 0x4813, 0x3FD5, 0x3FD5, 0x38B1,
    0x38B1, 0x3275, 0x3275, 0x2CFD, 0x2CFD, 0x2825, 0x2825, 0x23AB, 0x23AB, 0x1F87, 0x1F87, 0x1BBB, 0x1BBB, 0x1845,
    0x1845, 0x1523, 0x1523, 0x1253, 0x1253, 0x0FCF, 0x0FCF, 0x0D95, 0x0D95, 0x0B9D, 0x0B9D, 0x09E3, 0x09E3, 0x0861,
    0x0861, 0x0711, 0x0711, 0x05F1, 0x05F1, 0x04F9, 0x04F9, 0x0425, 0x0425, 0x0371, 0x0371, 0x02D9, 0x02D9, 0x0259,
    0x0259, 0x01ED, 0x01ED, 0x0193, 0x0193, 0x0149, 0x0149, 0x010B, 0x010B, 0x00D5, 0x00D5, 0x00A5, 0x00A5, 0x007B,
    0x007B, 0x0057, 0x0057, 0x003B, 0x003B, 0x0023, 0x0023, 0x0013, 0x0013, 0x0007, 0x0007, 0x0001, 0x0001, 0x5695,
    0x24EE, 0x8000, 0x0D30, 0x481A, 0x0481, 0x3579, 0x017A, 0x24EF, 0x007B, 0x1978, 0x0028, 0x10CA, 0x000D, 0x0B5D,
    0x0034, 0x078A, 0x00A0, 0x050F, 0x0117, 0x0358, 0x01EA, 0x0234, 0x0144, 0x0173, 0x0234, 0x00F5, 0x0353, 0x00A1,
    0x05C5, 0x011A, 0x03CF, 0x01AA, 0x0285, 0x0286, 0x01AB, 0x03D3, 0x011A, 0x05C5, 0x00BA, 0x08AD, 0x007A, 0x0CCC,
    0x01EB, 0x1302, 0x02E6, 0x1B81, 0x045E, 0x24EF, 0x0690, 0x2865, 0x09DE, 0x3987, 0x0DC8, 0x2C99, 0x10CA, 0x3B5F,
    0x0B5D, 0x5695, 0x078A, 0x8000, 0x050F, 0x24EE, 0x0358, 0x0D30, 0x0234, 0x0481, 0x0173, 0x017A, 0x00F5, 0x007B,
    0x00A1, 0x0028, 0x011A, 0x000D, 0x01AA, 0x0034, 0x0286, 0x00A0, 0x03D3, 0x0117, 0x05C5, 0x01EA, 0x08AD, 0x0144,
    0x0CCC, 0x0234, 0x1302, 0x0353, 0x1B81, 0x05C5, 0x24EF, 0x03CF, 0x2B74, 0x0285, 0x201D, 0x01AB, 0x1715, 0x011A,
    0x0FB7, 0x00BA, 0x0A67, 0x01EB, 0x06E7, 0x02E6, 0x0496, 0x045E, 0x030D, 0x0690, 0x0206, 0x09DE, 0x0155, 0x0DC8,
    0x00E1, 0x2B74, 0x0094, 0x201D, 0x0188, 0x1715, 0x0252, 0x0FB7, 0x0383, 0x0A67, 0x0547, 0x06E7, 0x07E2, 0x0496,
    0x0BC0, 0x030D, 0x1178, 0x0206, 0x19DA, 0x0155, 0x24EF, 0x00E1, 0x320E, 0x0094, 0x432A, 0x0188, 0x447D, 0x0252,
    0x5ECE, 0x0383, 0x8000, 0x0547, 0x481A, 0x07E2, 0x3579, 0x0BC0, 0x24EF, 0x1178, 0x1978, 0x19DA, 0x2865, 0x24EF,
    0x3987, 0x320E, 0x2C99, 0x432A, 0x3B5F, 0x447D, 0x5695, 0x5ECE, 0x8000, 0x8000, 0x5695, 0x481A, 0x481A, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000)
_M = (
    0x0000, 0x0000, 0x0000, 0x10A5, 0x10A5, 0x1F28, 0x1F28, 0x2BD3, 0x2BD3, 0x36E3, 0x36E3, 0x408C, 0x408C, 0x48FD,
    0x48FD, 0x505D, 0x505D, 0x56D0, 0x56D0, 0x5C71, 0x5C71, 0x615B, 0x615B, 0x65A5, 0x65A5, 0x6962, 0x6962, 0x6CA2,
    0x6CA2, 0x6F74, 0x6F74, 0x71E6, 0x71E6, 0x7404, 0x7404, 0x75D6, 0x75D6, 0x7768, 0x7768, 0x78C2, 0x78C2, 0x79EA,
    0x79EA, 0x7AE7, 0x7AE7, 0x7BBE, 0x7BBE, 0x7C75, 0x7C75, 0x7D0F, 0x7D0F, 0x7D91, 0x7D91, 0x7DFE, 0x7DFE, 0x7E5A,
    0x7E5A, 0x7EA6, 0x7EA6, 0x7EE6, 0x7EE6, 0x7F1A, 0x7F1A, 0x7F45, 0x7F45, 0x7F6B, 0x7F6B, 0x7F8D, 0x7F8D, 0x7FAA,
    0x7FAA, 0x7FC3, 0x7FC3, 0x7FD7, 0x7FD7, 0x7FE7, 0x7FE7, 0x7FF2, 0x7FF2, 0x7FFA, 0x7FFA, 0x7FFF, 0x7FFF, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    0x0000, 0x0000, 0x0000, 0x0000)
_UP = (
    84, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31,
    32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59,
    60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 81, 82, 9, 86, 5,
    88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 82, 99, 76, 101, 70, 103, 66, 105, 106, 107, 66, 109, 60, 111, 56, 69,
    114, 65, 116, 61, 118, 57, 120, 53, 122, 49, 124, 43, 72, 39, 60, 33, 56, 29, 52, 23, 48, 23, 42, 137, 38, 21,
    140, 15, 142, 9, 144, 141, 146, 147, 148, 149, 150, 151, 152, 153, 154, 155, 70, 157, 66, 81, 62, 75, 58, 69,
    54, 65, 50, 167, 44, 65, 40, 59, 34, 55, 30, 175, 24, 177, 178, 179, 180, 181, 182, 183, 184, 69, 186, 59, 188,
    55, 190, 51, 192, 47, 194, 41, 196, 37, 198, 199, 72, 201, 62, 203, 58, 205, 54, 207, 50, 209, 46, 211, 40, 213,
    36, 215, 30, 217, 26, 219, 20, 71, 14, 61, 14, 57, 8, 53, 228, 49, 230, 45, 232, 39, 234, 35, 138, 29, 24, 25,
    240, 19, 22, 13, 16, 13, 10, 7, 244, 249, 10, 89, 230, 0, 0, 0, 0, 0)
_DN = (
    145, 4, 3, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27,
    28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55,
    56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 85, 226, 6,
    176, 143, 138, 141, 112, 135, 104, 133, 100, 129, 98, 127, 72, 125, 102, 123, 60, 121, 110, 119, 108, 117, 54,
    115, 48, 113, 134, 59, 132, 55, 130, 51, 128, 47, 126, 41, 62, 37, 66, 31, 54, 25, 50, 131, 46, 17, 40, 15, 136,
    7, 32, 139, 172, 9, 170, 85, 168, 248, 166, 247, 164, 197, 162, 95, 160, 173, 158, 165, 156, 161, 60, 159, 56,
    71, 52, 163, 48, 59, 42, 171, 38, 169, 32, 53, 26, 47, 174, 193, 18, 191, 222, 189, 218, 187, 216, 185, 214, 61,
    212, 53, 210, 49, 208, 45, 206, 39, 204, 195, 202, 31, 200, 243, 64, 239, 56, 237, 52, 235, 48, 233, 44, 231,
    38, 229, 34, 227, 28, 225, 22, 223, 16, 221, 220, 63, 8, 55, 224, 51, 2, 47, 87, 43, 246, 37, 244, 33, 238, 27,
    236, 21, 16, 15, 8, 241, 242, 7, 10, 245, 2, 1, 83, 250, 2, 143, 246, 0, 0, 0, 0, 0)


class DjvuError(Exception):
    """გასაგები ქართული შეტყობინებით."""


# ---------------------------------------------------------------- ZP-კოდერი (DjVuLibre-ის ZPCodec, DjVu-თავსებადი რეჟიმი)
class _ZPEncoder:
    def __init__(self):
        self.out = bytearray()
        self.a = 0
        self.scount = 0
        self.byte = 0
        self.delay = 25
        self.subend = 0
        self.buffer = 0xFFFFFF
        self.nrun = 0

    def _outbit(self, bit):
        if self.delay > 0:
            if self.delay < 0xFF:
                self.delay -= 1
        else:
            self.byte = ((self.byte << 1) | bit) & 0xFF
            self.scount += 1
            if self.scount == 8:
                self.out.append(self.byte)
                self.scount = 0
                self.byte = 0

    def _zemit(self, b):
        self.buffer = (self.buffer << 1) + b
        b = self.buffer >> 24
        self.buffer &= 0xFFFFFF
        if b == 1:
            self._outbit(1)
            while self.nrun > 0:
                self._outbit(0); self.nrun -= 1
            self.nrun = 0
        elif b == 0xFF:
            self._outbit(0)
            while self.nrun > 0:
                self._outbit(1); self.nrun -= 1
            self.nrun = 0
        elif b == 0:
            self.nrun += 1
        else:
            raise DjvuError("ZP: შიდა შეცდომა")

    def _mps(self, ctx, i, z):
        d = 0x6000 + ((z + self.a) >> 2)
        if z > d:
            z = d
        if ctx is not None and self.a >= _M[ctx[i]]:
            ctx[i] = _UP[ctx[i]]
        self.a = z
        if self.a >= 0x8000:
            self._zemit(1 - (self.subend >> 15))
            self.subend = (self.subend << 1) & 0xFFFF
            self.a = (self.a << 1) & 0xFFFF

    def _lps(self, ctx, i, z):
        d = 0x6000 + ((z + self.a) >> 2)
        if z > d:
            z = d
        if ctx is not None:
            ctx[i] = _DN[ctx[i]]
        z = 0x10000 - z
        self.subend += z
        self.a += z
        while self.a >= 0x8000:
            self._zemit(1 - (self.subend >> 15))
            self.subend = (self.subend << 1) & 0xFFFF
            self.a = (self.a << 1) & 0xFFFF

    def encode(self, bit, ctx, i):
        z = self.a + _P[ctx[i]]
        if bit != (ctx[i] & 1):
            self._lps(ctx, i, z)
        elif z >= 0x8000:
            self._mps(ctx, i, z)
        else:
            self.a = z

    def encode_raw(self, bit):
        """კონტექსტის გარეშე (pass-thru) — „simple“ ვარიანტი: ინტერვალის შებრუნების შემოწმება არ არის."""
        z = 0x8000 + (self.a >> 1)
        if bit:
            z = 0x10000 - z
            self.subend += z
            self.a += z
            while self.a >= 0x8000:
                self._zemit(1 - (self.subend >> 15))
                self.subend = (self.subend << 1) & 0xFFFF
                self.a = (self.a << 1) & 0xFFFF
        else:
            self.a = z
            if self.a >= 0x8000:
                self._zemit(1 - (self.subend >> 15))
                self.subend = (self.subend << 1) & 0xFFFF
                self.a = (self.a << 1) & 0xFFFF

    def flush(self):
        if self.subend > 0x8000:
            self.subend = 0x10000
        elif self.subend > 0:
            self.subend = 0x8000
        while self.buffer != 0xFFFFFF or self.subend:
            self._zemit(1 - (self.subend >> 15))
            self.subend = (self.subend << 1) & 0xFFFF
        self._outbit(1)
        while self.nrun > 0:
            self._outbit(0); self.nrun -= 1
        self.nrun = 0
        while self.scount > 0:
            self._outbit(1)
        self.delay = 0xFF
        return bytes(self.out)


def _ffz(x):
    """პირველი ნულოვანი ბიტის პოზიცია (16-ბიტიან რიცხვში, მარცხნიდან)."""
    x &= 0xFFFF
    n = 0
    while n < 16 and (x << n) & 0x8000:
        n += 1
    return n


class _ZPDecoder:
    def __init__(self, data):
        self.data, self.pos = data, 0
        self.a = 0
        self.code = (self._rd() << 8) | self._rd()
        self.delay = 25
        self.scount = 0
        self.buffer = 0
        self._preload()
        self.fence = 0x7FFF if self.code >= 0x8000 else self.code

    def _rd(self):
        if self.pos < len(self.data):
            b = self.data[self.pos]; self.pos += 1
            return b
        return 0xFF

    def _preload(self):
        while self.scount <= 24:
            if self.pos >= len(self.data):
                self.delay -= 1
                if self.delay < 1:
                    raise DjvuError("DjVu: მონაცემები დაზიანებულია (BZZ)")
            self.buffer = ((self.buffer << 8) | self._rd()) & 0xFFFFFFFF
            self.scount += 8

    def _sub(self, ctx, i, z, mps=None):
        bit = (ctx[i] & 1) if ctx is not None else mps
        if ctx is not None:
            d = 0x6000 + ((z + self.a) >> 2)
            if z > d:
                z = d
        if z > self.code:
            z = 0x10000 - z
            self.a += z
            self.code += z
            if ctx is not None:
                ctx[i] = _DN[ctx[i]]
            shift = _ffz(self.a)
            self.scount -= shift
            self.a = (self.a << shift) & 0xFFFF
            self.code = ((self.code << shift) & 0xFFFF) | ((self.buffer >> self.scount) & ((1 << shift) - 1))
            if self.scount < 16:
                self._preload()
            self.fence = 0x7FFF if self.code >= 0x8000 else self.code
            return bit ^ 1
        if ctx is not None and self.a >= _M[ctx[i]]:
            ctx[i] = _UP[ctx[i]]
        self.scount -= 1
        self.a = (z << 1) & 0xFFFF
        self.code = ((self.code << 1) & 0xFFFF) | ((self.buffer >> self.scount) & 1)
        if self.scount < 16:
            self._preload()
        self.fence = 0x7FFF if self.code >= 0x8000 else self.code
        return bit

    def decode(self, ctx, i):
        z = self.a + _P[ctx[i]]
        if z <= self.fence:
            self.a = z
            return ctx[i] & 1
        return self._sub(ctx, i, z)

    def decode_raw(self):
        return self._sub(None, 0, 0x8000 + (self.a >> 1), mps=0)


# ---------------------------------------------------------------- BZZ (Burrows–Wheeler + MTF + ZP)
_CTXIDS, _FREQMAX = 3, 4


def _rot(mtf, freq, st, mtfno, c, fshift, rmtf=None):
    fadd = st[0] + (st[0] >> fshift)
    if fadd > 0x10000000:
        fadd >>= 24
        for k in range(_FREQMAX):
            freq[k] >>= 24
    st[0] = fadd
    fc = fadd + (freq[mtfno] if mtfno < _FREQMAX else 0)
    k = mtfno
    while k >= _FREQMAX:
        mtf[k] = mtf[k - 1]
        if rmtf is not None:
            rmtf[mtf[k]] = k
        k -= 1
    while k > 0 and fc >= freq[k - 1]:
        mtf[k] = mtf[k - 1]
        freq[k] = freq[k - 1]
        if rmtf is not None:
            rmtf[mtf[k]] = k
        k -= 1
    mtf[k] = c
    freq[k] = fc
    if rmtf is not None:
        rmtf[c] = k


def _bwt(block):
    """block — მონაცემი, ბოლოს 0 (მარკერი). ბრუნავს (გადაწყობილი, მარკერის პოზიცია).
    სუფიქსები ჩვეულებრივად ილაგება (მარკერი ყველაზე პატარაა) — DIRM პატარაა, სიჩქარე არ არის საჭირო."""
    n = len(block)
    body = bytes(block[:-1])
    order = sorted(range(n), key=lambda j: body[j:])
    out = bytearray(n)
    marker = -1
    for i, j in enumerate(order):
        if j > 0:
            out[i] = block[j - 1]
        else:
            out[i] = 0
            marker = i
    return out, marker


def bzz_encode(data, blocksize=50 * 1024):
    zp = _ZPEncoder()

    def raw(bits, x):
        n, m = 1, 1 << bits
        while n < m:
            x = (x & (m - 1)) << 1
            b = x >> bits
            zp.encode_raw(b)
            n = (n << 1) | b

    def binary(ctx, base, bits, x):
        n, m = 1, 1 << bits
        while n < m:
            x = (x & (m - 1)) << 1
            b = x >> bits
            zp.encode(b, ctx, base - 1 + n)
            n = (n << 1) | b

    data = bytes(data)
    for off in range(0, len(data), blocksize - 1):
        chunk = data[off:off + blocksize - 1]
        block = bytearray(chunk) + b"\0"
        size = len(block)
        out, marker = _bwt(block)
        ctx = [0] * 300
        raw(24, size)
        if size < 100000:
            fshift = 0; zp.encode_raw(0)
        elif size < 1000000:
            fshift = 1; zp.encode_raw(1); zp.encode_raw(0)
        else:
            fshift = 2; zp.encode_raw(1); zp.encode_raw(1)
        mtf = list(range(256))
        rmtf = list(range(256))
        freq = [0] * _FREQMAX
        st = [4]
        mtfno = 3
        for i in range(size):
            c = out[i]
            ctxid = min(_CTXIDS - 1, mtfno)
            mtfno = 256 if i == marker else rmtf[c]
            cx = 0
            b = mtfno == 0
            zp.encode(b, ctx, cx + ctxid)
            if not b:
                cx += _CTXIDS
                b = mtfno == 1
                zp.encode(b, ctx, cx + ctxid)
                if not b:
                    cx += _CTXIDS
                    done = False
                    for bits in range(1, 8):              # < 4, < 8, … < 256
                        b = mtfno < (1 << (bits + 1))
                        zp.encode(b, ctx, cx)
                        if b:
                            binary(ctx, cx + 1, bits, mtfno - (1 << bits))
                            done = True
                            break
                        cx += 1 + ((1 << bits) - 1)
                    if not done:                          # მარკერი — MTF არ ბრუნავს
                        continue
            _rot(mtf, freq, st, mtfno, c, fshift, rmtf)
    raw(24, 0)
    return zp.flush()


def bzz_decode(data):
    zp = _ZPDecoder(data)
    res = bytearray()

    def raw(bits):
        n, m = 1, 1 << bits
        while n < m:
            n = (n << 1) | zp.decode_raw()
        return n - m

    def binary(ctx, base, bits):
        n, m = 1, 1 << bits
        while n < m:
            n = (n << 1) | zp.decode(ctx, base - 1 + n)
        return n - m

    while True:
        size = raw(24)
        if not size:
            break
        if size > 4096 * 1024:
            raise DjvuError("DjVu: მონაცემები დაზიანებულია (BZZ)")
        fshift = 0
        if zp.decode_raw():
            fshift += 1
            if zp.decode_raw():
                fshift += 1
        ctx = [0] * 300
        mtf = list(range(256))
        freq = [0] * _FREQMAX
        st = [4]
        mtfno = 3
        marker = -1
        blk = bytearray(size)
        for i in range(size):
            ctxid = min(_CTXIDS - 1, mtfno)
            cx = 0
            if zp.decode(ctx, cx + ctxid):
                mtfno = 0
            else:
                cx += _CTXIDS
                if zp.decode(ctx, cx + ctxid):
                    mtfno = 1
                else:
                    cx += _CTXIDS
                    mtfno = None
                    for bits in range(1, 8):
                        if zp.decode(ctx, cx):
                            mtfno = (1 << bits) + binary(ctx, cx + 1, bits)
                            break
                        cx += 1 + ((1 << bits) - 1)
                    if mtfno is None:                     # მარკერი
                        blk[i] = 0
                        marker = i
                        mtfno = 256
                        continue
            blk[i] = mtf[mtfno]
            _rot(mtf, freq, st, mtfno, blk[i], fshift)
        if marker < 1 or marker >= size:
            raise DjvuError("DjVu: მონაცემები დაზიანებულია (BZZ)")
        count = [0] * 256
        posn = [0] * size
        for i in range(size):
            if i == marker:
                continue
            c = blk[i]
            posn[i] = (c, count[c])
            count[c] += 1
        last = 1
        for i in range(256):
            count[i], last = last, last + count[i]
        out = bytearray(size - 1)
        i, last = 0, size - 1
        while last > 0:
            c, n = posn[i]
            last -= 1
            out[last] = c
            i = count[c] + n
        if i != marker:
            raise DjvuError("DjVu: მონაცემები დაზიანებულია (BZZ)")
        res += out
    return bytes(res)


# ---------------------------------------------------------------- IFF / DJVM
def _chunks(data, start, end):
    """IFF ქვე-ჩანაწერები: [(id, ofs, size)] — ofs სათაურის (4 ასო) პოზიციაა."""
    out = []
    p = start
    while p + 8 <= end:
        cid = data[p:p + 4].decode("latin-1")
        size = struct.unpack(">I", data[p + 4:p + 8])[0]
        out.append((cid, p, size))
        p += 8 + size + (size & 1)
    return out


def _parse(data):
    if data[:4] != b"AT&T" or data[4:8] != b"FORM":
        raise DjvuError("ფაილი DjVu არ არის ან დაზიანებულია")
    kind = data[12:16]
    if kind == b"DJVU":
        return None                                       # ერთგვერდიანი
    if kind != b"DJVM":
        raise DjvuError("ფაილი DjVu არ არის ან დაზიანებულია")
    total = struct.unpack(">I", data[8:12])[0]
    top = _chunks(data, 16, min(len(data), 12 + total))
    dirm = next((c for c in top if c[0] == "DIRM"), None)
    if dirm is None:
        raise DjvuError("DjVu-ს სარჩევი (DIRM) ვერ მოიძებნა")
    _, p, size = dirm
    d = data[p + 8:p + 8 + size]
    ver = d[0]
    if not ver & 0x80:
        raise DjvuError("ეს DjVu „არაპირდაპირი“ (indirect) ფორმისაა — გვერდები რამდენიმე ფაილშია და აქ ვერ შეიცვლება")
    n = struct.unpack(">H", d[1:3])[0]
    offs = list(struct.unpack(">%dI" % n, d[3:3 + 4 * n]))
    z = bzz_decode(d[3 + 4 * n:])
    sizes = [int.from_bytes(z[3 * i:3 * i + 3], "big") for i in range(n)]
    flags = list(z[3 * n:4 * n])
    rest = z[4 * n:].split(b"\0")
    files, k = [], 0
    for i in range(n):
        fid = rest[k]; k += 1
        name = title = None
        if flags[i] & 0x80:
            name = rest[k]; k += 1
        if flags[i] & 0x40:
            title = rest[k]; k += 1
        files.append({"ofs": offs[i], "size": sizes[i], "flags": flags[i], "id": fid, "name": name, "title": title})
    return {"ver": ver, "files": files, "top": top}


def page_count(data):
    info = _parse(data)
    if info is None:
        return 1
    return sum(1 for f in info["files"] if f["flags"] & 0x3F == 1)


# DjVu-ს INFO-ს „flags“ ბაიტის ქვედა 3 ბიტი — გვერდის მობრუნება (DjVuLibre, DjVuInfo.h): 1 — 0°, 5 — 90° საათის
# ისრის მიმართულებით, 2 — 180°, 6 — 270° (= 90° საწინააღმდეგოდ). სურათი არ იცვლება — მხოლოდ ეს ნიშანი,
# ამიტომ ხარისხი არ იკარგება და djvu_rs (რომლითაც პროგრამა კითხულობს) გვერდს უკვე მობრუნებულს ხატავს.
_ROT_CODE = {0: 1, 90: 5, 180: 2, 270: 6}
_CODE_ROT = {1: 0, 5: 90, 2: 180, 6: 270}


def _rotate_form(comp, deg):
    """FORM:DJVU კომპონენტი (სათაურით) → იგივე, INFO-ში deg გრადუსით (საათის ისრით) დამატებით მობრუნებული."""
    deg %= 360
    if not deg:
        return comp
    if comp[8:12] != b"DJVU":
        raise DjvuError("DjVu-ს გვერდი დაზიანებულია")
    size = struct.unpack(">I", comp[4:8])[0]
    out = bytearray(b"DJVU")
    found = False
    for cid, p, n in _chunks(comp, 12, 8 + size):
        body = bytes(comp[p + 8:p + 8 + n])
        if cid == "INFO" and not found:
            found = True
            if len(body) < 5:
                raise DjvuError("DjVu-ს გვერდის აღწერა (INFO) დაზიანებულია")
            # მოკლე (ძველი) INFO — ნაგულისხმევით ვავსებთ: ვერსია 0.24 (ბაიტი 4 უკვე არის), 300 dpi, გამა 2.2
            b = bytearray(body) + bytes(max(0, 10 - len(body)))
            if len(body) < 6:
                b[5] = 0
            if len(body) < 8:
                b[6:8] = (300).to_bytes(2, "little")
            if len(body) < 9:
                b[8] = 22
            cur = _CODE_ROT.get(b[9] & 7, 0) if len(body) >= 10 else 0
            b[9] = (b[9] & 0xF8 if len(body) >= 10 else 0) | _ROT_CODE[(cur + deg) % 360]
            body = bytes(b)
        out += cid.encode("latin-1") + struct.pack(">I", len(body)) + body + (b"\0" if len(body) & 1 else b"")
    if not found:
        raise DjvuError("DjVu-ს გვერდის აღწერა (INFO) ვერ მოიძებნა")
    return b"FORM" + struct.pack(">I", len(out)) + bytes(out)


def edit_pages(data, remove=(), rotate=None, order=None):
    """data — DjVu ფაილის ბაიტები; remove — წასაშლელი გვერდები (0-დან); rotate — {გვერდი: გრადუსი საათის ისრით}
    (90/180/270); order — გვერდების ახალი რიგი (ძველი ნომრების სია, წასაშლელებიანად). ბრუნავს ახალ ბაიტებს.
    გვერდის ნომრები ყველგან ძველი ფაილისაა."""
    data = bytes(data)
    remove = set(int(x) for x in remove)
    rotate = {int(k): int(v) % 360 for k, v in (rotate or {}).items() if int(v) % 360}
    info = _parse(data)
    if info is None:                                      # ერთგვერდიანი — FORM:DJVU მთლიანად
        if remove:
            raise DjvuError("დოკუმენტს ერთი გვერდი აქვს — წასაშლელი არაფერია")
        size = struct.unpack(">I", data[8:12])[0]
        return b"AT&T" + _rotate_form(data[4:12 + size], rotate.get(0, 0))
    keep, page = [], 0
    for f in info["files"]:
        t = f["flags"] & 0x3F
        if t == 1:                                        # გვერდი
            if page not in remove:
                keep.append((f, rotate.get(page, 0)))
            page += 1
        elif t == 2:                                      # მინიატიურები — გვერდებს აღარ შეესაბამება, ვშლით
            continue
        else:                                             # საერთო ლექსიკონი/ანოტაცია — რჩება
            keep.append((f, 0))
    if order is not None:
        total = sum(1 for f in info["files"] if f["flags"] & 0x3F == 1)
        order = [int(x) for x in order]
        if sorted(order) != list(range(total)):
            raise DjvuError("გვერდების ახალი რიგი არასწორია")
        left = [i for i in range(total) if i not in remove]          # keep-ის გვერდები ამ რიგითაა
        new = [i for i in order if i not in remove]
        if new != left:
            by_page = dict(zip(left, [k for k in keep if k[0]["flags"] & 0x3F == 1]))
            # საერთო ლექსიკონი/ანოტაცია წინ — გადალაგებული გვერდი მასზე მითითებას მის შემდეგ უნდა ხვდებოდეს
            keep = [k for k in keep if k[0]["flags"] & 0x3F != 1] + [by_page[i] for i in new]
    if not any(f["flags"] & 0x3F == 1 for f, _ in keep):
        raise DjvuError("ყველა გვერდის წაშლა შეუძლებელია — დოკუმენტში ერთი გვერდი მაინც უნდა დარჩეს")
    comps = []
    for f, deg in keep:
        p = f["ofs"]
        if data[p:p + 4] != b"FORM":
            raise DjvuError("DjVu-ს სარჩევი დაზიანებულია")
        size = struct.unpack(">I", data[p + 4:p + 8])[0]
        c = data[p:p + 8 + size]
        comps.append(_rotate_form(c, deg) if deg else c)
    keep = [f for f, _ in keep]
    # სარჩევის შეკუმშული ნაწილი (ზომები, ტიპები, სახელები) — ტიპები/სახელები უცვლელია; ზომა — ახალი
    # (მობრუნებისას მოკლე INFO შეიძლება გაიზარდოს)
    z = bytearray()
    for c in comps:
        z += len(c).to_bytes(3, "big")
    for f in keep:
        z.append(f["flags"])
    for f in keep:
        z += f["id"] + b"\0"
        if f["flags"] & 0x80:
            z += (f["name"] or b"") + b"\0"
        if f["flags"] & 0x40:
            z += (f["title"] or b"") + b"\0"
    packed = bzz_encode(bytes(z))
    n = len(keep)
    dirm_len = 3 + 4 * n + len(packed)
    pos = 16 + 8 + dirm_len + (dirm_len & 1)              # პირველი კომპონენტის ადგილი (NAVM — ამოღებულია)
    offs = []
    for c in comps:
        offs.append(pos)
        pos += len(c) + (len(c) & 1)
    dirm = bytes([info["ver"]]) + struct.pack(">H", n) + struct.pack(">%dI" % n, *offs) + packed
    body = bytearray(b"DJVM")
    body += b"DIRM" + struct.pack(">I", len(dirm)) + dirm + (b"\0" if len(dirm) & 1 else b"")
    for c in comps:
        body += c + (b"\0" if len(c) & 1 else b"")
    return b"AT&T" + b"FORM" + struct.pack(">I", len(body)) + bytes(body)


def delete_pages(data, remove):
    """data — DjVu ფაილის ბაიტები; remove — წასაშლელი გვერდების ნომრები (0-დან). ბრუნავს ახალ ბაიტებს."""
    data = bytes(data)
    if _parse(data) is None:
        raise DjvuError("დოკუმენტს ერთი გვერდი აქვს — წასაშლელი არაფერია")
    return edit_pages(data, remove)


def delete_pages_file(path, remove):
    """ფაილში გვერდების წაშლა: ახალი ფაილი ჯერ გვერდით იწერება და მხოლოდ შემდეგ ცვლის ძველს (ჩავარდნისას
    ძველი ხელუხლებელი რჩება)."""
    with open(path, "rb") as fh:
        data = fh.read()
    out = delete_pages(data, remove)
    tmp = path + ".tmp_generacia"
    with open(tmp, "wb") as fh:
        fh.write(out)
    os.replace(tmp, path)
