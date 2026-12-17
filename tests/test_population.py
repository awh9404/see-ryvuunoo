import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import kosis  # noqa: E402


def row(code, name, v, prd="202611"):
    return {"C1": code, "C1_NM": name, "DT": str(v), "PRD_DE": prd}


class PopulationTest(unittest.TestCase):
    def test_paths(self):
        rows = [row("00", "전국", 51064455), row("43", "충청북도", 1602023),
                row("43110", "청주시", 861805), row("43111", "상당구", 192286),
                row("43740", "영동군", 43036), row("43745", "증평군", 36801),   # 증평군은 영동군 아래가 아님
                row("12", "전남광주통합특별시", 3151534), row("12110", "목포시", 210000), row("12210", "동구", 100000)]
        with mock.patch.object(kosis, "_get", return_value=rows):
            d = kosis.fetch_population("k")
        self.assertEqual(d["month"], "2026-11")
        self.assertEqual(d["data"], {
            "충청북도": 1602023, "충청북도/청주시": 861805, "충청북도/청주시/상당구": 192286,
            "충청북도/영동군": 43036, "충청북도/증평군": 36801,
            "전라남도/목포시": 210000, "광주광역시/동구": 100000,
            "전라남도": 210000, "광주광역시": 100000})   # 통합돼서 시·도 합계가 안 나오므로 시·군·구를 더한 값


if __name__ == "__main__":
    unittest.main()
