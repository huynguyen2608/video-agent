APP_STYLE = """
QWidget {
    color: #e8edf7;
    font-family: "Segoe UI";
    font-size: 12px;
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
    border-radius: 6px;
    min-height: 26px;
    padding: 0 11px;
    font-weight: 600;
}
QPushButton#Primary:hover { background: #4290ff; }
QPushButton#Secondary {
    background: #18233c;
    color: #dce5f7;
    border: 1px solid #32415f;
    border-radius: 6px;
    min-height: 24px;
    padding: 0 10px;
}
QPushButton#Secondary:hover { border-color: #5b75a2; background: #1d2a47; }
QPushButton#TabAction {
    background: #18233c; color: #dce5f7; border: 1px solid #32415f; border-radius: 6px;
    min-height: 22px; max-height: 22px; padding: 0 8px; font-size: 11px;
}
QPushButton#TabAction:hover { border-color: #5b75a2; background: #1d2a47; }
QPushButton#Danger { background: #47202b; color: #ff94a6; border: 0; border-radius: 7px; min-height: 28px; padding: 0 12px; }
QFrame#Card {
    background: #111a2e;
    border: 1px solid #293754;
    border-radius: 8px;
}
QFrame#DropCard {
    background: #101c32;
    border: 2px dashed #3a5f91;
    border-radius: 10px;
}
QFrame#DropCard:hover { background: #132541; border-color: #5ea6ff; }
QLabel#Title { font-size: 18px; font-weight: 700; color: #f6f8ff; }
QLabel#SectionTitle { font-size: 14px; font-weight: 650; color: #f0f4ff; }
QLabel#Muted { color: #8f9bb3; }
QLabel#Badge { background: #143929; color: #66dda0; padding: 4px 9px; border-radius: 8px; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: #0d1425;
    border: 1px solid #33415e;
    border-radius: 7px;
    min-height: 24px;
    padding: 0 7px;
    selection-background-color: #2d7ff9;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: #4c9aff; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 15px; height: 15px; }
QTableWidget {
    background: #0e1629;
    alternate-background-color: #111c32;
    border: 1px solid #293754;
    border-radius: 8px;
    gridline-color: #23304a;
}
QHeaderView::section { background: #17223a; color: #c3cee3; border: 0; padding: 3px 6px; font-size: 11px; }
QTableWidget::item { padding: 1px 5px; }
QProgressBar { background: #0c1425; border: 0; border-radius: 5px; height: 9px; text-align: center; }
QProgressBar::chunk { background: #3b8df5; border-radius: 5px; }
QSlider::groove:horizontal { height: 5px; background: #263451; border-radius: 2px; }
QSlider::handle:horizontal { width: 15px; margin: -5px 0; background: #64a9ff; border-radius: 7px; }
QSplitter::handle { background: #26314c; }
QSplitter::handle:horizontal { width: 4px; margin: 8px 0; }
QSplitter::handle:vertical { height: 4px; margin: 0 8px; }
QScrollArea { border: 0; background: transparent; }
QTabBar#MainTabs::tab {
    background: #10172a; color: #9eabc3; border: 0; padding: 8px 20px; min-width: 108px;
}
QTabBar#MainTabs::tab:selected { background: #1c3155; color: #72b7ff; font-weight: 600; }
QTabWidget#ToolTabs::pane { border: 1px solid #293754; border-radius: 9px; background: #111a2e; }
QTabWidget#ToolTabs > QTabBar::tab { background: #10172a; color: #9eabc3; padding: 4px 8px; border: 0; font-size: 11px; }
QTabWidget#ToolTabs > QTabBar::tab:selected { background: #1c3155; color: #72b7ff; font-weight: 600; }
QScrollArea#ToolScroll { background: #111a2e; border: 0; }
QWidget#ToolTabContent { background: #111a2e; color: #e8edf7; }
QFrame#CompactEditorCard { background: #131e33; border: 1px solid #2a3a58; border-radius: 7px; }
QWidget#ToolTabContent { font-size: 12px; }
QWidget#ToolTabContent QLabel#Muted { font-size: 11px; color: #9fafd0; }
QWidget#ToolTabContent QLineEdit, QWidget#ToolTabContent QComboBox, QWidget#ToolTabContent QSpinBox, QWidget#ToolTabContent QDoubleSpinBox {
    min-height: 23px; max-height: 23px; padding: 0 7px; font-size: 12px;
}
QWidget#ToolTabContent QPushButton#Primary { min-height: 27px; max-height: 27px; font-size: 12px; }
QWidget#ToolTabContent QPushButton#Primary { background: #2d7ff9; color: white; border: 0; }
QWidget#ToolTabContent QPushButton#Secondary { background: #18233c; color: #e8edf7; border-color: #49638e; }
QWidget#ToolTabContent QCheckBox { color: #dce7fa; font-weight: 500; }
QWidget#ToolTabContent QCheckBox::indicator { border: 1px solid #5876a4; background: #0b1221; border-radius: 3px; }
QWidget#ToolTabContent QCheckBox::indicator:checked { background: #2d7ff9; border-color: #6cafff; }
QWidget#SourcePage { font-size: 12px; }
QWidget#SourcePage QLabel#SectionTitle { font-size: 14px; }
QWidget#SourcePage QLabel#Muted { font-size: 11px; }
QWidget#SourcePage QLineEdit, QWidget#SourcePage QComboBox, QWidget#SourcePage QSpinBox {
    min-height: 23px; max-height: 23px; padding: 0 7px; font-size: 12px;
}
QWidget#SourcePage QPushButton#Primary { min-height: 27px; max-height: 27px; font-size: 12px; }
QWidget#SourcePage QPushButton#Secondary { min-height: 24px; max-height: 24px; padding: 0 9px; font-size: 11px; }
QWidget#SourcePage QHeaderView::section { padding: 3px 6px; font-size: 11px; }
QScrollBar:vertical { background: #0d1425; width: 10px; margin: 3px; }
QScrollBar::handle:vertical { background: #34496d; min-height: 28px; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #4d6c9d; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QDialog#JobDialog { background: #111a2e; }
QDialog#LogDialog {
    background: #10182a;
    border: 1px solid #31415f;
}
QDialog#LogoToolDialog {
    background: #111a2e;
    border: 1px solid #31415f;
}
QPlainTextEdit#ActivityLog {
    background: #090f1c;
    color: #c9d7eb;
    border: 1px solid #2c3b58;
    border-radius: 6px;
    padding: 8px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    selection-background-color: #244f89;
}
QPlainTextEdit#ActivityLog:focus { border-color: #4b8ee8; }
QStatusBar { background: #0d1425; color: #8390a8; border-top: 1px solid #26314c; }
QMessageBox { background: #111a2e; }
"""
