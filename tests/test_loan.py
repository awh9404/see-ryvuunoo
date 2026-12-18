import sys
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import dataset  # noqa: E402
import sources  # noqa: E402


def row(region, ym, v):
    return {"ITEM_NAME2": region, "TIME": ym, "DATA_VALUE": v}


class LoanTest(unittest.TestCase):
    def reply(self, rows):
        return mock.patch.object(sources, "_get_json", return_value={"StatisticSearch": {"list_total_count": len(rows), "row": rows}})

    def test_regions_and_yoy(self):
        rows = [row("부산", "202609", "110"), row("부산", "202509", "100"), row("부산", "202508", "-"), row("광주", "202609", "90"),
                row("광주", "202509", "100"), row("전남광주", "202609", "5"), row("전국", "202609", "1,000")]
        with self.reply(rows):
            d = dataset.fetch_loans("k", date(2026, 12, 17))
        self.assertEqual(set(d), {"부산광역시", "광주광역시", "전국"})       # 전남광주 묶음은 뺀다
        self.assertEqual(d["부산광역시"], [("2025-09-01", 100.0), ("2026-09-01", 110.0)])
        cache = dataset.collect({}, None, today=date(2026, 12, 17))
        out = dataset.build({**cache, "hh_loan": d, "fetched_at": time.time()}, today=date(2026, 12, 17))["realestate"]["hh_loan"]["data"]
        m = (2026 - 1986) * 12 + 8
        self.assertEqual(out, {"부산광역시": [m, [10.0]], "광주광역시": [m, [-10.0]]})   # 1년 전 값이 없는 지역은 안 나옴

    def test_empty_is_error(self):   # 비어 있으면 실패로 쳐서 이전 값을 지킨다
        with self.reply([]), self.assertRaises(sources.SourceError):
            dataset.fetch_loans("k", date(2026, 12, 17))


if __name__ == "__main__":
    unittest.main()
