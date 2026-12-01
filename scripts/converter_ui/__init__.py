"""The converter window (tkinter). scripts/converter_gui.py starts it.

Pieces, from the bottom up:
    paths           where the exe / scripts / default folders are, and opening a file or folder
    settings_store  the window's remembered choices (gui_settings.json)
    summaries       the texts shown in the Details box and the status line (no tkinter, so they can be tested)
    runner          runs a conversion on a background thread and reports back through a queue
    widgets         shared tkinter helpers
    folder_bar      the folder and Area Path rows at the top
    file_list       the tick list of documents to convert
    results         the results table and the Details box
    defect_settings the defects tab's remembered settings (defect_settings.json; never the token) and what makes a run valid
    defect_runner   runs a defect migration on a background thread, and the texts the defects tab shows
    defects_tab     the ALM Defect Converter tab: settings, a dry run, Create, and what happened to each defect
    app             the main window: a Test Case Converter tab built from the panels above, plus the defects tab
    selftest        a hidden-window check used after building the exe
"""
