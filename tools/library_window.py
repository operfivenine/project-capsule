"""Optional native window for a Capsule project. Requires the desktop dependencies."""
import argparse
import ctypes
import hashlib
from pathlib import Path
import subprocess
import sys
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor
from PySide6.QtWebEngineWidgets import QWebEngineView

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_FILES = {'.exe','.msi','.bat','.cmd','.ps1','.com','.scr','.vbs','.js','.py','.pyw','.sh','.command','.desktop','.run','.lnk','.url','.reg','.jar'}


def contained(path):
    path = Path(path)
    try:
        path.resolve().relative_to(ROOT.resolve())
    except (ValueError, OSError):
        return False
    current = path
    while current != ROOT:
        if current.is_symlink():
            return False
        if current.parent == current:
            return False
        current = current.parent
    return True


class LocalRequests(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        url = info.requestUrl()
        allowed = url.scheme() in ('data', 'blob') or (url.isLocalFile() and contained(url.toLocalFile()))
        if not allowed:
            info.block(True)


class ArchivePage(QWebEnginePage):
    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if not is_main_frame or not url.isLocalFile() or not contained(url.toLocalFile()):
            return False
        target = Path(url.toLocalFile()).resolve()
        if target.suffix.lower() in {'.html', '.htm'}:
            return True
        if navigation_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked and target.is_file():
            if target.suffix.lower() in SCRIPT_FILES:
                if sys.platform == 'win32':
                    subprocess.Popen(['explorer.exe', '/select,', str(target)])
                else:
                    QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent)))
            else:
                QDesktopServices.openUrl(url)
        return False


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=ROOT)
    args = parser.parse_args()
    ROOT = args.project.resolve()
    if sys.platform == 'win32':
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('ProjectCapsule.Library')
    app = QApplication([sys.argv[0]])
    app.setApplicationName('Project Capsule')
    app.setOrganizationName('Project Capsule')
    icon = QIcon(str(ROOT / 'assets/capsule.png'))
    app.setWindowIcon(icon)
    index = ROOT / 'LIBRARY.html'
    if not index.is_file():
        QMessageBox.critical(None, 'Project Capsule', 'LIBRARY.html is missing. Build the project library first.')
        return 1
    window = QMainWindow()
    window.setWindowTitle('Project Capsule — ' + ROOT.name)
    window.setWindowIcon(icon)
    window.resize(1360, 900)
    window.setMinimumSize(360, 500)
    window.setStyleSheet('QMainWindow { background: #111114; }')
    view = QWebEngineView(window)
    identity = hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
    profile = QWebEngineProfile('ProjectCapsule-' + identity, view)
    profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
    interceptor = LocalRequests(profile)
    profile.setUrlRequestInterceptor(interceptor)
    page = ArchivePage(profile, view)
    page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
    view.setPage(page)
    window.setCentralWidget(view)
    shortcuts = [QShortcut(QKeySequence(key), window, activated=action) for key, action in [('F5', view.reload), ('Ctrl+R', view.reload), ('Alt+Left', view.back), ('Alt+Right', view.forward)]]
    view.setUrl(QUrl.fromLocalFile(str(index)))
    window.show()
    code = app.exec()
    # Delete pages before their profile even after the event loop has stopped.
    from shiboken6 import delete
    view.setPage(QWebEnginePage(view))
    delete(page)
    delete(profile)
    return code


if __name__ == '__main__':
    import sys
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='backslashreplace')
    sys.exit(main())
