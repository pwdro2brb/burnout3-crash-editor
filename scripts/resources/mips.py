"""A small assembler for the code the editor adds to the game's executable (PS2, R5900, little endian).

It knows only the instructions those patches are written in (program_patch.py). One instruction or ``label:`` a line,
``#`` starts a comment; registers by name (``a0``, ``f2``); numbers as Python writes them, or names from ``symbols``
(``NAME``, ``NAME+4``). Delay slots are written out, as in the game's own listings.
"""
from __future__ import annotations

import re
import struct

REGISTERS = {name: number for number, name in enumerate(
    "zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra".split())}

_THREE = {"addu": 0x21, "subu": 0x23, "and": 0x24, "or": 0x25, "nor": 0x27, "slt": 0x2A, "sltu": 0x2B, "movn": 0x0B}
_SHIFT = {"sll": 0x00, "srl": 0x02, "dsll": 0x38, "dsll32": 0x3C}
_SHIFT_BY = {"dsllv": 0x14, "dsrlv": 0x16}
_NUMBER = {"addiu": 0x09, "slti": 0x0A, "andi": 0x0C, "ori": 0x0D}
_MEMORY = {"lb": 0x20, "lw": 0x23, "lbu": 0x24, "sb": 0x28, "sw": 0x2B, "ld": 0x37, "sd": 0x3F,
           "lq": 0x1E, "sq": 0x1F, "lwc1": 0x31}
_BRANCH_TWO = {"beq": 0x04, "bne": 0x05}
_BRANCH_ONE = {"blez": 0x06, "bgtz": 0x07}
_BRANCH_FLOAT = {"bc1f": 0x45000000, "bc1t": 0x45010000}
_FLOAT = {"add.s": 0x00, "sub.s": 0x01, "mul.s": 0x02, "div.s": 0x03, "max.s": 0x28, "min.s": 0x29}
_FLOAT_ONE = {"mov.s": (16, 0x06), "cvt.w.s": (16, 0x24), "cvt.s.w": (20, 0x20)}
_MOVE_FLOAT = {"mfc1": 0x00, "mtc1": 0x04}
_LINE = re.compile(r"(?:(\w+):)?\s*(?:([a-z][\w.]*)\s*(.*))?")


def _size(name: str) -> int:
    return 8 if name == "la" else 4


def assemble(text: str, origin: int, symbols: dict | None = None) -> tuple[bytes, dict]:
    """(the code of ``text`` placed at address ``origin``, the address of each label)."""
    lines, labels, address = [], {}, origin
    for number, line in enumerate(text.splitlines(), 1):
        match = _LINE.fullmatch(line.split("#")[0].strip())
        if not match:
            raise ValueError(f"Line {number} is not an instruction: {line.strip()}")
        label, name, operands = match.groups()
        if label:
            if label in labels:
                raise ValueError(f"Line {number} repeats the label {label}.")
            labels[label] = address
        if name:
            lines.append((number, address, name, [o.strip() for o in (operands or "").split(",")] if operands else []))
            address += _size(name)
    known = {**(symbols or {}), **labels}
    words = []
    for number, address, name, operands in lines:
        try:
            words += _encode(name, operands, address, known)
        except (KeyError, IndexError, ValueError) as error:
            raise ValueError(f"Line {number}, {name} {', '.join(operands)}: {error}") from error
    return struct.pack(f"<{len(words)}I", *words), labels


def _value(text: str, known: dict) -> int:
    total = 0
    for sign, part in re.findall(r"([+-]?)\s*(\w+)", text):
        total += (-1 if sign == "-" else 1) * (known[part] if part in known else int(part, 0))
    return total


def _half(value: int, signed: bool = True) -> int:
    low, high = (-0x8000, 0x7FFF) if signed else (0, 0xFFFF)
    if not low <= value <= high:
        raise ValueError(f"{value:#x} does not fit 16 bits")
    return value & 0xFFFF


def _jump(target: int, address: int) -> int:
    if target % 4 or target >> 28 != (address + 4) >> 28:
        raise ValueError(f"{target:#x} is out of reach")
    return (target >> 2) & 0x3FFFFFF


def _encode(name: str, operands: list, address: int, known: dict) -> list:
    reg = lambda index: REGISTERS[operands[index]]                                    # noqa: E731
    flt = lambda index: int(re.fullmatch(r"f([0-9]|[12][0-9]|3[01])", operands[index]).group(1))      # noqa: E731
    num = lambda index: _value(operands[index], known)                                # noqa: E731
    away = lambda index: _half((num(index) - address - 4) // 4)                       # noqa: E731
    if name == "nop":
        return [0]
    if name == "move":                                                                # daddu, as the game writes it
        return [reg(1) << 21 | reg(0) << 11 | 0x2D]
    if name == "li":
        return [0x09 << 26 | reg(0) << 16 | _half(num(1))]
    if name == "lui":
        return [0x0F << 26 | reg(0) << 16 | _half(num(1), signed=False)]
    if name == "la":
        value, register = num(1), reg(0)
        return [0x0F << 26 | register << 16 | ((value + 0x8000) >> 16) & 0xFFFF,
                0x09 << 26 | register << 21 | register << 16 | value & 0xFFFF]
    if name in _THREE:
        return [reg(1) << 21 | reg(2) << 16 | reg(0) << 11 | _THREE[name]]
    if name in _SHIFT:
        return [reg(1) << 16 | reg(0) << 11 | (num(2) & 31) << 6 | _SHIFT[name]]
    if name in _SHIFT_BY:
        return [reg(2) << 21 | reg(1) << 16 | reg(0) << 11 | _SHIFT_BY[name]]
    if name in _NUMBER:
        return [_NUMBER[name] << 26 | reg(1) << 21 | reg(0) << 16 | _half(num(2), signed=name not in ("andi", "ori"))]
    if name in _MEMORY:
        offset, base = re.fullmatch(r"(.*)\((\w+)\)", operands[1]).groups()
        register = flt(0) if name == "lwc1" else reg(0)
        return [_MEMORY[name] << 26 | REGISTERS[base] << 21 | register << 16 | _half(_value(offset, known))]
    if name == "b":
        return [0x04 << 26 | away(0)]
    if name in _BRANCH_TWO:
        return [_BRANCH_TWO[name] << 26 | reg(0) << 21 | reg(1) << 16 | away(2)]
    if name in ("beqz", "bnez"):
        return [(0x04 if name == "beqz" else 0x05) << 26 | reg(0) << 21 | away(1)]
    if name in _BRANCH_ONE:
        return [_BRANCH_ONE[name] << 26 | reg(0) << 21 | away(1)]
    if name in _BRANCH_FLOAT:
        return [_BRANCH_FLOAT[name] | away(0)]
    if name in ("j", "jal"):
        return [(0x02 if name == "j" else 0x03) << 26 | _jump(num(0), address)]
    if name == "jr":
        return [reg(0) << 21 | 0x08]
    if name == "jalr":
        return [reg(0) << 21 | REGISTERS["ra"] << 11 | 0x09]
    if name in _FLOAT:
        return [0x11 << 26 | 16 << 21 | flt(2) << 16 | flt(1) << 11 | flt(0) << 6 | _FLOAT[name]]
    if name in _FLOAT_ONE:
        kind, function = _FLOAT_ONE[name]
        return [0x11 << 26 | kind << 21 | flt(1) << 11 | flt(0) << 6 | function]
    if name == "c.lt.s":                                                              # the R5900's own number: 0x34
        return [0x11 << 26 | 16 << 21 | flt(1) << 16 | flt(0) << 11 | 0x34]
    if name in _MOVE_FLOAT:
        return [0x11 << 26 | _MOVE_FLOAT[name] << 21 | reg(0) << 16 | flt(1) << 11]
    raise ValueError("unknown instruction")
