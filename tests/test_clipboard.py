import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from veredito.clipboard import ClipboardWatcher, MAX_TRIES

class FakeClipboard:
    def __init__(self, text="senha antiga"):
        self.n, self.text, self.reads, self.locked = 1, text, 0, False
    def copy(self, text, bumps=1):
        self.text = text; self.n += bumps
    def read(self):
        self.reads += 1
        return None if self.locked else self.text

class Watcher(unittest.TestCase):
    def setUp(self):
        self.c = FakeClipboard(); self.w = ClipboardWatcher(self.c.read, lambda: self.c.n)
    def ticks(self, n=10):
        return [t for t in (self.w.check() for _ in range(n)) if t]
    def test_nothing_read_without_a_copy(self):
        self.assertEqual(self.ticks(100), []); self.assertEqual(self.c.reads, 0)
    def test_one_read_per_copy(self):
        self.c.copy("item", bumps=3)
        self.assertEqual(self.ticks(100), ["item"]); self.assertEqual(self.c.reads, 1)
    def test_same_item_again(self):
        self.c.copy("item"); self.ticks(); self.c.copy("item")
        self.assertEqual(self.ticks(), ["item"]); self.assertEqual(self.c.reads, 2)
    def test_copy_changing_between_checks(self):
        self.c.copy("a"); self.assertIsNone(self.w.check())
        self.c.copy("b"); self.assertEqual(self.ticks(), ["b"]); self.assertEqual(self.c.reads, 1)
    def test_locked_retries_then_gives_up(self):
        self.c.locked = True; self.c.copy("item")
        self.assertEqual(self.ticks(50), []); self.assertEqual(self.c.reads, MAX_TRIES)
        self.c.locked = False; self.c.copy("outro"); self.assertEqual(self.ticks(), ["outro"])
    def test_fallback_without_counter(self):
        w = ClipboardWatcher(self.c.read)
        self.assertIsNone(w.check()); self.c.copy("item")
        self.assertEqual(w.check(), "item"); self.assertIsNone(w.check())

if __name__ == "__main__":
    unittest.main()
