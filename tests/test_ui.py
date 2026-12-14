"""Test the native UI using the packaged libraries in a temporary project."""

import sys, json, re
from pathlib import Path
from window import application, Window, Editor, Button, output_path, PROJECT_ROOT
from PyQt5.QtTest import QTest
from PyQt5.QtCore import Qt, QElapsedTimer, QTimer
from PyQt5.QtGui import QPalette
from PyQt5.QtWidgets import QFileDialog, QMessageBox
from core import read_script
import i18n
from translation import correct


def click(b):
    QTest.mouseClick(b, Qt.LeftButton)


def check_controls(window):
    buttons = sorted(
        (b for b in window.findChildren(Button) if b.kind == "control"), key=lambda b: b.x()
    )
    assert [b.icon_name for b in buttons] == ["close", "min", "max"]
    close_button, minimize, toggle_maximized = buttons
    QTest.mouseMove(window.choose)
    QTest.qWait(60)
    idle = [b.grab().toImage() for b in buttons]
    for img, color in zip(idle, ["#ff5f57", "#ffbd2e", "#28c840"]):
        assert img.pixelColor(img.rect().center()).name() == color
    QTest.mouseMove(minimize)
    QTest.qWait(60)
    assert all(b.grab().toImage() != image for b, image in zip(buttons, idle))
    QTest.mouseMove(window.choose)
    QTest.qWait(60)
    assert all(b.grab().toImage() == image for b, image in zip(buttons, idle))
    click(toggle_maximized)
    QTest.qWait(80)
    assert window.isMaximized()
    click(toggle_maximized)
    QTest.qWait(80)
    assert not window.isMaximized()
    click(minimize)
    QTest.qWait(80)
    assert window.isMinimized()
    window.showNormal()
    QTest.qWait(80)
    assert window.isVisible() and not window.isMinimized()
    return close_button


def check_interface(app, window, ui_language):
    es = ui_language == "es"
    title = "Generación de doblaje" if es else "Dubbing generator"
    assert window.windowTitle() == "LumaDub · " + title
    assert window.group.button(0).text() == ("Doblaje completo" if es else "Full dub")
    assert app.palette().color(QPalette.Base).lightness() < 25
    previous = window.size()
    window.resize(window.minimumSize())
    QTest.qWait(70)
    assert window.artwork.title_width + 44 < window.artwork.width() * 0.51
    assert window.generate.geometry().right() < window.width()
    snapshot = window.grab().toImage()
    factor = snapshot.devicePixelRatio()

    def point(x, y):
        return snapshot.pixelColor(round(x * factor), round(y * factor))

    assert point(24, window.height() - 32).lightness() < 15
    assert point(24, 80).lightness() > 25
    active = (
        window.group.button(0).grab().toImage().pixelColor(round(11 * factor), round(15 * factor))
    )
    assert active.blue() > active.red() > active.green() and active.saturation() > 145
    assert snapshot.save(str(PROJECT_ROOT / f"compact-{ui_language}.png"))
    window.resize(previous)
    QTest.qWait(60)
    # Check the actual dialogs without changing the queue.
    captures = []

    def inspect_dialog():
        dlg = app.activeModalWidget()
        if dlg:
            captures.append(
                (type(dlg), dlg.windowTitle(), dlg.text() if isinstance(dlg, QMessageBox) else "")
            )
            dlg.grab().save(str(PROJECT_ROOT / f"{len(captures)}-{ui_language}.png"))
            dlg.reject()

    for action in [window.select_files, window.about]:
        QTimer.singleShot(120, inspect_dialog)
        action()
    assert captures[0][:2] == (QFileDialog, "Selecciona los archivos" if es else "Choose files")
    assert captures[1][0] == QMessageBox and "LumaDub 1.4" in captures[1][2]
    assert not any(re.search(r"\b(clases?|lectures?)\b", a + " " + b, re.I) for _, a, b in captures)


def run_tests():
    assert PROJECT_ROOT.parent.name == ".lumadub" and PROJECT_ROOT.name.startswith(
        "test-"
    ), "Use an isolated test folder."
    app = application()
    errors = []
    QMessageBox.warning = lambda _, a, b: errors.append(str(b))
    v = Window(sys.argv[1:])
    v.show()
    QTest.qWait(260)
    close_button = check_controls(v)
    assert len(v.items) == 2
    assert i18n.preference() == "en"
    check_interface(app, v, "en")
    assert v.choose.text() == "Add videos" and v.items[0].msg.text() == "Pending"
    click(v.items[0].check)
    prev = [r.check.isChecked() for r in v.items]
    click(v.languages.button(1))
    check_interface(app, v, "es")
    assert i18n.preference() == "es" and v.choose.text() == "Elegir videos"
    assert v.generate.text() == "Generar audio" and v.items[0].msg.text() == "Pendiente"
    assert [r.check.isChecked() for r in v.items] == prev
    assert app.translate("QPlatformTheme", "Cancel") == "Cancelar"
    assert "grado de quemado" in correct(
        "El incendio del conjunto de combustible", "burn-up of the fuel assembly"
    )
    assert "incendio" in correct("El incendio", "The fire")
    assert "CASMO-4" in correct("Casmo4", "Casmo4")
    assert "elemento combustible" in correct("El montaje de combustible", "The fuel assembly")
    print("Language switching and glossary passed.", flush=True)
    click(v.group.button(1))
    assert v.mode() == "preview"
    click(v.languages.button(0))
    assert (
        v.mode() == "preview"
        and i18n.preference() == "en"
        and v.generate.text() == "Create preview"
    )
    click(v.group.button(2))
    assert v.mode() == "script"
    click(v.group.button(0))
    assert v.mode() == "full"
    if any(r.check.isChecked() for r in v.items):
        click(v.select_all)
    if not all(r.check.isChecked() for r in v.items):
        click(v.select_all)
    assert all(r.check.isChecked() for r in v.items)
    click(v.select_all)
    assert not v.generate.isEnabled()
    click(v.select_all)
    v.grab().save(str(PROJECT_ROOT / "selection.png"))
    click(v.generate)
    QTest.qWait(250)
    assert v.active and not v.choose.isEnabled()
    assert v.generate.text() == "Stop"
    click(v.languages.button(1))
    assert v.message.text().startswith("Video 1 de 2") and v.generate.text() == "Detener"
    click(v.generate)
    QTest.qWait(650)
    assert not v.active and v.choose.isEnabled()
    print("Selection, modes and stop passed.", flush=True)
    click(v.generate)
    click(v.languages.button(0))
    assert v.active and v.message.text().startswith("Video 1 of 2")
    t = QElapsedTimer()
    t.start()
    while v.active and t.elapsed() < 1500000:
        QTest.qWait(200)
    assert not errors and not v.active, errors
    print("Both queue items completed.", flush=True)
    v.grab().save(str(PROJECT_ROOT / "complete.png"))
    for r in v.items:
        assert r.play.isEnabled() and r.script.isEnabled()
        data = json.loads((r.dir / "Control.json").read_text())
        assert data["phrases"] > 0 and abs(data["difference_ms"]) < 2 and data["overlaps"] == 0
        assert data["peak_dBFS"] < 0 and data["silent_phrases"] == 0
        assert abs(data["difference_ms"]) < 1000 / 48000
        print(r.video, data, flush=True)
    r = v.items[-1]
    script = r.dir / "Script.tsv"
    text = read_script(script)[0][2]
    from translation import save

    sample = PROJECT_ROOT / "Review.tsv"
    save(
        [
            [0, 2, "Muy bien.", "Fine.", ""],
            [2, 5, "Hola.", "Hello.", "Confirm language"],
            [6, 7, "Dos.", "Two.", "Check numbers"],
        ],
        sample,
    )
    for lang in ["es", "en"]:
        i18n.switch(lang)
        review = Editor(sample, v)
        assert review.scope.currentIndex() == 2 and review.tab.isRowHidden(0)
        assert not review.tab.isRowHidden(1) and review.tab.isRowHidden(2)
        review.scope.setCurrentIndex(1)
        assert review.tab.isRowHidden(0) and not review.tab.isRowHidden(2)
        review.search.setText("Dos")
        assert review.tab.isRowHidden(1) and not review.tab.isRowHidden(2)
        review.search.clear()
        review.scope.setCurrentIndex(0)
        assert not review.tab.isRowHidden(0)
    review.tab.item(1, 3).setCheckState(Qt.Checked)
    review.save()
    assert "Confirm language" not in sample.read_text() and "Check numbers" in sample.read_text()
    assert len(read_script(sample, check_through=7)) == 3
    ed = Editor(script, v)
    assert (
        ed.windowTitle() == "Review script"
        and ed.tab.horizontalHeaderItem(2).text() == "Spanish · editable"
    )
    ed.show()
    QTest.qWait(100)
    ed.grab().save(str(PROJECT_ROOT / "editor.png"))
    ed.search.setText(text[:6])
    QTest.qWait(25)
    assert not ed.tab.isRowHidden(0)
    ed.tab.item(0, 2).setText("Versión de prueba.")
    ed.save()
    assert read_script(script)[0][2] == "Versión de prueba."
    r.refresh()
    assert r.check.isChecked() and r.msg.text() == "Script changed"
    click(v.languages.button(1))
    assert r.msg.text() == "Guion modificado" and r.check.isChecked()
    assert Editor(script, v).windowTitle() == "Revisar el guion"
    click(v.languages.button(0))
    ed.tab.item(0, 2).setText(text)
    ed.save()
    # A language hold must leave the script editable and the earlier MP3 untouched.
    previous = output_path(r.dir).read_bytes()
    original_script = script.read_bytes()
    save([[0.0, 2.0, "Hola.", "Hi.", "Confirm language"]], script)
    r.refresh()
    assert r.check.isChecked()
    click(v.generate)
    t.restart()
    while v.active and t.elapsed() < 30000:
        QTest.qWait(100)
    assert not v.active and not v.failures and len(v.held) == 1
    assert r.script.isEnabled() and r.msg.text() == "Check language"
    assert previous == output_path(r.dir).read_bytes()
    review = Editor(script, v)
    review.tab.item(0, 2).setText("Buenas tardes.")
    review.save()
    assert read_script(script, check_through=3)[0][2] == "Buenas tardes."
    script.write_bytes(original_script)
    print("Language hold and editing passed.", flush=True)
    click(r.remove_item)
    assert len(v.items) == 1 and script.exists()
    click(close_button)
    assert not v.isVisible()
    print("Editing, change detection and removal without deleting files passed.")


if __name__ == "__main__":
    run_tests()
