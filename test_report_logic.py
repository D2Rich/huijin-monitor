"""Offline regression checks for historical-baseline labels and expiry-day signals.
Run: python -m unittest test_report_logic.py
Uses representative archived report values and deterministic market-data fixtures.
"""
import datetime
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import huijin_monitor as m


class ReportBuffer(io.StringIO):
    def reconfigure(self, **kwargs):
        pass


def report(day, prev, rising=False, changes=(2810, 5475), sizes=None, missing=False, cap_exceeds=False):
    d = datetime.date.fromisoformat(day)
    p = datetime.date.fromisoformat(prev)
    prevs = [prev]
    while len(prevs) < 4:
        p -= datetime.timedelta(days=1)
        if p.weekday() < 5:
            prevs.append(str(p))
    # Approximate Dec 30 archived report shares in 万份; changes as printed.
    rows = {"510300": (6824000, 9090), "510050": (2721000, 21060),
            "510500": (1437000, 1880), "512100": (3129000, -1400),
            "588080": (8511000, -5100), "510230": (59000, 2000),
            "159915": (6869000, 41100), "159919": (2143000, 11970),
            "159922": (977000, -11700), "159845": (479000, 29400)}
    if sizes:
        rows.update(sizes)
    if cap_exceeds:
        rows["510300"] = (m.ETF["510300"][2] * 1.1, 9090)
    cur = {c: v for c, (v, delta) in rows.items()}
    prior = {c: v-delta for c, (v, delta) in rows.items()}
    snaps = {day: cur, prev: prior}
    ds, dl = changes
    def futures(date, prod):
        if missing and date == day:
            return None
        return ({"中信期货": [10000, dl if prod == "IH" else 0, 20000, ds if prod == "IH" else 0]}, ["fixture"])
    index = [(str(d-datetime.timedelta(days=i)), 3500.0) for i in range(29,0,-1)] + [(day, 3600.0 if rising else 3400.0)]
    with tempfile.TemporaryDirectory() as out:
        with patch.multiple(m, HERE=out, REPORTS=out,
                sse_shares=lambda date: cur if date == day else prior,
                prev_trading_days=lambda date,n: prevs[:n],
                index_daily=lambda: index,
                szse_snapshot_take=lambda date: snaps,
                szse_snapshot_load=lambda with_source: (snaps, {}),
                cffex=futures):
            with redirect_stdout(ReportBuffer()):
                m.main(day)
            result = Path(out, "latest.md").read_text(encoding="utf-8")
            assert result == Path(out, day+".md").read_text(encoding="utf-8")
            return result


NOV16 = {"510300": (4700000,137790), "510050": (1653000,32760),
         "510500": (907000,13440), "512100": (1720000,6200),
         "588080": (3646000,232200), "510230": (56000,-400),
         "159915": (4620000,100200), "159919": (1384000,27360),
         "159922": (349000,-1200), "159845": (296000,-21300)}


class ReportLogicTests(unittest.TestCase):
    def test_historical_baseline_warning(self):
        text = report("2026-12-30", "2026-12-29", changes=(19004,20590))
        self.assertIn("历史基准模型区间（非实际持仓）",text)
        self.assertIn("171.7%–217.6% ⚠️ 超历史基准",text)
        self.assertEqual(text.count("⚠️ 超历史基准"),3)
        self.assertIn("**76%**",text)
        self.assertIn("整体倍量（7 只）：**+23 倍**",text)
        self.assertIn("主信号来源：ETF 份额 → **无**；次信号：无",text)

    def test_expiry_week_secondary_masked(self):
        text = report("2026-11-16", "2026-11-13", sizes=NOV16)
        self.assertIn("ΔS +2810 / ΔL +5475",text)
        self.assertIn("主信号来源：ETF 份额 → **买入**；次信号：仅记录",text)
        self.assertIn("）：仅记录（到期周/到期次日）**",text)
        self.assertNotIn("次信号：看跌",text)

    def test_expiry_week_primary_masked_without_promoting_etf(self):
        text = report("2026-11-16", "2026-11-13", rising=True, changes=(5475,2810),
                      sizes=NOV16)
        self.assertIn("主信号来源：期货 → **仅记录（到期周/到期次日）**；次信号：买入",text)

    def test_expiry_next_session(self):
        text = report("2026-11-23", "2026-11-20",rising=True)
        self.assertIn("主信号来源：期货 → **仅记录",text)

    def test_normal_session_original_directions(self):
        bearish=report("2026-12-30","2026-12-29",rising=True)
        bullish=report("2026-12-30","2026-12-29",rising=True,changes=(5475,2810))
        self.assertIn("主信号来源：期货 → **看跌**",bearish)
        self.assertIn("主信号来源：期货 → **看涨**",bullish)

    def test_missing_futures_unchanged(self):
        text=report("2026-12-30","2026-12-29",rising=True,missing=True)
        self.assertIn("主信号来源：期货 → **无数据**",text)

    def test_cap_over_baseline_flag_not_clipped(self):
        text=report("2026-12-30","2026-12-29",cap_exceeds=True)
        self.assertIn("**110%** ⚠️ 超历史基准",text)


if __name__=="__main__":
    unittest.main()
