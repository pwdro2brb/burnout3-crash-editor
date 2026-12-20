"""Runs PS2 (R5900) code in Python, for the tests of the code the editor adds to the game's executable.

Only the instructions that code and the functions around it use. The upper halves of the 128-bit registers are not
kept, and numbers are rounded to 32 bits to the nearest (the PS2 cuts them off), so the last digit can differ.
"""
from __future__ import annotations

import struct

MASK64 = (1 << 64) - 1
RETURN = 0xDEAD0000           # the return address run() starts with


def signed(value: int, bits: int) -> int:
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


def single(value: float) -> float:
    return struct.unpack("<f", struct.pack("<f", value))[0]


class Cpu:
    """``stubs``: address -> function(cpu, a0, a1, a2) called instead of the code there; its result goes to v0."""

    def __init__(self, ram: bytearray, stubs: dict | None = None):
        self.ram, self.stubs = ram, dict(stubs or {})
        self.r, self.f, self.flag, self.steps = [0] * 32, [0] * 32, False, 0
        self.longest, self.writes = 0, None         # writes: a list to collect (pc, address, size) in, or None

    def u8(self, address): return self.ram[address]
    def u32(self, address): return struct.unpack_from("<I", self.ram, address)[0]
    def u64(self, address): return struct.unpack_from("<Q", self.ram, address)[0]
    def f32(self, address): return struct.unpack_from("<f", self.ram, address)[0]
    def put32(self, address, value): struct.pack_into("<I", self.ram, address, value & 0xFFFFFFFF)
    def putf(self, address, value): struct.pack_into("<f", self.ram, address, value)

    def call(self, pc: int, *arguments, gp: int = 0, sp: int = 0x1FFF000, limit: int = 5_000_000) -> int:
        """Runs the function at ``pc`` and returns v0 (signed, 32 bits)."""
        for index, value in enumerate(arguments):
            self.r[4 + index] = signed(value, 32) & MASK64
        self.r[28], self.r[29], self.r[31] = gp or self.r[28], sp, RETURN
        before, delayed = self.steps, None
        while pc != RETURN:
            self.steps += 1
            if self.steps - before > limit:
                raise RuntimeError(f"still running at {pc:#x}")
            if delayed is None and pc in self.stubs:
                self.r[2] = (self.stubs[pc](self, *(v & 0xFFFFFFFF for v in self.r[4:7])) or 0) & MASK64
                pc = self.r[31] & 0xFFFFFFFF
                continue
            target = self.step(self.u32(pc), pc)
            self.r[0] = 0
            if delayed is not None:
                if target is not None:
                    raise RuntimeError(f"a branch in the delay slot at {pc:#x}")
                pc, delayed = delayed, None
            else:
                delayed, pc = target, pc + 4
        self.longest = max(self.longest, self.steps - before)
        return signed(self.r[2], 32)

    def _store(self, pc, address, data):
        if self.writes is not None:
            self.writes.append((pc, address, len(data)))
        self.ram[address:address + len(data)] = data

    def _number(self, register): return struct.unpack("<f", struct.pack("<I", self.f[register]))[0]
    def _set_number(self, register, value): self.f[register] = struct.unpack("<I", struct.pack("<f", value))[0]

    def step(self, word: int, pc: int):
        """Runs one instruction; the address it branches to (after the next one), or None."""
        r, ram = self.r, self.ram
        op, rs, rt, rd = word >> 26, word >> 21 & 31, word >> 16 & 31, word >> 11 & 31
        shift, function, low = word >> 6 & 31, word & 63, word & 0xFFFF
        number = signed(low, 16)
        address = (r[rs] + number) & 0xFFFFFFFF
        away = pc + 4 + number * 4
        if word == 0:
            return None
        if op == 0:
            a, b = r[rs], r[rt]
            if function in (0x08, 0x09):
                if function == 0x09:
                    r[rd] = pc + 8
                return a & 0xFFFFFFFF
            if function in (0x0A, 0x0B):
                if (b == 0) == (function == 0x0A):
                    r[rd] = a
                return None
            result = {
                0x00: lambda: signed(b << shift, 32), 0x02: lambda: signed((b & 0xFFFFFFFF) >> shift, 32),
                0x03: lambda: signed(b, 32) >> shift, 0x14: lambda: b << (a & 63), 0x16: lambda: b >> (a & 63),
                0x18: lambda: signed(signed(a, 32) * signed(b, 32), 32),
                0x20: lambda: signed(a + b, 32), 0x21: lambda: signed(a + b, 32), 0x23: lambda: signed(a - b, 32),
                0x24: lambda: a & b, 0x25: lambda: a | b, 0x27: lambda: ~(a | b),
                0x2A: lambda: int(signed(a, 64) < signed(b, 64)), 0x2B: lambda: int(a < b), 0x2D: lambda: a + b,
                0x38: lambda: b << shift, 0x3A: lambda: b >> shift, 0x3C: lambda: b << (shift + 32),
                0x3E: lambda: b >> (shift + 32), 0x3F: lambda: signed(b, 64) >> (shift + 32),
            }[function]()
            r[rd] = result & MASK64
        elif op in (2, 3):
            if op == 3:
                r[31] = pc + 8
            return pc & 0xF0000000 | (word & 0x3FFFFFF) << 2
        elif op in (4, 5):
            return away if (r[rs] == r[rt]) == (op == 4) else None
        elif op in (6, 7):
            return away if (signed(r[rs], 64) <= 0) == (op == 6) else None
        elif op == 1:
            return away if (signed(r[rs], 64) < 0) == (rt == 0) else None             # bltz, bgez
        elif op in (8, 9): r[rt] = signed(r[rs] + number, 32) & MASK64
        elif op == 10: r[rt] = int(signed(r[rs], 64) < number)
        elif op == 11: r[rt] = int(r[rs] < number & MASK64)
        elif op == 12: r[rt] = r[rs] & low
        elif op == 13: r[rt] = r[rs] | low
        elif op == 15: r[rt] = signed(low << 16, 32) & MASK64
        elif op in (24, 25): r[rt] = (r[rs] + number) & MASK64
        elif op == 32: r[rt] = signed(ram[address], 8) & MASK64
        elif op == 33: r[rt] = signed(struct.unpack_from("<H", ram, address)[0], 16) & MASK64
        elif op == 35: r[rt] = signed(self.u32(address), 32) & MASK64
        elif op == 36: r[rt] = ram[address]
        elif op == 37: r[rt] = struct.unpack_from("<H", ram, address)[0]
        elif op == 55: r[rt] = self.u64(address)
        elif op == 30: r[rt] = self.u64(address & ~15)                                  # lq: its lower half
        elif op == 40: self._store(pc, address, bytes([r[rt] & 255]))
        elif op == 41: self._store(pc, address, struct.pack("<H", r[rt] & 0xFFFF))
        elif op == 43: self._store(pc, address, struct.pack("<I", r[rt] & 0xFFFFFFFF))
        elif op == 63: self._store(pc, address, struct.pack("<Q", r[rt]))
        elif op == 31: self._store(pc, address & ~15, struct.pack("<2Q", r[rt], 0))     # sq
        elif op == 49: self.f[rt] = self.u32(address)
        elif op == 57: self._store(pc, address, struct.pack("<I", self.f[rt]))
        elif op == 17: return self._float(word, rs, rt, rd, shift, function, away)
        else: raise NotImplementedError(f"instruction {word:#010x} at {pc:#x}")
        return None

    def _float(self, word, kind, rt, fs, fd, function, away):
        if kind == 0: self.r[rt] = signed(self.f[fs], 32) & MASK64
        elif kind == 4: self.f[fs] = self.r[rt] & 0xFFFFFFFF
        elif kind == 8: return away if self.flag == bool(rt & 1) else None
        elif kind == 20 and function == 0x20: self._set_number(fd, float(signed(self.f[fs], 32)))
        elif kind == 16 and function == 0x24: self.f[fd] = int(self._number(fs)) & 0xFFFFFFFF
        elif kind == 16 and function == 0x06: self.f[fd] = self.f[fs]
        elif kind == 16 and function in (0x32, 0x34, 0x36):
            a, b = self._number(fs), self._number(rt)
            self.flag = {0x32: a == b, 0x34: a < b, 0x36: a <= b}[function]
        elif kind == 16:
            a, b = self._number(fs), self._number(rt)
            self._set_number(fd, {0: lambda: a + b, 1: lambda: a - b, 2: lambda: a * b, 3: lambda: a / b,
                                  0x28: lambda: max(a, b), 0x29: lambda: min(a, b)}[function]())
        else: raise NotImplementedError(f"instruction {word:#010x}")
        return None
