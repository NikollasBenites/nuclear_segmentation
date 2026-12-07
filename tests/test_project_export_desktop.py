"""Exercise the project package from the shell, including a real canvas under X11."""
import json
import os
from pathlib import Path

import numpy as np
from qtpy.QtCore import QSettings, Qt, QTimer
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication, QDialogButtonBox, QFileDialog, QPushButton, QStyle, QStyleOptionButton
import tifffile

from nuclear_segmentation.desktop_window import DesktopWindow
from nuclear_segmentation.export_plan import CATEGORIES, COMPACT_PRESET, capture, plan
from nuclear_segmentation.export_profiles import apply_workspace_profile, workspace_profile
from nuclear_segmentation.image_export_workspace import _write_scientific_package, scientific_namespace
from test_cellpose_execution import _fake_result
from test_desktop_normalization import FakeQtViewer, _write_ome
from test_integrated_matching import run_job
from test_matching_pair import select_pair, qapp
from test_native_project import _wait
from test_nuclear_pairs import calculate
from test_session_validity import run_and_measure


def screenshot(widget, name):
    directory = os.getenv("NUCYTOSEG_DESKTOP_SCREENSHOTS")
    if directory and QApplication.platformName() not in ("minimal", "offscreen"):
        QTest.qWait(60)
        assert widget.screen().grabWindow(int(widget.winId())).save(str(Path(directory) / name))


def test_full_project_package(qapp, tmp_path, monkeypatch):
    source = tmp_path / "Example.ome.tif"
    _write_ome(source)
    native = qapp.platformName() not in ("minimal", "offscreen")
    window = DesktopWindow(settings=QSettings(str(tmp_path / "shell.ini"), QSettings.Format.IniFormat),
                           restore_workspace=False, **({} if native else {"qt_viewer_factory": FakeQtViewer}))
    try:
        window.show()
        assert window.prepare_image_import(source, confirm_replacement=False)
        _wait(qapp, lambda: window._import_thread is None)
        state = window.project_state
        ref = state.active_session
        marker = state.create_session("Nuclear marker", channel_index=1)
        cyto = state.create_session("Cytoplasm", scientific_role="cytoplasmic", channel_index=1)
        other_cyto = state.create_session("Second cytoplasm", scientific_role="cytoplasmic", channel_index=0)
        def segment(scientific, progress):
            result = _fake_result(scientific)
            if state.active_session is other_cyto:
                result["masks"] = np.roll(result["masks"], 1, axis=2) * 47
            return result
        window.segmentation.runner = segment
        for owner in (ref, marker, cyto, other_cyto):
            state.select_session(owner.session_id)
            run_and_measure(window, qapp)
            panel = window.context_panel.mask_review_page
            panel.minimum_volume.setValue(0)
            panel.minimum_sphericity.setValue(0)
            panel.z_guard_mode.setCurrentText("none")
            _wait(qapp, lambda: not panel._filter_timer.isActive())
            window.filtering.apply_filters()
            if owner.scientific_role == "nuclear":
                window.filtering.accept_roi()
            window.open_project_export()
            workspace = window.context_panel.export_page.workspace
            assert workspace.isVisible()
            assert ("session", ref.session_id, "raw") in workspace.inventory.options
        reg = state.nuclear_pairs
        reg.select(ref.session_id, marker.session_id)
        nn = calculate(reg)
        reg.decide(1, "Confirm")
        reg.select(marker.session_id, ref.session_id)
        assert calculate(reg).association_id != nn.association_id
        context = select_pair(state, ref, cyto)
        result = run_job(context)
        context.review.decide(result, 1, "Matched", 1)
        cyt_pair = state.multi.cytoplasmic[context.selected_pair_ids]
        integrated = state.multi.select(ref.session_id, [marker.session_id, cyto.session_id])
        for mode in (0, 1, 2):
            window.set_workflow("pair_selection")
            window.association_modality.setCurrentIndex(mode)
            window.open_project_export()
            assert workspace.isVisible() and window.association_modality.currentIndex() == mode
        def click(control):
            workspace.scroll.ensureWidgetVisible(control)
            qapp.processEvents()
            QTest.mouseClick(control, Qt.MouseButton.LeftButton)
            qapp.processEvents()

        def choose(field, value):
            workspace.scroll.ensureWidgetVisible(field)
            field.setFocus()
            start, end = field.currentIndex(), field.findData(value)
            assert end >= 0
            for _ in range(abs(start - end)):
                QTest.keyClick(field, Qt.Key.Key_Down if end > start else Qt.Key.Key_Up)
            assert field.currentData() == value
            qapp.processEvents()

        def choose_source(view, value, *, by_row=False):
            row = value if by_row else next(i for i in range(view.count())
                                           if view.item(i).data(Qt.ItemDataRole.UserRole) == value)
            workspace.scroll.ensureWidgetVisible(view)
            view.scrollToItem(view.item(row))
            qapp.processEvents()
            QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=view.visualItemRect(view.item(row)).center())
            assert view.currentRow() == row

        # Apply a preset with the keyboard and clear only the displayed image source.
        click(workspace.category_buttons[CATEGORIES[1]])
        choose(workspace.preset, "Image Processing")
        assert workspace.selected == {("image", "original", "image")}
        click(workspace.clear_group)
        assert not workspace.selected
        click(workspace.category_buttons[CATEGORIES[1]])
        for source in ("original", "prepared"):
            choose(workspace.image_source, source)
            check = workspace.output_rows["image", source, "image"].check
            if source == "original":
                option = QStyleOptionButton()
                check.initStyleOption(option)
                indicator = check.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, check)
                assert indicator.width() >= 16 and check.rect().contains(indicator)
                workspace.scroll.ensureWidgetVisible(check)
                QTest.mouseClick(check, Qt.MouseButton.LeftButton, pos=indicator.center())
                assert check.isChecked()
                click(check)
                assert not check.isChecked()
            workspace.scroll.ensureWidgetVisible(check)
            check.setFocus()
            QTest.keyClick(check, Qt.Key.Key_Space)
            qapp.processEvents()
        assert workspace.selected == {("image", "original", "image"), ("image", "prepared", "image")}
        workspace.refresh()
        assert not workspace.export.isEnabled() and workspace.ready.isEnabled()
        workspace.parent_path.setText(str(tmp_path))
        workspace.package.setText("Available")
        assert workspace.execute(True)
        _wait(qapp, lambda: not window.image_export.busy)
        partial = json.loads((tmp_path / "Available" / "export_manifest.json").read_text())
        assert partial["status"] == "completed_with_skips" and len(partial["skipped"]) == 1
        window.recovery_notice.go.click()
        assert window.navigation.current_subpage == "multichannel_images"
        prep = window.context_panel.export_page.image_preparation_panel
        prep.channel_list.selectAll()
        prep._routes = {0: "original", 1: "normalized"}
        prep.preview_button.click()
        _wait(qapp, lambda: not window.image_preparation.busy)
        window.return_to_association.click()
        assert window.navigation.current_subpage == "scientific_results" and len(workspace.selected) == 2
        alias = state.active_session_id
        active_layer = window.embedding.viewer.layers.selection.active
        click(workspace.category_buttons[CATEGORIES[2]])
        for owner, kind in ((ref, "raw"), (marker, "edited")):
            choose_source(workspace.sources, ("session", owner.session_id))
            click(workspace.output_rows["session", owner.session_id, kind].check)
        choose_source(workspace.mask_groups, 1, by_row=True)
        choose_source(workspace.sources, ("association", cyt_pair.association_id))
        choose(workspace.evidence, "reviewed")
        choose(workspace.population, "target")
        class_key = ("association", cyt_pair.association_id, "reviewed/target/Matched")
        click(workspace.output_rows[class_key].check)
        assert "multiple classes" in workspace.association_help.text()
        assert len(workspace.selected) == 5
        if window.devicePixelRatioF() == 1:
            workspace.scroll.ensureWidgetVisible(workspace.output_rows[class_key].check, 4, 55)
            qapp.processEvents()
            screenshot(window, "association-classes-100.png")
        click(workspace.category_buttons[CATEGORIES[3]])
        choose(workspace.representation, "prepared")
        choose(workspace.mask_version, "raw")
        choose(workspace.mask_version, "retained")
        choose_source(workspace.sources, ("session", cyto.session_id))
        click(workspace.output_rows["session", cyto.session_id, "tiff_exchange"].check)
        click(workspace.category_buttons[CATEGORIES[1]])
        choose(workspace.image_source, "prepared")
        choose(workspace.dtype, "float32")
        choose_source(workspace.channel_list, 1, by_row=True)
        move_up = next(button for button in workspace.image_controls.findChildren(QPushButton) if button.text() == "Move Up")
        click(move_up)
        assert workspace.orders["prepared"] == [1, 0]
        click(workspace.category_buttons[CATEGORIES[3]])
        assert workspace.representation.currentData() == "prepared"
        workspace.selected.update({
            *(("session", ref.session_id, k) for k in ("csv", "pdf", "png", "raw", "edited", "retained", "excluded", "roi")),
            ("session", marker.session_id, "raw"), ("session", cyto.session_id, "measurements"),
            ("session", cyto.session_id, "tiff_exchange"), ("session", other_cyto.session_id, "raw"), ("image", "original", "image"), ("image", "prepared", "image"),
            ("association", nn.association_id, "results"), ("association", cyt_pair.association_id, "results"),
            ("association", cyt_pair.association_id, "occupancy"), ("integrated", integrated.association_id, "results"),
            ("association", nn.association_id, "automatic/reference/Matched"),
            ("association", cyt_pair.association_id, "reviewed/target/Matched"),
        })
        workspace.refresh()
        keys = [k for k in workspace.inventory.options if k[:2] == ("integrated", integrated.association_id)
                and k[2].startswith("automatic/")]
        assert len(keys) == 1
        workspace.selected.update(keys)
        workspace.parent_path.setText(str(tmp_path))
        workspace.package.setText("Example_Export")
        profile = workspace_profile(workspace)
        apply_workspace_profile(window, profile)
        assert workspace_profile(workspace) == profile
        saved_profile = tmp_path / "profile.json"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kw: (str(saved_profile), ""))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kw: (str(saved_profile), ""))
        click(workspace.save_profile)
        assert json.loads(saved_profile.read_text()) == profile
        click(workspace.clear_group)
        def confirm_profile():
            dialog = QApplication.activeModalWidget()
            dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Apply).click()
        workspace.scroll.ensureWidgetVisible(workspace.load_profile)
        qapp.processEvents()
        QTimer.singleShot(0, confirm_profile)
        QTest.mouseClick(workspace.load_profile, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert workspace_profile(workspace) == profile
        for size, theme, width in (((1024, 680), "Light", 320), ((1440, 900), "Dark", 535)):
            window.resize(*size)
            window.splitter.setSizes((230, size[0] - 230 - width, width))
            window.set_theme(theme)
            workspace.scroll.verticalScrollBar().setValue(0)
            qapp.processEvents()
            assert all(button.isVisible() and button.width() >= 190 and button.height() >= 35
                       for button in workspace.category_buttons.values())
            assert workspace.preset.width() >= 140 and workspace.representation.width() >= 140
            assert workspace.sources.width() >= 180 and workspace.sources.height() >= 24
            assert abs(window.context_container.width() - width) <= 20
            assert workspace.scroll.horizontalScrollBar().maximum() == 0
            assert workspace.summary.height() >= workspace.summary.heightForWidth(workspace.summary.width())
            folders = [workspace.tree.topLevelItem(i).text(0) for i in range(workspace.tree.topLevelItemCount())]
            assert folders == sorted(folders)
            assert workspace.isVisible() and workspace.export.isEnabled(), [(i.option.key, i.option.reason)
                for i in workspace.preview.items if i.option.reason]
            scale = window.devicePixelRatioF()
            if (theme == "Light" and scale > 1) or (theme == "Dark" and scale == 1):
                screenshot(window, f"export-{theme.lower()}-{round(100 * scale)}.png")
            if theme == "Light" and scale > 1:
                first_category = workspace.category_buttons[CATEGORIES[0]]
                top = first_category.mapTo(workspace.scroll.widget(), first_category.rect().topLeft()).y()
                workspace.scroll.verticalScrollBar().setValue(top)
                screenshot(window, "categories-light-150.png")
        if window.devicePixelRatioF() > 1:
            window.resize(1024, 680)
        workspace.scroll.ensureWidgetVisible(workspace.channel_list, 4, 20)
        qapp.processEvents()
        screenshot(window, f"tiff-exchange-{round(100 * window.devicePixelRatioF())}.png")
        expected = set()
        for item in workspace.preview.items:
            o = item.option
            if not o.bundle:
                expected.add(item.path)
            expected.update((item.path if o.bundle else item.path.parent) / name for name in o.files)
            if o.classification:
                expected.add(item.path.parent / "association_class_masks.json")
        click(workspace.export)
        assert window.image_export.busy, workspace.message.text()
        assert not workspace.execute(False)
        _wait(qapp, lambda: not window.image_export.busy, timeout=45)
        folder = tmp_path / "Example_Export"
        manifest = json.loads((folder / "export_manifest.json").read_text())
        assert manifest["status"] == "completed", workspace.message.text()
        assert len(manifest["requested"]) == len(workspace.selected)
        actual = {p.relative_to(folder) for p in folder.rglob("*") if p.is_file() and p.name != "export_manifest.json"}
        assert actual == expected
        assert state.active_session_id == alias and window.association_modality.currentIndex() == 2
        assert window.embedding.viewer.layers.selection.active is active_layer
        legacy = tmp_path / "legacy"
        _write_scientific_package(scientific_namespace(state, ref, legacy, ("csv",)))
        density = next(folder.rglob("mntb_density_summary.csv"))
        assert density.read_bytes() == (legacy / density.name).read_bytes()
        assert next(folder.rglob("all_mask_properties.csv")).read_bytes() == (legacy / "all_mask_properties.csv").read_bytes()
        for item in workspace.preview.items:
            if item.option.key[-1] == "raw":
                session = state.sessions[item.option.key[1]]
                np.testing.assert_array_equal(tifffile.imread(folder / item.path), session.segmentation_result["masks"])
        inventory = workspace.inventory
        eligible = plan(inventory.options, [("session", ref.session_id, "counted")], inventory.project, inventory.record)
        entry = eligible.items[0]
        assert entry.option.metadata["population_ids"] == list(ref.quantification_result["retained_mask_ids"])
        counted = capture(eligible, tmp_path / "Counted").write()
        np.testing.assert_array_equal(tifffile.imread(counted / entry.path), ref.filtering_result["filtered_masks"])
        workspace.simple.setChecked(True)
        workspace.selected = {("session", cyto.session_id, "raw")}
        workspace.package.setText("Simple_Export")
        workspace.show_options()
        assert workspace.execute(False)
        _wait(qapp, lambda: not window.image_export.busy)
        assert len(list((tmp_path / "Simple_Export").glob("*.tif"))) == 1
        choose(workspace.preset, COMPACT_PRESET)
        assert not workspace.simple.isEnabled()
        assert ("session", marker.session_id, "measurements") in workspace.selected
        assert any(item.path.name == "START_HERE.html" for item in workspace.preview.items)
        workspace.tree_box.set_expanded(True)
        workspace.scroll.ensureWidgetVisible(workspace.tree)
        screenshot(window, "compact-preview.png")
    finally:
        _wait(qapp, lambda: not window.image_export.busy)
        window.close()
