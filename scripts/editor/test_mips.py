"""The assembler of the code added to the game's executable, against numbers worked out from the MIPS manuals."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.mips_runner import Cpu  # noqa: E402
from resources.mips import assemble  # noqa: E402

CODE = 0x1000


def words(text, origin=CODE, **symbols):
    code, _labels = assemble(text, origin, symbols)
    return [word for word, in struct.iter_unpack("<I", code)]


class AssemblerTests(unittest.TestCase):
    def test_instructions_have_the_numbers_of_the_manual(self):
        for text, expected in (
                ("nop", 0x00000000), ("jr ra", 0x03E00008), ("jalr t0", 0x0100F809), ("jal 0x1B41D0", 0x0C06D074),
                ("j 0x1B41D0", 0x0806D074), ("addiu sp, sp, -0x60", 0x27BDFFA0), ("move a2, zero", 0x0000302D),
                ("li a0, 0x2430", 0x24042430), ("lui a0, 0x56", 0x3C040056), ("ori t0, t1, 0xFFFF", 0x3528FFFF),
                ("addu t2, s1, s2", 0x02325021), ("sll t1, a2, 2", 0x00064880), ("dsllv t1, t1, t0", 0x01094814),
                ("dsll32 v1, v1, 0", 0x0003183C),
                ("lw t0, 4(s4)", 0x8E880004), ("lbu t1, 0(t0)", 0x91090000), ("sw zero, 0xC(s3)", 0xAE60000C),
                ("ld ra, 0x50(sp)", 0xDFBF0050), ("sd ra, 0x50(sp)", 0xFFBF0050), ("sq s0, 0(sp)", 0x7FB00000),
                ("lq s0, 0(sp)", 0x7BB00000), ("lwc1 f1, -4(gp)", 0xC781FFFC), ("mul.s f0, f0, f2", 0x46020002),
                ("c.lt.s f4, f3", 0x46032034), ("cvt.w.s f0, f0", 0x46000024), ("cvt.s.w f3, f3", 0x468018E0),
                ("mtc1 t0, f4", 0x44882000), ("mfc1 t4, f0", 0x440C0000)):
            with self.subTest(text):
                self.assertEqual([f"{word:08X}" for word in words(text)], [f"{expected:08X}"])

    def test_branches_count_from_the_delay_slot_both_ways(self):
        back, _slot, ahead, *_rest = words("again: bnez t0, again\n nop\n beq t0, t1, end\n nop\n nop\nend: jr ra")
        self.assertEqual((back & 0xFFFF, ahead & 0xFFFF), (0xFFFF, 2))

    def test_an_address_is_loaded_in_two_parts_that_add_up(self):
        for value in (0x64CE40, 0x645070, 0x7FFF, 0x8000, 0x18000):
            cpu = Cpu(bytearray(0x2000))
            cpu.ram[CODE:CODE + 16] = assemble("la v0, PLACE\n jr ra\n nop", CODE, {"PLACE": value})[0]
            self.assertEqual(cpu.call(CODE), value)

    def test_names_can_be_added_and_taken_away(self):
        code, labels = assemble("first: li a0, END+4\nsecond: li a1, END-START", CODE, {"START": 8, "END": 32})
        self.assertEqual(struct.unpack("<2I", code), (0x24040024, 0x24050018))
        self.assertEqual(labels, {"first": CODE, "second": CODE + 4})

    def test_mistakes_are_told_with_their_line(self):
        for text, message in (("nop\nfly t0", "Line 2, fly t0: unknown instruction"), ("li a0, 0x8000", "16 bits"),
                              ("a: nop\na: nop", "repeats the label a"), ("lw t0, 4(x9)", "Line 1, lw t0, 4"),
                              ("j 0x10000000", "out of reach"), ("b nowhere", "Line 1, b nowhere"), ("@", "Line 1 is not")):
            with self.subTest(text), self.assertRaisesRegex(ValueError, message):
                assemble(text, CODE)

    def test_a_loop_runs(self):
        cpu = Cpu(bytearray(0x2000))
        code = assemble("""
            move  v0, zero
        add:    addu  v0, v0, a0      # 5 + 4 + 3 + 2 + 1
            addiu a0, a0, -1
            bgtz  a0, add
            nop
            jr    ra
            nop""", CODE)[0]
        cpu.ram[CODE:CODE + len(code)] = code
        self.assertEqual((cpu.call(CODE, 5), cpu.steps), (15, 1 + 5 * 4 + 2))


if __name__ == "__main__":
    unittest.main()
