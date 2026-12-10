"""Uji sambungan mode Dock di aplikasi (tanpa membuka jendela)."""

import unittest

import floating_ai


class TestSambunganDock(unittest.TestCase):
    """Regresi: Overlay pernah mewarisi DockMixin yang belum didefinisikan (NameError saat impor)."""

    def test_overlay_mewarisi_dockmixin(self):
        self.assertTrue(hasattr(floating_ai, "DockMixin"))
        self.assertIn(floating_ai.DockMixin, floating_ai.Overlay.__mro__)

    def test_metode_dock_ada(self):
        for nama in ("dock_attach", "_dock_collapse", "_dock_expand", "_dock_poll",
                     "hide_force", "_dock_restore", "_work_area", "_glide_to"):
            self.assertTrue(callable(getattr(floating_ai.Overlay, nama, None)), nama)

    def test_kunci_config_dock(self):
        for kunci, nilai in (("dock_edge", ""), ("dock_collapse", True), ("dock_hidden", False)):
            self.assertIn(kunci, floating_ai.DEFAULTS)
            self.assertEqual(floating_ai.DEFAULTS[kunci], nilai)


if __name__ == "__main__":
    unittest.main()