"""More than 64 crashed vehicles (experimental).

The game keeps one record of 9,264 bytes for each crashed vehicle (a cab and its trailer take two) and has 64 of
them. The function that turns a traffic vehicle into a crashed one (FUN_001b41d0) looks for a free record, does not
check that it found one, and writes the 65th vehicle over the numbers that follow the list: the game stops there.

``patch_crash_guard`` sends that search through the routine below. While a record is free it answers as the game
does. When all 64 are in use it takes away the wreck farthest from both the new vehicle and the players' cars, in the
steps the game itself uses to give a record back (FUN_001b7f30, FUN_001b4530), and the new vehicle takes its record.
Its money and the vehicle itself still count: the score keeps a pair of words nobody reads (one per player, cleared
when an event starts), and the functions that add up the money, count the vehicles and count down to the
Crashbreaker (FUN_003cd140, FUN_003ccbe0, FUN_003cc910) now take in what is there.

The routine lies over two functions of the network library (0x239BC8) that nothing in the game calls. PCSX2's CRC of
the executable is kept with a header word of its own, so this patch shares no byte with the track lookup's
(track_transfer.py) and the goals' text (goal_text.py).

ASSUMPTION A-0006, confirmed by the user's play test (20/12/2026, PCSX2): with the patch a level goes on past 64
crashed vehicles. In a hidden PCSX2 (19/12/2026) it did in Single Event, after Retry, in the World Tour and with two
players, up to 102 crashed; the same level failed at about 64 without it, three times out of three. It was not tried
on a real console, nor in Party Crash.
"""
from __future__ import annotations

import hashlib
import struct

from resources.mips import assemble
from resources.track_transfer import EXECUTABLE, _crc_word, _elf_offset

RECORDS = 64                  # crashed vehicles the game has records for
NEWEST = 8                    # of them, the newest ones that are never taken away
ROOM, ROOM_SIZE = 0x239BC8, 0x590            # the two unused functions the routine is written over
SEARCH = 0x1B421C             # the game's search for a free record, inside FUN_001b41d0
MONEY_END = 0x3CD374          # the last two instructions of the money's sum (FUN_003cd140)
COUNT_END = 0x3CCC48          # and of the vehicles' count (FUN_003ccbe0)
COUNTDOWN = 0x3CCA2C          # the subtraction in the vehicles left until the Crashbreaker (FUN_003cc910)
GUARD_CRC_WORD = 0xF4         # a word of the ELF's unused header bytes, next to the other two patches'

_WORLD = 0x55EF70             # the collision manager
_SYMBOLS = {
    "LIMIT": RECORDS, "NEWEST": NEWEST,
    "LIST": _WORLD + 0xE6100,          # the crashed vehicles, oldest first: pointers to their records
    "PLAYERS": 0x100, "COUNT": 0x10C,  # from the list: how many players' cars, how many crashed vehicles
    "PAIRS": 0x110, "PAIR_COUNT": 0x3110,    # bodies in contact in this step, 0x30 bytes a pair
    "PARTS": 0x3118,                   # which of the 64 loose parts are in use, a bit each
    "RECORD": 0x2430, "IN_USE": _WORLD + 0x32D00 + 0x210,    # a record's size; the first one's "in use"
    "BODIES": _WORLD + 0x70, "BODY_COUNT": _WORLD + 0x1CB70,  # everything that can collide, 0x30 bytes each
    "BODY_WRECK": 4, "BODY_PART": 7, "BODY_GONE": 8,         # kinds of body
    "AIMS": 0x55E948 + 0x278,          # for each crashed vehicle: a time, the wreck it drove into, three flags
    "MATRIX": 0x204, "DAMAGE": 0xCC4, "PARTNER": 0x2424, "IS_TRAILER": 0x2428, "PART_OF": 0x2B0,
    "SCORE": 0x64CE40, "SCORED": 0x4AF,      # the score and how many vehicles it lists
    "SHARED": 0x4F8,                   # whether two players share the money
    "KEPT": 0x460,                     # the unused pair of words: money * 256 + vehicles taken away
    "LEAST": -0x7B40, "FACTOR": -0x7B30,     # 0.1 and 1.69, the game's own numbers for damage to money
    "CAB_CALL": 0x1B4404, "TRAILER_CALL": 0x1B44B8,          # where FUN_001b41d0 goes on after a cab or a trailer
    "COUNTED": COUNTDOWN + 8,          # where the countdown goes on
}

# a2 goes out with the number of a free record. s4 is the new vehicle's body and stays as it is, with every other
# register the game keeps. Distances and the money use the same instructions as the game's own code.
_ROUTINE = """
guard:  addiu sp, sp, -0x60
        sq    s0, 0x00(sp)
        sq    s1, 0x10(sp)
        sq    s2, 0x20(sp)
        sq    s3, 0x30(sp)
        sq    s6, 0x40(sp)
        sd    ra, 0x50(sp)
        la    s2, LIST
search: la    t0, IN_USE
        move  a2, zero
look:   lbu   t1, 0(t0)
        beqz  t1, found
        addiu t0, t0, RECORD
        addiu a2, a2, 1
        slti  t1, a2, LIMIT
        bnez  t1, look
        nop

        # All are in use. Some wrecks must stay: t9 gets a bit for the place of each in the list.
        # First, those in contact with the new vehicle or with one of the newest wrecks (a cab, when
        # this is its trailer): the game goes on with that contact after this.
        move  t9, zero
        addiu a1, s2, PAIRS
        lw    a2, PAIR_COUNT(s2)
pair:   blez  a2, callers
        lw    a3, 0x24(a1)
        jal   touch
        lw    t8, 0x28(a1)
        lw    t8, 0x24(a1)
        jal   touch
        lw    a3, 0x28(a1)
        addiu a2, a2, -1
        b     pair
        addiu a1, a1, 0x30

        # Then, those the functions that led here still hold in s0-s7 (the wreck that blows up).
callers:
        addiu a1, sp, 0x60
frame:  li    a2, 8
saved:  lw    a0, 0(a1)
        jal   stay
        addiu a2, a2, -1
        bgtz  a2, saved
        addiu a1, a1, 0x10
        lw    t0, 0(a1)
        la    t1, CAB_CALL
        beq   t0, t1, frame
        addiu a1, a1, 0x10
        addiu t1, t1, TRAILER_CALL-CAB_CALL
        beq   t0, t1, frame
        nop

        # s1: the place of the wreck farthest from the new vehicle and from the players' cars.
        lui   t0, 0xBF80
        lw    a1, COUNT(s2)
        mtc1  t0, f4
        addiu a1, a1, -NEWEST
        move  a2, zero
        move  s1, zero
try:    slt   t0, a2, a1
        beqz  t0, chosen
        dsrlv t0, t9, a2
        andi  t0, t0, 1
        bnez  t0, next
        sll   t1, a2, 2
        addu  t1, t1, s2
        lw    t1, 0(t1)
        lw    a0, MATRIX(t1)
        jal   apart
        lw    t0, 4(s4)
        mov.s f3, f0
        la    t8, BODIES
        lw    a3, PLAYERS(s2)
player: blez  a3, nearest
        addiu a3, a3, -1
        jal   apart
        lw    t0, 4(t8)
        min.s f3, f3, f0
        b     player
        addiu t8, t8, 0x30
nearest:
        c.lt.s f4, f3
        bc1f  next
        nop
        mov.s f4, f3
        move  s1, a2
next:   b     try
        addiu a2, a2, 1

        # s0: its record. Nothing is coupled to it any more, and no wreck steers towards it.
chosen: sll   s1, s1, 2
        addu  t0, s1, s2
        lw    s0, 0(t0)
        la    t0, AIMS
        lw    t1, COUNT(s2)
        move  t2, s2
link:   blez  t1, bodies
        lw    t3, 0(t2)
        lw    t4, PARTNER(t3)
        bne   t4, s0, aim
        lw    t5, 4(t0)
        sw    zero, PARTNER(t3)
        sb    zero, IS_TRAILER(t3)
aim:    bne   t5, s0, linked
        addiu t1, t1, -1
        sw    zero, 4(t0)
linked: addiu t0, t0, 12
        b     link
        addiu t2, t2, 4

        # Its body and the parts that came off it stop colliding; the game drops them when the step ends.
bodies: la    t0, BODY_COUNT
        la    s3, BODIES
        lw    s6, 0(t0)
body:   blez  s6, score
        addiu s6, s6, -1
        lbu   t0, 0(s3)
        li    t1, BODY_WRECK
        beq   t0, t1, wreck
        lw    a0, 0xC(s3)
        li    t1, BODY_PART
        bne   t0, t1, skip
        nop
        lw    t0, PART_OF(a0)
        bne   t0, s0, skip
        lw    t0, 0(a0)
        lw    t0, 0x14(t0)
        jalr  t0
        nop
        lbu   t0, 2(s3)
        li    t1, 1
        ld    t2, PARTS(s2)
        dsllv t1, t1, t0
        nor   t1, t1, zero
        and   t2, t2, t1
        sd    t2, PARTS(s2)
        lw    a0, 0xC(s3)
        lw    t0, 0(a0)
        lw    t0, 0xC(t0)
        jalr  t0
        nop
        b     gone
        li    t0, BODY_GONE
wreck:  bne   a0, s0, skip
        li    t0, BODY_GONE
gone:   sb    t0, 0(s3)
        li    t0, 1
        sb    t0, 1(s3)
        sw    zero, 0xC(s3)
skip:   b     body
        addiu s3, s3, 0x30

        # t3: its place in the score. Its money, as the game works it out, goes to the kept words.
score:  la    t0, SCORE
        lbu   t1, SCORED(t0)
        move  t3, t0
        move  t2, t1
entry:  blez  t2, free
        lw    t4, 0x18(t3)
        beq   t4, s0, money
        addiu t2, t2, -1
        b     entry
        addiu t3, t3, 4
money:  lw    t4, DAMAGE(s0)
        lwc1  f1, LEAST(gp)
        lwc1  f0, 0x370(t4)
        lwc1  f2, FACTOR(gp)
        max.s f0, f0, f1
        lui   t4, 0x3F80
        mul.s f0, f0, f2
        mtc1  t4, f2
        lwc1  f3, 0x120(t3)
        min.s f0, f0, f2
        cvt.s.w f3, f3
        mul.s f0, f3, f0
        cvt.w.s f0, f0
        la    t5, 100000
        mfc1  t4, f0
        lbu   t7, SHARED(t0)
        slt   t6, t5, t4
        movn  t4, t5, t6
        lwc1  f2, 0x228(t3)
        lwc1  f3, 0x330(t3)
        jal   keep
        addiu a0, t0, KEPT
        lwc1  f2, 0x330(t3)
        lwc1  f3, 0x228(t3)
        jal   keep
        addiu a0, t0, KEPT+4
        # The last vehicle of the score takes its place there.
        addiu t1, t1, -1
        sb    t1, SCORED(t0)
        sll   t4, t1, 2
        addu  t4, t4, t0
        lw    t5, 0x18(t4)
        sw    t5, 0x18(t3)
        lw    t5, 0x120(t4)
        sw    t5, 0x120(t3)
        lw    t5, 0x228(t4)
        sw    t5, 0x228(t3)
        lw    t5, 0x330(t4)
        sw    t5, 0x330(t3)
        sw    zero, 0x228(t4)
        sw    zero, 0x330(t4)
        subu  t3, t3, t0
        srl   t3, t3, 2
        addu  t3, t3, t0
        addu  t1, t1, t0
        lbu   t5, 0x4B0(t1)
        sb    t5, 0x4B0(t3)

        # The record is free, and the list closes up over its place: the game finds the newest
        # vehicles by their place from its end.
free:   lw    t0, 0(s0)
        lw    t0, 0x14(t0)
        jalr  t0
        move  a0, s0
        lw    t1, COUNT(s2)
        addu  t2, s1, s2
        addiu t1, t1, -1
        sw    t1, COUNT(s2)
        sll   t1, t1, 2
        sll   t3, s1, 1
        la    t4, AIMS
        addu  t3, t3, s1
        addu  t3, t3, t4
close:  beq   s1, t1, search
        lw    t4, 4(t2)
        sw    t4, 0(t2)
        lw    t4, 12(t3)
        sw    t4, 0(t3)
        lw    t4, 16(t3)
        sw    t4, 4(t3)
        lw    t4, 20(t3)
        sw    t4, 8(t3)
        addiu s1, s1, 4
        addiu t2, t2, 4
        b     close
        addiu t3, t3, 12

found:  lq    s0, 0x00(sp)
        lq    s1, 0x10(sp)
        lq    s2, 0x20(sp)
        lq    s3, 0x30(sp)
        lq    s6, 0x40(sp)
        ld    ra, 0x50(sp)
        jr    ra
        addiu sp, sp, 0x60

        # Two bodies in contact: if a3 is the new vehicle or one of the newest wrecks, t8's wreck stays.
touch:  beq   a3, s4, other
        lw    t0, 0xC(a3)
        lw    t1, COUNT(s2)
        li    t2, NEWEST
        sll   t1, t1, 2
        addu  t1, t1, s2
newest: lw    t3, -4(t1)
        beq   t3, t0, other
        addiu t2, t2, -1
        bgtz  t2, newest
        addiu t1, t1, -4
        jr    ra
        nop
other:  lbu   t1, 0(t8)
        li    t2, BODY_PART
        bne   t1, t2, stay
        lw    a0, 0xC(t8)
        lw    a0, PART_OF(a0)
        # The wreck with record a0, if it is one, stays.
stay:   lw    t0, COUNT(s2)
        move  t1, s2
        li    t3, 1
place:  blez  t0, over
        lw    t2, 0(t1)
        beq   t2, a0, mark
        addiu t0, t0, -1
        dsll  t3, t3, 1
        b     place
        addiu t1, t1, 4
mark:   or    t9, t9, t3
over:   jr    ra
        nop

        # f0: the square of the distance between the bodies with matrices a0 and t0.
apart:  lwc1  f0, 0x30(a0)
        lwc1  f1, 0x30(t0)
        sub.s f0, f0, f1
        lwc1  f1, 0x34(a0)
        lwc1  f2, 0x34(t0)
        mul.s f0, f0, f0
        sub.s f1, f1, f2
        mul.s f1, f1, f1
        lwc1  f2, 0x38(a0)
        add.s f0, f0, f1
        lwc1  f1, 0x38(t0)
        sub.s f1, f1, f2
        mul.s f1, f1, f1
        jr    ra
        add.s f0, f0, f1

        # Adds a wreck to the kept word a0 of a player whose part of it is f2 and the other player's f3.
        # t4: its money; t7: whether they share it; f1: 0.1, the least part that counts.
keep:   beqz  t7, whole
        move  t6, t4
        c.lt.s f2, f1
        bc1t  whole
        move  t6, zero
        mtc1  t4, f5
        add.s f4, f2, f3
        cvt.s.w f5, f5
        div.s f4, f2, f4
        mul.s f5, f5, f4
        cvt.w.s f5, f5
        mfc1  t6, f5
whole:  mtc1  zero, f4
        sll   t6, t6, 8
        c.lt.s f4, f2
        bc1f  store
        lw    t5, 0(a0)
        addiu t6, t6, 1
store:  addu  t5, t5, t6
        jr    ra
        sw    t5, 0(a0)

        # The end of the money's sum: v0 so far, a0 the score, a1 the player.
total:  sll   v1, a1, 2
        addu  v1, v1, a0
        lw    v1, KEPT(v1)
        srl   v1, v1, 8
        jr    ra
        addu  v0, v0, v1

        # The end of the vehicles' count: v0 so far, a0 the score, 0x108 on for the second player.
number: la    v1, SCORE
        sltu  a1, v1, a0
        sll   a1, a1, 2
        addu  v1, v1, a1
        lbu   v1, KEPT(v1)
        jr    ra
        addu  v0, v0, v1

        # The countdown: a1 the vehicles it starts from, v0 those that count so far, s1 the score, s0 the player.
left:   sll   v1, s0, 2
        addu  v1, v1, s1
        lbu   v1, KEPT(v1)
        subu  v0, a1, v0
        j     COUNTED
        subu  v0, v0, v1
"""

# The places in the game's code that lead to the routine: address, the instructions there, the new ones.
_PLACES = (
    (SEARCH, "move a2, zero\n li a0, 0x2430\n b 0x1B424C\n sb v0, 0(a1)",
             "jal guard\n sb v0, 0(a1)\n b 0x1B4258\n nop"),
    (MONEY_END, "jr ra\n nop", "j total\n nop"),
    (COUNT_END, "jr ra\n nop", "j number\n nop"),
    (COUNTDOWN, "andi v0, a2, 0xff\n subu v0, a1, v0", "j left\n andi v0, a2, 0xff"),
)
ROOM_SHA256 = "b1a7a381dc5276b92dc40563a1e7dd787c75b9c9abc00fdd1884f779d3c65a54"     # the unused functions' original bytes


def guard_code(limit: int = RECORDS, newest: int = NEWEST) -> tuple[bytes, dict]:
    """(the routine's code, the address of each of its labels). Tests use it with fewer records."""
    if not 0 <= newest < limit <= RECORDS:
        raise ValueError("The newest wrecks must be fewer than the records.")
    return assemble(_ROUTINE, ROOM, {**_SYMBOLS, "LIMIT": limit, "NEWEST": newest})


def guard_changes(limit: int = RECORDS, newest: int = NEWEST) -> list:
    """(address, original code or None, new code) of every place the patch writes to."""
    code, labels = guard_code(limit, newest)
    if len(code) > ROOM_SIZE:
        raise ValueError("The routine does not fit the unused functions.")
    changes = [(ROOM, None, code + bytes(ROOM_SIZE - len(code)))]
    for address, before, after in _PLACES:
        changes.append((address, assemble(before, address)[0], assemble(after, address, labels)[0]))
    return changes


def _places(exe: bytes) -> list:
    """(file offset, original code or None, new code) of every place, in ``exe``."""
    return [(_elf_offset(exe, address, len(new)), old, new) for address, old, new in guard_changes()]


def has_crash_guard(exe: bytes) -> bool:
    """Whether ``exe`` already has the patch."""
    try:
        return all(exe[offset:offset + len(new)] == new for offset, _old, new in _places(exe))
    except (ValueError, struct.error):      # not the game's executable
        return False


def patch_crash_guard(exe: bytes, *, original_sha256: str | None = None) -> bytes:
    """``exe`` (SLUS_210.50) with the search for a free record led through the routine (unchanged when it
    already is) and its CRC kept. ASSUMPTION A-0006."""
    if has_crash_guard(exe):
        return exe
    places = _places(exe)
    current = [exe[offset:offset + len(new)] for offset, _old, new in places]
    room, *rest = current
    if (hashlib.sha256(room).hexdigest() != (original_sha256 or ROOM_SHA256)
            or rest != [old for _offset, old, _new in places[1:]]):
        raise ValueError("The executable is not the USA release the crash guard was made for.")
    if any(offset % 4 for offset, _old, _new in places):
        raise ValueError("The crash guard's places are not word-aligned in the executable.")
    word = _crc_word(exe, GUARD_CRC_WORD)
    patched, change = bytearray(exe), 0
    for (offset, _old, new), before in zip(places, current):
        patched[offset:offset + len(new)] = new
        for (a,), (b,) in zip(struct.iter_unpack("<I", before), struct.iter_unpack("<I", new)):
            change ^= a ^ b
    struct.pack_into("<I", patched, word, struct.unpack_from("<I", exe, word)[0] ^ change)
    return bytes(patched)


__all__ = ["EXECUTABLE", "GUARD_CRC_WORD", "NEWEST", "RECORDS", "guard_changes", "guard_code", "has_crash_guard",
           "patch_crash_guard"]
