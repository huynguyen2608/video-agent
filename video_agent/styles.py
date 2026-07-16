APP_STYLE = """
QWidget {
    color: #e8edf7;
    font-family: "Segoe UI";
    font-size: 13px;
}
QMainWindow, #Root { background: #0b1020; }
#TopBar {
    background: #10172a;
    border-bottom: 1px solid #26314c;
}
#Brand { font-size: 16px; font-weight: 700; color: #f5f7ff; }
#ProjectName { color: #9aa7c2; font-size: 11px; }
#Sidebar {
    background: #0e1527;
    border-right: 1px solid #26314c;
}
QPushButton#NavButton {
    text-align: left;
    min-height: 42px;
    padding: 0 14px;
    border: 0;
    border-radius: 8px;
    color: #aab5cc;
    background: transparent;
}
QPushButton#NavButton:hover { background: #17213a; color: white; }
QPushButton#NavButton:checked { background: #1c3155; color: #71b7ff; font-weight: 600; }
QPushButton#Primary {
    background: #2d7ff9;
    color: white;
    border: 0;
    border-radius: 8px;
    min-height: 38px;
    padding: 0 18px;
    font-weight: 600;
}
QPushButton#Primary:hover { background: #4290ff; }
QPushButton#Secondary {
    background: #18233c;
    color: #dce5f7;
    border: 1px solid #32415f;
    border-radius: 8px;
    min-height: 36px;
    padding: 0 16px;
}
QPushButton#Secondary:hover { border-color: #5b75a2; background: #1d2a47; }
QPushButton#Danger { background: #47202b; color: #ff94a6; border: 0; border-radius: 7px; padding: 8px 14px; }
QFrame#Card {
    background: #111a2e;
    border: 1px solid #293754;
    border-radius: 12px;
}
QFrame#DropCard {
    background: #101c32;
    border: 2px dashed #3a5f91;
    border-radius: 14px;
}
QFrame#DropCard:hover { background: #132541; border-color: #5ea6ff; }
QLabel#Title { font-size: 20px; font-weight: 700; color: #f6f8ff; }
QLabel#SectionTitle { font-size: 16px; font-weight: 650; color: #f0f4ff; }
QLabel#Muted { color: #8f9bb3; }
QLabel#Badge { background: #143929; color: #66dda0; padding: 4px 9px; border-radius: 8px; }
QLineEdit, QComboBox, QSpinBox {
    background: #0d1425;
    border: 1px solid #33415e;
    border-radius: 7px;
    min-height: 34px;
    padding: 0 10px;
    selection-background-color: #2d7ff9;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: #4c9aff; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 18px; height: 18px; }
QTableWidget {
    background: #0e1629;
    alternate-background-color: #111c32;
    border: 1px solid #293754;
    border-radius: 8px;
    gridline-color: #23304a;
}
QHeaderView::section { background: #17223a; color: #aebbd2; border: 0; padding: 8px; }
QProgressBar { background: #0c1425; border: 0; border-radius: 5px; height: 9px; text-align: center; }
QProgressBar::chunk { background: #3b8df5; border-radius: 5px; }
QSlider::groove:horizontal { height: 5px; background: #263451; border-radius: 2px; }
QSlider::handle:horizontal { width: 15px; margin: -5px 0; background: #64a9ff; border-radius: 7px; }
QSplitter::handle { background: #26314c; }
QSplitter::handle:horizontal { width: 4px; margin: 8px 0; }
QSplitter::handle:vertical { height: 4px; margin: 0 8px; }
QScrollArea { border: 0; background: transparent; }
QStatusBar { background: #0d1425; color: #8390a8; border-top: 1px solid #26314c; }
QMessageBox { background: #111a2e; }
"""
