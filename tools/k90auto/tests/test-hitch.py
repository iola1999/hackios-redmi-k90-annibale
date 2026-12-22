#!/usr/bin/env python3
"""Check which hardware-latch intervals enter the gesture report."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))
import hitch


def trace(touches, latches):
    return '\n'.join([f'tl: p {typ} {finger} {x} 100 at {at}' for at, typ, finger, x in touches]
                     + [f'tl: l {n} at {at} frame {frame} source ctl_flush' for n, at, frame in latches])


class HitchTests(unittest.TestCase):
    def test_reversal_and_delayed_latch_count_but_stationary_hold_does_not(self):
        text = trace([(1000, 1, 0, 100), (20000, 2, 0, 120), (30000, 2, 0, 100),
                      (150000, 2, 0, 100), (300000, 3, 0, 100)],
                     [(7, 10000, 100), (8, 110000, 112), (9, 210000, 124), (10, 310000, 136)])
        _, rows, _ = hitch.analyze(text)
        self.assertEqual([(r['n'], r['beats'], r['P']) for r in rows], [(8, 12, None)])
        _, rows, _ = hitch.analyze(text, moving=False)
        self.assertEqual([r['n'] for r in rows], [8, 9])

    def test_contact_identity_and_down_order(self):
        text = trace([(1000, 1, 0, 100), (5000, 1, 1, 200), (12000, 2, 1, 220),
                      (50000, 3, 1, 220), (70000, 3, 0, 100)],
                     [(20, 10000, 80), (21, 18333, 81)])
        periods, rows, _ = hitch.analyze(text)
        self.assertEqual([p[0] for p in periods], [1000, 5000])
        self.assertEqual([(r['period'], r['beats']) for r in rows], [(1, 1)])
        _, rows, _ = hitch.analyze(text, moving=False)
        self.assertEqual(len(rows), 1)

    def test_first_latch_needs_swap_after_down_and_missing_latch_is_not_bridged(self):
        text = trace([(1000, 1, 0, 100), (12000, 2, 0, 110), (40000, 3, 0, 110)],
                     [(12, 10000, 50), (14, 35000, 53)])
        text += '\ntl: s 12 38 5 backboardd at 900\ntl: s 14 38 5 backboardd at 33000'
        _, rows, first = hitch.analyze(text)
        self.assertEqual(rows, [])
        self.assertEqual(first, {0: 34000})

    def test_before_begin_is_clipped_to_latches_and_rejects_ambiguous_begins(self):
        text = trace([(1000, 1, 0, 10), (40000, 2, 0, 20), (140000, 3, 0, 20)],
                     [(1, 20000, 100), (2, 120000, 112)])
        text += ('\ntl: v 1 ready 10000 shown 12000 done 15000'
                 '\ntl: b 2 38 1 backboardd at 105000\ntl: s 2 38 1 backboardd at 110000')
        self.assertEqual(hitch.analyze(text)[1][0]['before_begin_us'], 85000)
        self.assertNotIn('before_begin_us', hitch.analyze(text + '\ntl: b 2 38 1 backboardd at 103000')[1][0])

    def test_wrap_does_not_discard_display_timing(self):
        text = trace([(1000, 1, 0, 100), (12000, 2, 0, 110), (40000, 3, 0, 110)],
                     [(20, 10000, 0xffffffff), (21, 18333, 0), (22, 26667, 0)])
        _, rows, _ = hitch.analyze(text)
        self.assertEqual([(r['n'], r['beats']) for r in rows], [(21, 1)])

    def test_forward_counter_jump_is_rejected_but_long_gap_is_kept(self):
        text = trace([(1000, 1, 0, 100), (12000, 2, 0, 110), (13000000, 2, 0, 120),
                      (14000000, 3, 0, 120)],
                     [(10, 10000, 100), (11, 12010000, 1540),
                      (12, 13010000, 1000000)])
        _, rows, _ = hitch.analyze(text)
        self.assertEqual([(r['n'], r['beats']) for r in rows], [(11, 1440)])

    def test_frame_info_decides_the_refresh_when_the_counter_was_read_either_side_of_its_step(self):
        text = trace([(1000, 1, 0, 100), (20000, 2, 0, 110), (28000, 2, 0, 120), (37000, 2, 0, 130),
                      (45000, 2, 0, 140), (70000, 3, 0, 140)],
                     [(1, 15500, 10), (2, 22900, 10), (3, 32500, 12), (4, 48500, 14), (5, 48600, 14)])
        self.assertEqual([(r['n'], r['beats']) for r in hitch.analyze(text)[1]], [(3, 2), (4, 2)])
        for n, taken in ((1, 14000), (2, 22294), (3, 30589), (4, 47177), (5, 47177), (6, 55472)):
            text += (f'\ntl: fi {n} taken {taken} shown {taken - 2500} requested {taken} pulse {taken}'
                     f' period 8294400 at {taken + 100}')
        _, rows, _ = hitch.analyze(text)
        self.assertEqual([(r['n'], r['beats'], r['t'] - r['t0']) for r in rows],
                         [(2, 1, 8294), (3, 1, 8295), (4, 2, 16588)])

    def test_source_spans_join_by_swap_and_keep_unattributed_latches(self):
        text = trace([(96000, 1, 0, 0), (110000, 2, 0, 1), (132000, 2, 0, 2),
                      (157000, 2, 0, 3), (190000, 3, 0, 4)],
                     [(1, 100000, 100), (2, 125000, 103), (3, 150000, 106), (4, 175000, 109)])
        text += '\ntl: src 2 begin 103000 end 123000 layers 1\n'
        text += 'tl: v 2 ready 101000 shown 101000 done 124000\n'
        text += 'tl: v 3 ready 126000 shown 126000 done 149000\n'
        text += 'tl: v 4 ready 151000 shown 151000 done 174000\n'
        text += 'tl: src 2 begin 103000 end 123000 layers 1\n'
        text += 'tl: src 3 begin 129000 end 150000 layers 1\n'
        _, rows, _ = hitch.analyze(text)
        self.assertEqual([r['beats'] for r in rows], [3, 3, 3])
        self.assertEqual([r.get('source_span') for r in rows], [(2000, 20000, 1000, 1), None, None])
        text += 'tl: src 2 begin 104000 end 123000 layers 1\n'
        text += 'tl: src 4 begin 171000 end 173000 layers 1\n'
        _, rows, _ = hitch.analyze(text)
        self.assertEqual([r.get('source_span') for r in rows], [None, None, (20000, 2000, 1000, 1)])

    def test_conflicting_completion_keeps_the_latch_but_discards_timing(self):
        text = trace([(96000, 1, 0, 0), (110000, 2, 0, 1), (140000, 3, 0, 2)],
                     [(1, 100000, 100), (2, 125000, 103)])
        complete = '\ntl: v 2 ready 101000 shown 102000 done 124000\n'
        base = '\ntl: src 2 begin 103000 end 123000 layers 1\n'
        split = base.rstrip() + ' dirty 5000 draw 10000 mode helper band 500\n'
        text += complete + complete + split
        _, rows, _ = hitch.analyze(text + base)
        self.assertEqual(rows[0]['row_split'], (5000, 10000, 5000, 'helper', 500))
        truncated = base.rstrip() + ' dirty 5000 draw\n'
        _, rows, _ = hitch.analyze(text + truncated)
        self.assertEqual(rows[0]['source_span'], (1000, 20000, 1000, 1))
        self.assertNotIn('row_split', rows[0])
        for extra in (complete.replace('102000', '102500'), base.replace('103000', '104000')):
            for candidate in (text + extra, extra + text):
                _, rows, _ = hitch.analyze(candidate)
                self.assertEqual([(r['n'], r['beats']) for r in rows], [(2, 3)])
                self.assertNotIn('source_span', rows[0])
                self.assertNotIn('row_split', rows[0])

    def test_row_split_distinguishes_unchanged_missing_and_invalid(self):
        shown = {i: (0, 1, 31) for i in range(1, 10)}
        src = 'tl: src {} begin 2 end 30 layers {}{}\n'
        helper = ' dirty 3 draw 20 mode helper band 2622'
        unchanged = ' dirty 10 draw 0 mode unchanged band 0'
        text = ''.join(src.format(i, mask, suffix) for i, mask, suffix in [
            (4, 1, ''), (1, 1, helper), (2, 1, unchanged), (1, 1, helper),
            (3, 1, ' dirty 10 draw 21 mode inline band 42'),
            (5, 1, helper), (5, 1, unchanged), (6, 3, helper),
            (7, 1, unchanged.replace('band 0', 'band 1')),
            (8, 1, ' dirty 2 draw 1 mode inline band 42'),
            (9, 1, ' dirty 0 draw 19 mode dpu band 2622')])
        spans, split = hitch.source_spans(text, shown)
        self.assertEqual(set(spans), set(shown))
        self.assertEqual(split, {1: (3, 20, 5, 'helper', 2622), 2: (10, 0, 18, 'unchanged', 0),
                                 8: (2, 1, 25, 'inline', 42), 9: (0, 19, 9, 'dpu', 2622)})

    def test_cli_includes_long_interval_in_rate_and_percentiles_at_60_hz(self):
        text = trace([(1000, 1, 0, 100), (12000, 2, 0, 110), (30000, 2, 0, 120), (160000, 3, 0, 120)],
                     [(30, 10000, 30), (31, 26667, 31), (32, 126667, 37)])
        text += ('\ntl: s 30 38 5 backboardd at 5000\ntl: s 31 38 5 backboardd at 22000'
                 '\ntl: v 30 ready 6000 shown 6500 done 7000'
                 '\ntl: v 31 ready 23000 shown 24000 done 25000\n'
                 'tl: src 31 begin 24200 end 24900 layers 1 dirty 100 draw 550 mode helper band 512\n')
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / 'run'
            run.mkdir()
            (run / 's000.log').write_text(text)
            result = subprocess.run([sys.executable, str(TOOLS / 'hitch.py'), str(run), '--hz', '60',
                                     '--labels', '1:scroll'], capture_output=True, text=True, check=True)
        self.assertIn('60 Hz', result.stdout)
        self.assertIn('17.1 fps', result.stdout)
        self.assertIn('p50/p95/p99/max 16.67/100.00/100.00/100.00 ms', result.stdout)
        self.assertIn('25/50/90 ms+ 1/1/1', result.stdout)
        self.assertIn('p50 9.00 ms (1/1 periods)', result.stdout)
        self.assertIn("{'phase records missing': 1}", result.stdout)
        self.assertIn('scroll ', result.stdout)
        self.assertIn('scroll: RGB rows 1/1', result.stdout)
        self.assertIn('helper: dirtyBand / row draw / other 0.100 / 0.550 / 0.050 ms; candidate band 512 rows', result.stdout)
        self.assertIn('scroll: RGB rows 0/1', result.stdout)


if __name__ == '__main__':
    unittest.main()
