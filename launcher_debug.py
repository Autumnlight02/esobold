# UI debug panel for the KoboldCpp launcher. Only debug builds contain this file (KCPP_UI_DEBUG=1);
# release builds exclude it, so --debugui then prints a note and the launcher runs as usual.
# KCPP_UI_DEBUG_REPORT=<path> runs all checks 3 s after start and writes the report there (for unattended runs).
import datetime
import json
import os
import platform
import subprocess
import sys
import tkinter
import tkinter.font

ENV_KEYS = ["XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP", "DESKTOP_SESSION", "WAYLAND_DISPLAY", "DISPLAY",
            "GDK_SCALE", "GDK_DPI_SCALE", "QT_SCALE_FACTOR", "QT_AUTO_SCREEN_SCALE_FACTOR", "QT_ENABLE_HIGHDPI_SCALING", "LANG"]
DRAW_METHODS = ["font_shapes", "polygon_shapes", "circle_shapes"]
SIZES = ["590x590", "800x600", "1024x768", "1280x800"]


def _safe(fn):
    try:
        return fn()
    except Exception as e:
        return "n/a (%s: %s)" % (type(e).__name__, e)


def _ctk_parts(ctk):
    scaling = getattr(ctk, "ScalingTracker", None)
    draw = getattr(ctk, "DrawEngine", None)
    if scaling is None:
        from customtkinter.windows.widgets.scaling import ScalingTracker as scaling
    if draw is None:
        from customtkinter.windows.widgets.core_rendering import DrawEngine as draw
    return scaling, draw


def _os_name():
    if sys.platform.startswith("linux"):
        try:
            with open("/etc/os-release") as f:
                for line in f:
                    if line.startswith("PRETTY_NAME="):
                        return line.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
    return platform.platform()


def _xft_dpi():
    if not sys.platform.startswith("linux"):
        return "n/a (not Linux)"
    out = subprocess.check_output(["xrdb", "-query"], text=True, timeout=3)
    for line in out.splitlines():
        if line.startswith("Xft.dpi:"):
            return line.split(":", 1)[1].strip()
    return "not set"


def _fonts_dir_writable():
    d = os.path.expanduser("~/.fonts")
    return os.access(d if os.path.isdir(d) else os.path.dirname(d), os.W_OK)


def environment_info(root, ctk, extra):
    scaling, draw = _ctk_parts(ctk)
    call = root.tk.call
    families = _safe(lambda: set(tkinter.font.families(root)))
    info = {
        "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "kcpp_version": extra.get("kcpp_version"),
        "os": _os_name(),
        "python": platform.python_version(),
        "frozen_binary": bool(getattr(sys, "frozen", False)),
        "tk_patchlevel": _safe(lambda: str(call("info", "patchlevel"))),
        "windowing_system": _safe(lambda: str(call("tk", "windowingsystem"))),
        "tk_fontsystem": _safe(lambda: str(call("::tk::pkgconfig", "get", "fontsystem"))),
        "tk_scaling": _safe(lambda: round(float(call("tk", "scaling")), 4)),
        "pixels_per_inch": _safe(lambda: round(root.winfo_fpixels("1i"), 2)),
        "screen_px": _safe(lambda: "%dx%d" % (root.winfo_screenwidth(), root.winfo_screenheight())),
        "screen_mm": _safe(lambda: "%dx%d" % (root.winfo_screenmmwidth(), root.winfo_screenmmheight())),
        "window_px": _safe(lambda: "%dx%d" % (root.winfo_width(), root.winfo_height())),
        "window_inches": _safe(lambda: "%.1fx%.1f" % (root.winfo_width() / root.winfo_fpixels("1i"), root.winfo_height() / root.winfo_fpixels("1i"))),
        "xft_dpi": _safe(_xft_dpi),
        "env": {k: os.environ.get(k) for k in ENV_KEYS if os.environ.get(k) is not None},
        "ctk_version": getattr(ctk, "__version__", "?"),
        "ctk_widget_scaling": _safe(lambda: round(scaling.get_widget_scaling(root), 4)),
        "ctk_window_scaling": _safe(lambda: round(scaling.get_window_scaling(root), 4)),
        "ctk_draw_method": _safe(lambda: draw.preferred_drawing_method),
        "appearance": _safe(ctk.get_appearance_mode),
        "default_font": _safe(lambda: tkinter.font.nametofont("TkDefaultFont").actual()),
        "roboto_available": _safe(lambda: "Roboto" in families),
        "ctk_shapes_font_available": _safe(lambda: "CustomTkinter_shapes_font" in families),
        "fonts_dir_writable": _safe(_fonts_dir_writable),
        "launcher_scaling_fix_applied": extra.get("scaling_fix_applied"),
    }
    return info


def _walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from _walk(child)


def _rect(w):
    x, y = w.winfo_rootx(), w.winfo_rooty()
    return (x, y, x + w.winfo_width(), y + w.winfo_height())


def _label(w):
    text = _safe(lambda: w.cget("text"))
    text = text if isinstance(text, str) and not text.startswith("n/a (") else ""
    return "%s %r" % (type(w).__name__, text[:40]) if text else type(w).__name__


def _is_control(w, ctk):
    return isinstance(w, ctk.CTkBaseClass) and not isinstance(w, (ctk.CTkFrame, ctk.CTkScrollableFrame))


def check_page(root, ctk):
    issues = []
    win = _rect(root)
    controls = []
    for w in _walk(root):
        if w.winfo_toplevel() is not root or not w.winfo_ismapped():
            continue
        r = _rect(w)
        if r[2] - r[0] <= 1 or r[3] - r[1] <= 1:
            continue
        if _is_control(w, ctk):
            controls.append((w, r))
            inside_x = r[0] >= win[0] - 1 and r[2] <= win[2] + 1
            inside_y = r[1] >= win[1] - 1 and r[3] <= win[3] + 1
            if not (inside_x and inside_y):
                fully_out = r[0] >= win[2] or r[1] >= win[3] or r[2] <= win[0] or r[3] <= win[1]
                issues.append({"kind": "outside_window" if fully_out else "partly_outside", "widget": _label(w), "rect": r})
        cls = w.winfo_class()
        if cls in ("Label", "Canvas"):
            dw, dh = w.winfo_reqwidth() - w.winfo_width(), w.winfo_reqheight() - w.winfo_height()
            if dw > 2 or dh > 2:
                owner = w.master if cls == "Label" or _is_control(w.master, ctk) else w
                issues.append({"kind": "text_cut" if cls == "Label" else "squeezed", "widget": _label(owner),
                               "missing_px": [max(dw, 0), max(dh, 0)]})
    for i, (a, ra) in enumerate(controls):
        for b, rb in controls[i + 1:]:
            ox = min(ra[2], rb[2]) - max(ra[0], rb[0])
            oy = min(ra[3], rb[3]) - max(ra[1], rb[1])
            if ox > 2 and oy > 2 and not str(b).startswith(str(a) + ".") and not str(a).startswith(str(b) + "."):
                issues.append({"kind": "overlap", "widget": _label(a), "other": _label(b), "overlap_px": [ox, oy]})
    return issues


def launch_button_state(root, ctk):
    win = _rect(root)
    for w in _walk(root):
        if isinstance(w, ctk.CTkButton) and _safe(lambda: w.cget("text")) == "Launch":
            r = _rect(w)
            visible = w.winfo_ismapped() and r[0] >= win[0] - 1 and r[1] >= win[1] - 1 and r[2] <= win[2] + 1 and r[3] <= win[3] + 1
            return {"found": True, "fully_visible": bool(visible), "rect": r, "window": win}
    return {"found": False}


def run_checks(root, ctk, tabnames, show_tab, current_tab):
    start_tab = current_tab()
    pages = {}
    for name in tabnames:
        show_tab(name)
        root.update_idletasks()
        root.update()
        pages[name] = check_page(root, ctk)
    show_tab(start_tab)
    scaling, _ = _ctk_parts(ctk)
    # Tk derives winfo_fpixels from tk scaling, which the launcher may have overridden; Xft.dpi is the desktop's own value.
    xft = _safe(_xft_dpi)
    ppi = float(xft) if xft.replace(".", "", 1).isdigit() else root.winfo_fpixels("1i")
    ui_scale = scaling.get_widget_scaling(root)
    # 96 px per inch is 100%; a launcher drawn at 1x on a denser screen comes out physically small.
    unscaled = ppi > 110 and ui_scale < ppi / 96 * 0.8
    return {"launch_button": launch_button_state(root, ctk), "pages": pages,
            "unscaled_on_hidpi": {"flag": unscaled, "pixels_per_inch": round(ppi, 1), "ui_scale": round(ui_scale, 2),
                                  "expected_scale": round(ppi / 96, 2)},
            "issue_count": sum(len(v) for v in pages.values()) + (1 if unscaled else 0)}


def attach(root, ctk, tabnames, show_tab, current_tab, extra):
    scaling, draw = _ctk_parts(ctk)
    start_tk_scaling = float(root.tk.call("tk", "scaling"))
    state = {"checks": None, "square_rule_script": root.bind("<Configure>"), "pending": None}

    panel = ctk.CTkToplevel(root)
    panel.title("KoboldCpp UI debug")
    panel.geometry("470x760")
    body = ctk.CTkScrollableFrame(panel)
    body.pack(fill="both", expand=True, padx=6, pady=6)

    def heading(text):
        ctk.CTkLabel(body, text=text, font=ctk.CTkFont(size=15, weight="bold"), anchor="w").pack(fill="x", pady=(10, 2))

    def row():
        f = ctk.CTkFrame(body, fg_color="transparent")
        f.pack(fill="x", pady=2)
        return f

    heading("Environment")
    envbox = ctk.CTkTextbox(body, height=230, font=ctk.CTkFont(family="Courier", size=11), wrap="none")
    envbox.pack(fill="x")

    def refresh_env():
        info = environment_info(root, ctk, extra)
        envbox.configure(state="normal")
        envbox.delete("1.0", "end")
        for k, v in info.items():
            envbox.insert("end", "%s: %s\n" % (k, json.dumps(v) if isinstance(v, (dict, list)) else v))
        envbox.configure(state="disabled")

    ctk.CTkButton(body, text="Refresh", width=90, command=refresh_env).pack(anchor="w", pady=4)

    heading("Scaling")

    def scale_row(text, getter, setter):
        f = row()
        ctk.CTkLabel(f, text=text, width=110, anchor="w").pack(side="left")
        value = ctk.CTkLabel(f, text="%.2f" % getter(), width=44)
        value.pack(side="right")

        def changed(v):
            value.configure(text="%.2f" % v)
            if state["pending"]:
                root.after_cancel(state["pending"])
            state["pending"] = root.after(250, lambda: (setter(v), refresh_env()))

        s = ctk.CTkSlider(f, from_=0.5, to=3.0, number_of_steps=50, command=changed)
        s.set(getter())
        s.pack(side="left", fill="x", expand=True, padx=6)

    scale_row("Widget scale", lambda: scaling.widget_scaling, ctk.set_widget_scaling)
    scale_row("Window scale", lambda: scaling.window_scaling, ctk.set_window_scaling)

    f = row()
    ctk.CTkLabel(f, text="tk scaling", width=110, anchor="w").pack(side="left")
    tkscale = ctk.CTkEntry(f, width=70)
    tkscale.insert(0, "%.3f" % start_tk_scaling)
    tkscale.pack(side="left", padx=6)

    def apply_tk_scaling(value=None):
        v = float(value if value is not None else tkscale.get())
        root.tk.call("tk", "scaling", v)
        tkscale.delete(0, "end")
        tkscale.insert(0, "%.3f" % v)
        refresh_env()

    ctk.CTkButton(f, text="Apply", width=60, command=apply_tk_scaling).pack(side="left", padx=2)
    ctk.CTkButton(f, text="Start value", width=80, command=lambda: apply_tk_scaling(start_tk_scaling)).pack(side="left", padx=2)

    heading("Rendering")

    def set_draw_method(m):
        draw.preferred_drawing_method = m
        ctk.set_widget_scaling(scaling.widget_scaling)
        refresh_env()

    f = row()
    ctk.CTkLabel(f, text="Checkmarks", width=110, anchor="w").pack(side="left")
    seg = ctk.CTkSegmentedButton(f, values=DRAW_METHODS, command=set_draw_method)
    seg.set(draw.preferred_drawing_method)
    seg.pack(side="left", padx=6)

    f = row()
    ctk.CTkLabel(f, text="Appearance", width=110, anchor="w").pack(side="left")
    seg = ctk.CTkSegmentedButton(f, values=["dark", "light", "system"],
                                 command=lambda m: (ctk.set_appearance_mode(m), refresh_env()))
    seg.set("dark")
    seg.pack(side="left", padx=6)

    heading("Window")

    def toggle_square_rule():
        root.bind("<Configure>", state["square_rule_script"] if square.get() else "")

    square = ctk.CTkSwitch(body, text="Launcher resize rule (square, 256-1024 px, rescales widgets)", command=toggle_square_rule)
    if state["square_rule_script"]:
        square.select()
    else:
        square.configure(state="disabled")
    square.pack(anchor="w", pady=2)

    f = row()
    ctk.CTkLabel(f, text="Size", width=110, anchor="w").pack(side="left")
    ctk.CTkSegmentedButton(f, values=SIZES, command=lambda s: (root.geometry(s), root.after(400, refresh_env))).pack(side="left", padx=6)

    heading("Checks")
    result = ctk.CTkTextbox(body, height=200, font=ctk.CTkFont(family="Courier", size=11), wrap="none")
    result.pack(fill="x")

    def show_checks():
        c = run_checks(root, ctk, tabnames, show_tab, current_tab)
        state["checks"] = c
        lb = c["launch_button"]
        hd = c["unscaled_on_hidpi"]
        lines = ["Launch button: %s" % ("visible" if lb.get("fully_visible") else "NOT fully visible" if lb.get("found") else "not found"),
                 "HiDPI: %s (ui scale %.2f, screen wants %.2f)" % ("NOT SCALED" if hd["flag"] else "ok", hd["ui_scale"], hd["expected_scale"]),
                 "Issues: %d" % c["issue_count"], ""]
        for page, issues in c["pages"].items():
            lines.append("%-14s %d" % (page, len(issues)))
            for i in issues[:6]:
                lines.append("   %s: %s%s" % (i["kind"], i["widget"], (" / " + i["other"]) if "other" in i else ""))
            if len(issues) > 6:
                lines.append("   ... %d more in the report" % (len(issues) - 6))
        result.configure(state="normal")
        result.delete("1.0", "end")
        result.insert("end", "\n".join(lines))
        result.configure(state="disabled")

    saved = ctk.CTkLabel(body, text="", anchor="w", justify="left", wraplength=430)

    def export_report(path=None):
        if state["checks"] is None or path:
            show_checks()
        info = environment_info(root, ctk, extra)
        if not path:
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            host = "".join(ch for ch in platform.node() if ch.isalnum() or ch in "-_")[:32] or "host"
            path = os.path.join(os.path.expanduser("~"), "kcpp-ui-report-%s-%s.json" % (host, stamp))
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"environment": info, "checks": state["checks"]}, f, indent=1, default=str)
        saved.configure(text="Saved: " + path)
        print("UI debug report saved: " + path, flush=True)

    f = row()
    ctk.CTkButton(f, text="Run checks on all pages", command=show_checks).pack(side="left")
    ctk.CTkButton(f, text="Export report", command=lambda: export_report()).pack(side="left", padx=6)
    saved.pack(fill="x", pady=4)

    def place_panel():
        root.update_idletasks()
        x = root.winfo_rootx() + root.winfo_width() + 12
        if x + 470 > root.winfo_screenwidth():
            x = max(0, root.winfo_rootx() - 482)
        panel.geometry("+%d+%d" % (x, max(0, root.winfo_rooty())))
        refresh_env()

    root.after(600, place_panel)
    auto_path = os.environ.get("KCPP_UI_DEBUG_REPORT")
    if auto_path:
        root.after(3000, lambda: export_report(auto_path))
    return panel
