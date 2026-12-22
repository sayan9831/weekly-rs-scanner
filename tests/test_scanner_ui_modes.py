import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


class ScannerUiModeTests(unittest.TestCase):
    def test_scanner_modes_and_timeframes_render(self):
        app = AppTest.from_file(
            str(Path(__file__).parents[1] / "app.py"),
            default_timeout=20,
        ).run()
        self.assertFalse(app.exception)

        self.assertEqual(app.selectbox[0].label, "Scanner mode")
        self.assertEqual(app.selectbox[0].options, ["Stock", "Index", "Sector"])

        timeframe_selector = next(
            widget for widget in app.selectbox if widget.label == "Timeframe"
        )
        self.assertEqual(
            timeframe_selector.options,
            ["15", "30", "60", "240", "Daily", "Weekly", "Monthly"],
        )

        stock_universe = next(
            widget for widget in app.selectbox if widget.label == "Stock universe"
        )
        self.assertEqual(stock_universe.value, "All supported Nifty stocks")

        for mode in ("Index", "Sector", "Stock"):
            app.selectbox[0].set_value(mode).run()
            self.assertFalse(app.exception, f"{mode} mode failed to render")
            self.assertEqual(app.selectbox[0].value, mode)


if __name__ == "__main__":
    unittest.main()
