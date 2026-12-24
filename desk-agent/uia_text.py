"""Read the formatted text runs of the foreground window's document through UI Automation (generic, no app-specific code)."""
import sys, os, ctypes
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import comtypes.client
UIA = comtypes.client.GetModule("UIAutomationCore.dll")
TEXT_PATTERN, FONT_WEIGHT, FONT_SIZE, UNIT_FORMAT = 10014, 40007, 40006, 1
def runs(max_runs=60):
    auto = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
    root = auto.ElementFromHandle(ctypes.windll.user32.GetForegroundWindow())
    cond = auto.CreatePropertyCondition(30040, True)  # IsTextPatternAvailable
    found = root.FindAll(4, cond)  # TreeScope_Descendants
    cands = [found.GetElement(i) for i in range(found.Length)]
    if not cands:
        return None
    def area(e):
        b = e.CurrentBoundingRectangle; return max(0, b.right - b.left) * max(0, b.bottom - b.top)
    el = max(cands, key=lambda e: (e.CurrentControlType == 50030, area(e)))  # prefer Document, then largest
    tp = el.GetCurrentPattern(TEXT_PATTERN).QueryInterface(UIA.IUIAutomationTextPattern)
    doc = tp.DocumentRange
    r = doc.Clone(); r.MoveEndpointByRange(1, r, 0)  # collapse to start
    out = []
    for _ in range(max_runs):
        r.ExpandToEnclosingUnit(UNIT_FORMAT)
        text = r.GetText(-1)
        if text:
            w = r.GetAttributeValue(FONT_WEIGHT)
            out.append({"text": text, "bold": isinstance(w, int) and w >= 600})
        if r.Move(UNIT_FORMAT, 1) == 0:
            break
    return out
if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for run in runs() or []:
        print(("BOLD  " if run["bold"] else "plain ") + repr(run["text"]))
def selection():
    auto = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
    el = auto.GetFocusedElement()
    tp = el.GetCurrentPattern(TEXT_PATTERN)
    if not tp:
        return None
    sel = tp.QueryInterface(UIA.IUIAutomationTextPattern).GetSelection()
    return [sel.GetElement(i).GetText(-1) for i in range(sel.Length)]
CONTROL_TYPES = {50000: "Button", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink", 50007: "ListItem",
                 50011: "MenuItem", 50020: "Text", 50025: "Custom", 50030: "Document", 50031: "SplitButton",
                 50032: "Window", 50033: "Pane", 50037: "TitleBar", 50002: "CheckBox", 50021: "ToolBar", 50019: "TabItem"}
def element_at(px, py):
    auto = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
    pt = UIA.tagPOINT(px, py)
    el = auto.ElementFromPoint(pt)
    ct = CONTROL_TYPES.get(el.CurrentControlType, str(el.CurrentControlType))
    return f"{ct} '{(el.CurrentName or '')[:60]}'"
