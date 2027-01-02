using Godot;
using System;
using System.Collections.Generic;
using System.Linq;

/// <summary>
/// Windows-style desktop environment inside the Chief's Desk monitor bezel (RT-023-07, RT-023-08, RT-023-12).
/// Opens first onto a clean desktop with 2 apps ("Recycle Bin" and "CIB") and a Windows taskbar.
/// Clicking "CIB" launches the official Crime Investigation Bureau workstation window.
/// Exposes MountCustomLeadsView (RT-023-10) and MountCustomEvidenceView (RT-023-09) slots for teammates.
/// </summary>
public partial class CibWorkstation : CanvasLayer
{
    [Signal]
    public delegate void MinimizeRequestedEventHandler();

    [Signal]
    public delegate void CloseRequestedEventHandler();

    [Signal]
    public delegate void TabChangedEventHandler(int tabIndex);

    public bool IsOpen { get; private set; } = false;
    public bool IsCibAppOpen => _cibWindow != null && _cibWindow.Visible;
    public bool IsRecycleBinOpen => _binWindow != null && _binWindow.Visible;

    // Color Palette — Official CIB Dark Navy / Windows Bureau Slate
    private static readonly Color ColBackdrop = new(0.015f, 0.025f, 0.050f, 0.78f);
    private static readonly Color ColBezelBg = new(0.032f, 0.050f, 0.088f, 1.0f);
    private static readonly Color ColBezelBorder = new(0.145f, 0.215f, 0.320f, 1.0f);
    private static readonly Color ColTaskbarBg = new(0.031f, 0.059f, 0.110f, 0.96f);
    private static readonly Color ColHeaderBg = new(0.051f, 0.086f, 0.149f, 1.0f);
    private static readonly Color ColSidebarBg = new(0.039f, 0.067f, 0.122f, 1.0f);
    private static readonly Color ColContentBg = new(0.055f, 0.090f, 0.157f, 1.0f);
    private static readonly Color ColPanelBg = new(0.075f, 0.122f, 0.208f, 1.0f);
    private static readonly Color ColPanelAltBg = new(0.063f, 0.102f, 0.176f, 1.0f);
    private static readonly Color ColRowHoverBg = new(0.105f, 0.175f, 0.295f, 1.0f);
    private static readonly Color ColBorder = new(0.141f, 0.231f, 0.369f, 1.0f);
    private static readonly Color ColBorderBright = new(0.231f, 0.510f, 0.965f, 1.0f);
    private static readonly Color ColAccent = new(0.184f, 0.435f, 0.929f, 1.0f);
    private static readonly Color ColAccentSoft = new(0.090f, 0.157f, 0.267f, 1.0f);
    private static readonly Color ColTextPrimary = new(0.910f, 0.933f, 0.969f, 1.0f);
    private static readonly Color ColTextMuted = new(0.580f, 0.659f, 0.769f, 1.0f);
    private static readonly Color ColTextSubtle = new(0.425f, 0.525f, 0.655f, 1.0f);
    private static readonly Color ColGreen = new(0.212f, 0.718f, 0.545f, 1.0f);
    private static readonly Color ColGreenBg = new(0.075f, 0.208f, 0.176f, 1.0f);
    private static readonly Color ColAmber = new(0.898f, 0.690f, 0.267f, 1.0f);
    private static readonly Color ColAmberBg = new(0.235f, 0.180f, 0.075f, 1.0f);
    private static readonly Color ColRed = new(0.878f, 0.345f, 0.369f, 1.0f);
    private static readonly Color ColRedBg = new(0.245f, 0.094f, 0.106f, 1.0f);
    private static readonly Color ColInfoBlue = new(0.494f, 0.659f, 0.871f, 1.0f);

    private WorkstationState _state;
    private Control _root;
    private Control _desktopSurface;
    private PanelContainer _cibWindow;
    private PanelContainer _binWindow;
    private PanelContainer _startMenu;

    // Taskbar
    private Label _clockTimeLabel;
    private Label _clockDateLabel;
    private Label _cibHeaderClockLabel;
    private PanelContainer _taskbarCibBtn;
    private ColorRect _taskbarCibBar;
    private PanelContainer _taskbarBinBtn;
    private ColorRect _taskbarBinBar;
    private double _clockTimer = 0.0;

    // Desktop icon selection highlight
    private string _selectedDesktopIcon = "";
    private PanelContainer _iconTileBin;
    private PanelContainer _iconTileCib;

    // CIB app navigation
    private readonly List<PanelContainer> _navCardWrappers = new();
    private readonly List<ColorRect> _navAccentBars = new();
    private readonly List<Label> _navTitleLabels = new();
    private readonly List<Label> _navSubLabels = new();
    private readonly List<bool> _navHovered = new();

    private Label _pageTitleLabel;
    private Label _pageSubtitleLabel;

    private readonly Control[] _tabContainers = new Control[4];
    private Control _customLeadsMount;
    private Control _customEvidenceMount;
    private Control _defaultLeadsRoot;
    private Control _defaultEvidenceRoot;

    // Dynamic widgets
    private Label _overviewPctLabel;
    private ProgressBar _overviewProgressBar;
    private Label _statProgressVal;
    private Label _statSuspectsVal;
    private Label _statEvidenceVal;
    private Label _statLeadsVal;
    private Label _statLocationsVal;
    private readonly Dictionary<string, PanelContainer> _suspectCards = new();
    private Label _selectedSuspectName;
    private Label _selectedSuspectMeta;
    private Label _selectedSuspectDesc;
    private Label _selectedSuspectStatus;

    private VBoxContainer _leadsListBox;
    private Label _leadsSummaryLabel;
    private Label _leadDetailTitle;
    private Label _leadDetailPriority;
    private Label _leadDetailStatus;
    private Label _leadDetailCategory;
    private Label _leadDetailTarget;
    private Label _leadDetailDesc;
    private Button _leadToggleBtn;

    private Button _evSubTabArchiveBtn;
    private Button _evSubTabTimelineBtn;
    private Control _evArchivePane;
    private Control _evTimelinePane;
    private VBoxContainer _cluesListBox;
    private Label _clueDetailTitle;
    private Label _clueDetailBadge;
    private Label _clueDetailType;
    private Label _clueDetailSource;
    private Label _clueDetailDate;
    private Label _clueDetailDesc;
    private VBoxContainer _timelineListBox;

    private VBoxContainer _locationsListBox;
    private Label _locDetailTitle;
    private Label _locDetailCode;
    private Label _locDetailStatus;
    private Label _locDetailCategory;
    private Label _locDetailDesc;
    private Label _locDetailReq;

    private bool _built = false;

    private static readonly (string Title, string Sub, string PageSub, string IconPath)[] TabMeta =
    {
        ("Case Overview", "Active investigation summary", "Active case briefing, persons of interest, and bureau progress metrics.", "res://assets/ui/workstation/icon_tab_overview.png"),
        ("Leads & Objectives", "Pending investigation work", "Track active investigative leads and mark bureau objectives complete.", "res://assets/ui/workstation/icon_tab_leads.png"),
        ("Evidence & Timeline", "Evidence and important events", "Inspect catalogued evidence records and chronological case events.", "res://assets/ui/workstation/icon_tab_evidence.png"),
        ("Locations", "Unlocked and locked locations", "Review clearance status and requirements across HQ and field sites.", "res://assets/ui/workstation/icon_tab_locations.png")
    };

    public override void _Ready()
    {
        Layer = 30;
        EnsureState();
        BuildUi();
        var evPacked = ResourceLoader.Load<PackedScene>("res://scenes/ui/evidence_timeline_view.tscn");
        if (evPacked != null)
            MountCustomEvidenceView(evPacked.Instantiate<Control>());
        Visible = false;
        IsOpen = false;
    }

    private void EnsureState()
    {
        if (_state != null)
            return;
        _state = GetNodeOrNull<WorkstationState>("/root/WorkstationState");
        if (_state == null)
        {
            _state = new WorkstationState { Name = "LocalWorkstationState" };
            AddChild(_state);
        }
        _state.DataChanged += RefreshAllDynamicViews;
    }

    public override void _ExitTree()
    {
        if (_state != null && IsInstanceValid(_state))
            _state.DataChanged -= RefreshAllDynamicViews;
    }

    public override void _Process(double delta)
    {
        if (!IsOpen)
            return;
        _clockTimer += delta;
        if (_clockTimer >= 0.5)
        {
            _clockTimer = 0.0;
            UpdateClockText();
        }
    }

    public override void _Input(InputEvent e)
    {
        if (!IsOpen)
            return;
        if (e is InputEventKey key && key.Pressed && !key.Echo && key.Keycode == Key.Escape)
        {
            GetViewport().SetInputAsHandled();
            if (_startMenu != null && _startMenu.Visible)
                _startMenu.Visible = false;
            else if (IsRecycleBinOpen)
                CloseRecycleBin();
            else if (IsCibAppOpen)
                CloseCibApp();
            else
                ExitComputer();
        }
    }

    /// <summary>Opens the Windows Desktop inside the monitor bezel (defaults to clean desktop with Recycle Bin &amp; CIB icons).</summary>
    public void OpenWorkstation(bool openCibImmediately = false, int? forcedTab = null)
    {
        EnsureState();
        if (!_built)
            BuildUi();

        _state.WorkstationMinimized = false;
        if (forcedTab.HasValue)
            _state.ActiveTabIndex = Mathf.Clamp(forcedTab.Value, 0, 3);

        UpdateClockText();
        RefreshAllDynamicViews();

        if (_startMenu != null) _startMenu.Visible = false;
        if (openCibImmediately)
        {
            OpenCibApp(forcedTab);
        }
        else if (_state.CibAppOpen && !_state.CibAppMinimized)
        {
            OpenCibApp(_state.ActiveTabIndex);
        }
        else
        {
            if (_cibWindow != null) _cibWindow.Visible = false;
        }

        if (_binWindow != null)
            _binWindow.Visible = _state.RecycleBinOpen && !openCibImmediately;

        UpdateTaskbarIndicators();
        Visible = true;
        IsOpen = true;
    }

    public void CloseWorkstation()
    {
        if (_startMenu != null) _startMenu.Visible = false;
        Visible = false;
        IsOpen = false;
    }

    public void OpenCibApp(int? forcedTab = null)
    {
        EnsureState();
        if (!_built) BuildUi();
        if (_startMenu != null) _startMenu.Visible = false;
        _state.CibAppOpen = true;
        _state.CibAppMinimized = false;
        if (forcedTab.HasValue)
            _state.ActiveTabIndex = Mathf.Clamp(forcedTab.Value, 0, 3);
        RefreshAllDynamicViews();
        SwitchTab(_state.ActiveTabIndex);
        if (_cibWindow != null)
            _cibWindow.Visible = true;
        UpdateTaskbarIndicators();
    }

    public void MinimizeCibApp()
    {
        EnsureState();
        _state.CibAppMinimized = true;
        if (_cibWindow != null)
            _cibWindow.Visible = false;
        UpdateTaskbarIndicators();
    }

    public void CloseCibApp()
    {
        EnsureState();
        _state.CibAppOpen = false;
        _state.CibAppMinimized = false;
        if (_cibWindow != null)
            _cibWindow.Visible = false;
        UpdateTaskbarIndicators();
    }

    public void OpenRecycleBin()
    {
        EnsureState();
        if (!_built) BuildUi();
        if (_startMenu != null) _startMenu.Visible = false;
        _state.RecycleBinOpen = true;
        if (_binWindow != null)
        {
            _binWindow.Visible = true;
            _binWindow.MoveToFront();
        }
        UpdateTaskbarIndicators();
    }

    public void CloseRecycleBin()
    {
        EnsureState();
        _state.RecycleBinOpen = false;
        if (_binWindow != null)
            _binWindow.Visible = false;
        UpdateTaskbarIndicators();
    }

    public void ToggleStartMenu()
    {
        if (_startMenu == null) return;
        _startMenu.Visible = !_startMenu.Visible;
        if (_startMenu.Visible)
            _startMenu.MoveToFront();
    }

    public void ExitComputer()
    {
        EmitSignal(SignalName.CloseRequested);
    }

    public void SwitchTab(int tabIndex)
    {
        EnsureState();
        int idx = Mathf.Clamp(tabIndex, 0, 3);
        _state.ActiveTabIndex = idx;

        for (int i = 0; i < 4; i++)
        {
            if (_tabContainers[i] != null)
                _tabContainers[i].Visible = (i == idx);
            ApplyNavItemStyle(i, i == idx, i < _navHovered.Count && _navHovered[i]);
        }

        if (_pageTitleLabel != null)
            _pageTitleLabel.Text = TabMeta[idx].Title.ToUpperInvariant();
        if (_pageSubtitleLabel != null)
            _pageSubtitleLabel.Text = TabMeta[idx].PageSub;

        if (idx == 2)
            SwitchEvidenceSubTab(_state.EvidenceSubTab);

        EmitSignal(SignalName.TabChanged, idx);
    }

    public void SwitchEvidenceSubTab(int subTab)
    {
        EnsureState();
        int s = Mathf.Clamp(subTab, 0, 1);
        _state.EvidenceSubTab = s;
        if (_evArchivePane != null) _evArchivePane.Visible = (s == 0);
        if (_evTimelinePane != null) _evTimelinePane.Visible = (s == 1);
        StyleSubTabButton(_evSubTabArchiveBtn, s == 0);
        StyleSubTabButton(_evSubTabTimelineBtn, s == 1);
        if (_customEvidenceMount != null && _customEvidenceMount.GetChildCount() > 0 && _customEvidenceMount.GetChild(0) is EvidenceTimelineView etv)
            etv.RefreshAll();
    }

    /// <summary>Slot for Chavi's RT-023-10 Leads &amp; Objectives view.</summary>
    public void MountCustomLeadsView(Control customView)
    {
        if (!_built) BuildUi();
        if (_defaultLeadsRoot != null) _defaultLeadsRoot.Visible = false;
        foreach (Node c in _customLeadsMount.GetChildren()) c.QueueFree();
        _customLeadsMount.Visible = true;
        customView.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        _customLeadsMount.AddChild(customView);
    }

    /// <summary>Slot for Anand's RT-023-09 Evidence Archive &amp; Timeline view.</summary>
    public void MountCustomEvidenceView(Control customView)
    {
        if (!_built) BuildUi();
        if (_defaultEvidenceRoot != null) _defaultEvidenceRoot.Visible = false;
        foreach (Node c in _customEvidenceMount.GetChildren()) c.QueueFree();
        _customEvidenceMount.Visible = true;
        customView.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        _customEvidenceMount.AddChild(customView);
    }

    private void UpdateClockText()
    {
        DateTime now = DateTime.Now;
        if (_clockTimeLabel != null)
            _clockTimeLabel.Text = now.ToString("HH:mm");
        if (_clockDateLabel != null)
            _clockDateLabel.Text = now.ToString("dd-MM-yyyy");
        if (_cibHeaderClockLabel != null)
            _cibHeaderClockLabel.Text = now.ToString("dd MMM yyyy  |  HH:mm:ss");
    }

    private void UpdateTaskbarIndicators()
    {
        if (_taskbarCibBtn != null)
        {
            bool active = IsCibAppOpen;
            bool running = _state.CibAppOpen;
            _taskbarCibBtn.AddThemeStyleboxOverride("panel", MakeBox(
                active ? new Color(0.11f, 0.19f, 0.31f, 1.0f) : new Color(0.055f, 0.095f, 0.165f, 0.9f),
                active ? ColBorderBright : (running ? ColBorder : new Color(0, 0, 0, 0)),
                active || running ? 1 : 0, 3, 10, 4, 10, 4));
            if (_taskbarCibBar != null)
            {
                _taskbarCibBar.Visible = running;
                _taskbarCibBar.Color = active ? ColBorderBright : ColTextMuted;
            }
        }
        if (_taskbarBinBtn != null)
        {
            _taskbarBinBtn.Visible = _state.RecycleBinOpen;
            if (_taskbarBinBar != null)
                _taskbarBinBar.Visible = _state.RecycleBinOpen;
        }
    }

    private void ApplyNavItemStyle(int i, bool active, bool hovered)
    {
        if (i < 0 || i >= _navCardWrappers.Count)
            return;
        Color bg = active ? ColAccentSoft : (hovered ? new Color(0.068f, 0.118f, 0.200f, 1.0f) : new Color(0, 0, 0, 0));
        Color bd = active ? ColBorder : (hovered ? new Color(0.118f, 0.196f, 0.314f, 1.0f) : new Color(0, 0, 0, 0));
        _navCardWrappers[i].AddThemeStyleboxOverride("panel", MakeBox(bg, bd, active || hovered ? 1 : 0, 2));
        _navAccentBars[i].Visible = active;
        _navTitleLabels[i].AddThemeColorOverride("font_color", active ? Colors.White : (hovered ? Colors.White : ColTextPrimary));
        _navSubLabels[i].AddThemeColorOverride("font_color", active ? ColInfoBlue : (hovered ? ColTextMuted : ColTextSubtle));
    }

    // ------------------------------------------------------------------ UI Construction
    private void BuildUi()
    {
        if (_built)
            return;
        _built = true;

        _root = new Control { Name = "WorkstationRoot", MouseFilter = Control.MouseFilterEnum.Stop };
        _root.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        AddChild(_root);

        var backdrop = new ColorRect { Color = ColBackdrop, MouseFilter = Control.MouseFilterEnum.Stop };
        backdrop.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        _root.AddChild(backdrop);

        var center = new CenterContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        center.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        _root.AddChild(center);

        // Monitor Bezel Shell (996 x 730 centered inside 1114 x 835)
        var bezel = new PanelContainer
        {
            CustomMinimumSize = new Vector2(996, 730),
            MouseFilter = Control.MouseFilterEnum.Stop
        };
        bezel.AddThemeStyleboxOverride("panel", MakeBox(ColBezelBg, ColBezelBorder, 2, 6, 12, 10, 12, 6));
        center.AddChild(bezel);

        var bezelVBox = new VBoxContainer();
        bezelVBox.AddThemeConstantOverride("separation", 6);
        bezel.AddChild(bezelVBox);

        // Screen Viewport Frame (972 x 686)
        var screenFrame = new PanelContainer
        {
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill
        };
        screenFrame.AddThemeStyleboxOverride("panel", MakeBox(ColContentBg, ColBorder, 1, 2));
        bezelVBox.AddChild(screenFrame);

        var screenVBox = new VBoxContainer();
        screenVBox.AddThemeConstantOverride("separation", 0);
        screenFrame.AddChild(screenVBox);

        // Desktop Surface (above 38 px taskbar)
        _desktopSurface = new Control
        {
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            ClipContents = true,
            MouseFilter = Control.MouseFilterEnum.Stop
        };
        _desktopSurface.GuiInput += (InputEvent ev) =>
        {
            if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
            {
                if (_startMenu != null && _startMenu.Visible)
                    _startMenu.Visible = false;
                _selectedDesktopIcon = "";
                UpdateDesktopIconVisuals();
            }
        };
        screenVBox.AddChild(_desktopSurface);

        // Wallpaper
        var wpTex = LoadTex("res://assets/ui/workstation/desktop_wallpaper.png");
        if (wpTex != null)
        {
            var wp = new TextureRect
            {
                Texture = wpTex,
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered,
                MouseFilter = Control.MouseFilterEnum.Ignore
            };
            wp.SetAnchorsPreset(Control.LayoutPreset.FullRect);
            _desktopSurface.AddChild(wp);
        }

        // Exactly 2 Desktop Apps: 1st Recycle Bin, 2nd CIB
        BuildDesktopIcons();

        // Recycle Bin Explorer Window (hidden initially)
        _binWindow = BuildRecycleBinWindow();
        _binWindow.Visible = false;
        _desktopSurface.AddChild(_binWindow);

        // CIB Investigation Workstation Window (hidden initially until user clicks "CIB")
        _cibWindow = BuildCibAppWindow();
        _cibWindow.Visible = false;
        _desktopSurface.AddChild(_cibWindow);

        // Windows Start Menu Popup (hidden initially)
        _startMenu = BuildStartMenu();
        _startMenu.Visible = false;
        _desktopSurface.AddChild(_startMenu);

        // Bottom Windows Taskbar
        screenVBox.AddChild(BuildTaskbar());

        // Hardware Monitor Bottom Bezel
        bezelVBox.AddChild(BuildMonitorBottomBezel());

        UpdateClockText();
        RefreshAllDynamicViews();
        SwitchTab(_state.ActiveTabIndex);
        UpdateTaskbarIndicators();
    }

    private void BuildDesktopIcons()
    {
        var iconCol = new VBoxContainer
        {
            Position = new Vector2(20, 20),
            MouseFilter = Control.MouseFilterEnum.Ignore
        };
        iconCol.AddThemeConstantOverride("separation", 14);
        _desktopSurface.AddChild(iconCol);

        _iconTileBin = MakeDesktopIconTile("bin", "Recycle Bin", "res://assets/ui/workstation/icon_recycle_bin.png", OpenRecycleBin);
        _iconTileCib = MakeDesktopIconTile("cib", "CIB", "res://assets/ui/workstation/icon_cib_app.png", () => OpenCibApp());
        iconCol.AddChild(_iconTileBin);
        iconCol.AddChild(_iconTileCib);
        UpdateDesktopIconVisuals();
    }

    private PanelContainer MakeDesktopIconTile(string id, string label, string iconPath, Action onOpen)
    {
        var tile = new PanelContainer
        {
            CustomMinimumSize = new Vector2(92, 86),
            MouseDefaultCursorShape = Control.CursorShape.PointingHand,
            MouseFilter = Control.MouseFilterEnum.Stop
        };
        tile.AddThemeStyleboxOverride("panel", MakeBox(new Color(0, 0, 0, 0), new Color(0, 0, 0, 0), 0, 4, 6, 8, 6, 6));

        var v = new VBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        v.AddThemeConstantOverride("separation", 6);
        tile.AddChild(v);

        var tex = LoadTex(iconPath);
        if (tex != null)
        {
            var icon = new TextureRect
            {
                Texture = tex,
                CustomMinimumSize = new Vector2(46, 46),
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered,
                SizeFlagsHorizontal = Control.SizeFlags.ShrinkCenter,
                MouseFilter = Control.MouseFilterEnum.Ignore
            };
            v.AddChild(icon);
        }

        var lbl = MakeLabel(label, 11, Colors.White, bold: true);
        lbl.HorizontalAlignment = HorizontalAlignment.Center;
        lbl.AddThemeColorOverride("font_shadow_color", new Color(0, 0, 0, 0.9f));
        lbl.AddThemeConstantOverride("shadow_offset_x", 0);
        lbl.AddThemeConstantOverride("shadow_offset_y", 1);
        lbl.MouseFilter = Control.MouseFilterEnum.Ignore;
        v.AddChild(lbl);

        tile.MouseEntered += () =>
        {
            if (_selectedDesktopIcon != id)
                tile.AddThemeStyleboxOverride("panel", MakeBox(new Color(1, 1, 1, 0.08f), new Color(1, 1, 1, 0.16f), 1, 4, 6, 8, 6, 6));
        };
        tile.MouseExited += () => UpdateDesktopIconVisuals();
        tile.GuiInput += (InputEvent ev) =>
        {
            if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
            {
                _selectedDesktopIcon = id;
                UpdateDesktopIconVisuals();
                tile.AcceptEvent();
                onOpen?.Invoke();
            }
        };
        return tile;
    }

    private void UpdateDesktopIconVisuals()
    {
        if (_iconTileBin != null)
        {
            bool sel = _selectedDesktopIcon == "bin";
            _iconTileBin.AddThemeStyleboxOverride("panel", MakeBox(
                sel ? new Color(0.22f, 0.45f, 0.85f, 0.28f) : new Color(0, 0, 0, 0),
                sel ? new Color(0.45f, 0.68f, 1.0f, 0.55f) : new Color(0, 0, 0, 0),
                sel ? 1 : 0, 4, 6, 8, 6, 6));
        }
        if (_iconTileCib != null)
        {
            bool sel = _selectedDesktopIcon == "cib";
            _iconTileCib.AddThemeStyleboxOverride("panel", MakeBox(
                sel ? new Color(0.22f, 0.45f, 0.85f, 0.28f) : new Color(0, 0, 0, 0),
                sel ? new Color(0.45f, 0.68f, 1.0f, 0.55f) : new Color(0, 0, 0, 0),
                sel ? 1 : 0, 4, 6, 8, 6, 6));
        }
    }

    private PanelContainer BuildRecycleBinWindow()
    {
        var win = new PanelContainer
        {
            CustomMinimumSize = new Vector2(540, 340),
            Size = new Vector2(540, 340),
            Position = new Vector2(216, 130),
            MouseFilter = Control.MouseFilterEnum.Stop
        };
        win.AddThemeStyleboxOverride("panel", MakeBox(ColContentBg, ColBorderBright, 1, 4));

        var vbox = new VBoxContainer();
        vbox.AddThemeConstantOverride("separation", 0);
        win.AddChild(vbox);

        // Windows-style title bar
        var bar = new PanelContainer { CustomMinimumSize = new Vector2(0, 38) };
        bar.AddThemeStyleboxOverride("panel", MakeBox(ColHeaderBg, ColBorder, 0, 0, 12, 6, 8, 6, borderBottom: 1));
        var bh = new HBoxContainer();
        bh.AddThemeConstantOverride("separation", 8);
        bar.AddChild(bh);

        var iconTex = LoadTex("res://assets/ui/workstation/icon_recycle_bin.png");
        if (iconTex != null)
        {
            bh.AddChild(new TextureRect
            {
                Texture = iconTex,
                CustomMinimumSize = new Vector2(18, 18),
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered,
                SizeFlagsVertical = Control.SizeFlags.ShrinkCenter
            });
        }
        bh.AddChild(MakeLabel("Recycle Bin", 12, Colors.White, bold: true));
        bh.AddChild(new Control { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill });

        var closeBtn = MakeWindowButton("✕", new Color(0.56f, 0.16f, 0.20f, 1.0f), "Close Recycle Bin");
        closeBtn.Pressed += CloseRecycleBin;
        bh.AddChild(closeBtn);
        vbox.AddChild(bar);

        // Explorer address strip
        var addr = new PanelContainer { CustomMinimumSize = new Vector2(0, 32) };
        addr.AddThemeStyleboxOverride("panel", MakeBox(ColSidebarBg, ColBorder, 0, 0, 12, 4, 12, 4, borderBottom: 1));
        addr.AddChild(MakeLabel("This PC  ›  Recycle Bin", 10, ColTextMuted));
        vbox.AddChild(addr);

        // Table content
        var body = new MarginContainer { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        body.AddThemeConstantOverride("margin_left", 14);
        body.AddThemeConstantOverride("margin_right", 14);
        body.AddThemeConstantOverride("margin_top", 10);
        body.AddThemeConstantOverride("margin_bottom", 10);
        vbox.AddChild(body);

        var listV = new VBoxContainer();
        listV.AddThemeConstantOverride("separation", 6);
        body.AddChild(listV);

        // Column Header
        var hdrRow = new HBoxContainer();
        var hName = MakeLabel("NAME", 9, ColTextSubtle, bold: true);
        hName.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        var hLoc = MakeLabel("ORIGINAL LOCATION", 9, ColTextSubtle, bold: true);
        hLoc.CustomMinimumSize = new Vector2(180, 0);
        var hSize = MakeLabel("SIZE", 9, ColTextSubtle, bold: true);
        hSize.CustomMinimumSize = new Vector2(64, 0);
        hSize.HorizontalAlignment = HorizontalAlignment.Right;
        hdrRow.AddChild(hName);
        hdrRow.AddChild(hLoc);
        hdrRow.AddChild(hSize);
        listV.AddChild(hdrRow);
        listV.AddChild(MakeDivider());

        listV.AddChild(MakeBinRow("fitness_review_draft_old.tmp", @"C:\CIB\Memos\Drafts", "42 KB"));
        listV.AddChild(MakeBinRow("corridor_cam_0917_corrupt.dat", @"D:\CCTV\Blackwood_17F", "1.4 MB"));

        // Footer status bar
        var foot = new PanelContainer { CustomMinimumSize = new Vector2(0, 28) };
        foot.AddThemeStyleboxOverride("panel", MakeBox(ColHeaderBg, ColBorder, 0, 0, 12, 4, 12, 4));
        foot.AddChild(MakeLabel("2 items   ·   Purge disabled by Bureau Retention Policy", 9, ColTextSubtle));
        vbox.AddChild(foot);

        return win;
    }

    private Control MakeBinRow(string name, string location, string size)
    {
        var row = MakePanel(ColPanelAltBg, ColBorder, 10, 8);
        var h = new HBoxContainer();
        var n = MakeLabel(name, 10, ColTextPrimary);
        n.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        var l = MakeLabel(location, 9, ColTextMuted);
        l.CustomMinimumSize = new Vector2(180, 0);
        var s = MakeLabel(size, 9, ColInfoBlue);
        s.CustomMinimumSize = new Vector2(64, 0);
        s.HorizontalAlignment = HorizontalAlignment.Right;
        h.AddChild(n);
        h.AddChild(l);
        h.AddChild(s);
        row.AddChild(h);
        AttachHoverStyle(row,
            MakeBox(ColPanelAltBg, ColBorder, 1, 2, 10, 8, 10, 8),
            MakeBox(ColRowHoverBg, ColBorderBright, 1, 2, 10, 8, 10, 8));
        return row;
    }

    private PanelContainer BuildCibAppWindow()
    {
        var win = new PanelContainer { MouseFilter = Control.MouseFilterEnum.Stop };
        win.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        win.OffsetLeft = 8;
        win.OffsetTop = 8;
        win.OffsetRight = -8;
        win.OffsetBottom = -6;
        win.AddThemeStyleboxOverride("panel", MakeBox(ColContentBg, ColBorderBright, 1, 3));

        var appVBox = new VBoxContainer();
        appVBox.AddThemeConstantOverride("separation", 0);
        win.AddChild(appVBox);

        appVBox.AddChild(BuildCibHeaderBar());

        var bodyHBox = new HBoxContainer { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        bodyHBox.AddThemeConstantOverride("separation", 0);
        appVBox.AddChild(bodyHBox);

        bodyHBox.AddChild(BuildSidebar());
        bodyHBox.AddChild(BuildMainArea());

        return win;
    }

    private Control BuildCibHeaderBar()
    {
        var header = new PanelContainer { CustomMinimumSize = new Vector2(0, 50) };
        header.AddThemeStyleboxOverride("panel", MakeBox(ColHeaderBg, new Color(0.149f, 0.255f, 0.416f, 1.0f), 0, 0, 14, 7, 12, 7, borderBottom: 1));

        var hbox = new HBoxContainer();
        hbox.AddThemeConstantOverride("separation", 12);
        header.AddChild(hbox);

        var logoTex = LoadTex("res://assets/ui/workstation/cib_logo.png");
        if (logoTex != null)
        {
            hbox.AddChild(new TextureRect
            {
                Texture = logoTex,
                CustomMinimumSize = new Vector2(32, 32),
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered,
                SizeFlagsVertical = Control.SizeFlags.ShrinkCenter
            });
        }

        var brandCol = new VBoxContainer { SizeFlagsVertical = Control.SizeFlags.ShrinkCenter };
        brandCol.AddThemeConstantOverride("separation", 0);
        brandCol.AddChild(MakeLabel("CRIME INVESTIGATION BUREAU", 14, Colors.White, bold: true));
        brandCol.AddChild(MakeLabel("Investigation Workstation  ·  Desktop Terminal v4.2", 10, ColInfoBlue));
        hbox.AddChild(brandCol);

        hbox.AddChild(new Control { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill });

        var clockPanel = new PanelContainer { SizeFlagsVertical = Control.SizeFlags.ShrinkCenter };
        clockPanel.AddThemeStyleboxOverride("panel", MakeBox(new Color(0.035f, 0.059f, 0.106f, 1.0f), ColBorder, 1, 2, 10, 4, 10, 4));
        _cibHeaderClockLabel = MakeLabel("", 10, ColTextPrimary);
        clockPanel.AddChild(_cibHeaderClockLabel);
        hbox.AddChild(clockPanel);

        var minBtn = MakeWindowButton("—", new Color(0.16f, 0.24f, 0.36f, 1.0f), "Minimize CIB to taskbar");
        minBtn.Pressed += MinimizeCibApp;
        hbox.AddChild(minBtn);

        var closeBtn = MakeWindowButton("✕", new Color(0.56f, 0.16f, 0.20f, 1.0f), "Close CIB (return to desktop)");
        closeBtn.Pressed += CloseCibApp;
        hbox.AddChild(closeBtn);

        return header;
    }

    private PanelContainer BuildStartMenu()
    {
        var menu = new PanelContainer
        {
            CustomMinimumSize = new Vector2(246, 174),
            Size = new Vector2(246, 174),
            MouseFilter = Control.MouseFilterEnum.Stop
        };
        menu.AnchorLeft = 0;
        menu.AnchorRight = 0;
        menu.AnchorTop = 1;
        menu.AnchorBottom = 1;
        menu.OffsetLeft = 8;
        menu.OffsetTop = -182;
        menu.OffsetRight = 254;
        menu.OffsetBottom = -8;
        menu.AddThemeStyleboxOverride("panel", MakeBox(new Color(0.045f, 0.078f, 0.138f, 0.98f), ColBorderBright, 1, 4, 10, 10, 10, 10));

        var v = new VBoxContainer();
        v.AddThemeConstantOverride("separation", 6);
        menu.AddChild(v);

        v.AddChild(MakeLabel("DET. AARAV MEHRA  ·  CIB HQ", 10, ColInfoBlue, bold: true));
        v.AddChild(MakeDivider());

        v.AddChild(MakeStartMenuItem("CIB Investigation Workstation", "res://assets/ui/workstation/icon_cib_app.png", () => OpenCibApp()));
        v.AddChild(MakeStartMenuItem("Recycle Bin", "res://assets/ui/workstation/icon_recycle_bin.png", OpenRecycleBin));

        v.AddChild(new Control { SizeFlagsVertical = Control.SizeFlags.ExpandFill });
        v.AddChild(MakeDivider());
        v.AddChild(MakeStartMenuItem("Shut Down / Stand Up", "res://assets/ui/workstation/icon_power.png", ExitComputer));

        return menu;
    }

    private Control MakeStartMenuItem(string text, string iconPath, Action onClick)
    {
        var row = MakePanel(new Color(0, 0, 0, 0), new Color(0, 0, 0, 0), 8, 6);
        row.MouseDefaultCursorShape = Control.CursorShape.PointingHand;
        row.MouseFilter = Control.MouseFilterEnum.Stop;

        var h = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        h.AddThemeConstantOverride("separation", 10);
        row.AddChild(h);

        var tex = LoadTex(iconPath);
        if (tex != null)
        {
            h.AddChild(new TextureRect
            {
                Texture = tex,
                CustomMinimumSize = new Vector2(18, 18),
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered,
                SizeFlagsVertical = Control.SizeFlags.ShrinkCenter,
                MouseFilter = Control.MouseFilterEnum.Ignore
            });
        }
        var l = MakeLabel(text, 11, ColTextPrimary);
        l.MouseFilter = Control.MouseFilterEnum.Ignore;
        h.AddChild(l);

        AttachHoverStyle(row,
            MakeBox(new Color(0, 0, 0, 0), new Color(0, 0, 0, 0), 0, 3, 8, 6, 8, 6),
            MakeBox(ColRowHoverBg, ColBorder, 1, 3, 8, 6, 8, 6));

        row.GuiInput += (InputEvent ev) =>
        {
            if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
            {
                _startMenu.Visible = false;
                onClick?.Invoke();
            }
        };
        return row;
    }

    private Control BuildTaskbar()
    {
        var bar = new PanelContainer { CustomMinimumSize = new Vector2(0, 38) };
        bar.AddThemeStyleboxOverride("panel", MakeBox(ColTaskbarBg, ColBorder, 0, 0, 8, 4, 10, 4));
        // Subtle top border line via wrapper
        var wrap = new VBoxContainer();
        wrap.AddThemeConstantOverride("separation", 0);
        wrap.AddChild(new ColorRect { Color = new Color(0.145f, 0.235f, 0.375f, 1.0f), CustomMinimumSize = new Vector2(0, 1) });
        wrap.AddChild(bar);

        var h = new HBoxContainer();
        h.AddThemeConstantOverride("separation", 8);
        bar.AddChild(h);

        // Start button
        var startBtn = new PanelContainer
        {
            CustomMinimumSize = new Vector2(36, 30),
            TooltipText = "Start",
            MouseDefaultCursorShape = Control.CursorShape.PointingHand,
            MouseFilter = Control.MouseFilterEnum.Stop
        };
        var startNorm = MakeBox(new Color(0, 0, 0, 0), new Color(0, 0, 0, 0), 0, 3, 6, 4, 6, 4);
        var startHov = MakeBox(new Color(1, 1, 1, 0.10f), ColBorder, 1, 3, 6, 4, 6, 4);
        startBtn.AddThemeStyleboxOverride("panel", startNorm);
        AttachHoverStyle(startBtn, startNorm, startHov);
        var winTex = LoadTex("res://assets/ui/workstation/icon_start_win.png");
        if (winTex != null)
        {
            startBtn.AddChild(new TextureRect
            {
                Texture = winTex,
                CustomMinimumSize = new Vector2(18, 18),
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered,
                SizeFlagsVertical = Control.SizeFlags.ShrinkCenter,
                MouseFilter = Control.MouseFilterEnum.Ignore
            });
        }
        startBtn.GuiInput += (InputEvent ev) =>
        {
            if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
                ToggleStartMenu();
        };
        h.AddChild(startBtn);

        h.AddChild(new ColorRect { Color = ColBorder, CustomMinimumSize = new Vector2(1, 20), SizeFlagsVertical = Control.SizeFlags.ShrinkCenter });

        // Pinned CIB taskbar pill
        _taskbarCibBtn = MakeTaskbarAppPill("CIB", "res://assets/ui/workstation/icon_cib_app.png", out _taskbarCibBar, () =>
        {
            if (IsCibAppOpen) MinimizeCibApp();
            else OpenCibApp();
        });
        h.AddChild(_taskbarCibBtn);

        // Conditional Recycle Bin taskbar pill
        _taskbarBinBtn = MakeTaskbarAppPill("Recycle Bin", "res://assets/ui/workstation/icon_recycle_bin.png", out _taskbarBinBar, () =>
        {
            if (IsRecycleBinOpen) CloseRecycleBin();
            else OpenRecycleBin();
        });
        _taskbarBinBtn.Visible = false;
        h.AddChild(_taskbarBinBtn);

        h.AddChild(new Control { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill });

        // Right System Tray
        var lanDot = new PanelContainer { CustomMinimumSize = new Vector2(6, 6), SizeFlagsVertical = Control.SizeFlags.ShrinkCenter };
        lanDot.AddThemeStyleboxOverride("panel", MakeBox(ColGreen, ColGreen, 0, 3));
        h.AddChild(lanDot);
        h.AddChild(MakeLabel("BUREAU LAN", 9, ColTextSubtle));

        h.AddChild(new ColorRect { Color = ColBorder, CustomMinimumSize = new Vector2(1, 20), SizeFlagsVertical = Control.SizeFlags.ShrinkCenter });

        var clkCol = new VBoxContainer { SizeFlagsVertical = Control.SizeFlags.ShrinkCenter };
        clkCol.AddThemeConstantOverride("separation", -1);
        _clockTimeLabel = MakeLabel("02:30", 10, ColTextPrimary, bold: true);
        _clockTimeLabel.HorizontalAlignment = HorizontalAlignment.Right;
        _clockDateLabel = MakeLabel("26-12-2026", 8, ColTextMuted);
        _clockDateLabel.HorizontalAlignment = HorizontalAlignment.Right;
        clkCol.AddChild(_clockTimeLabel);
        clkCol.AddChild(_clockDateLabel);
        h.AddChild(clkCol);

        // Exit PC / Stand Up Button
        var exitBtn = new PanelContainer
        {
            CustomMinimumSize = new Vector2(66, 28),
            TooltipText = "Exit computer and stand up",
            MouseDefaultCursorShape = Control.CursorShape.PointingHand,
            MouseFilter = Control.MouseFilterEnum.Stop,
            SizeFlagsVertical = Control.SizeFlags.ShrinkCenter
        };
        var exNorm = MakeBox(new Color(0.11f, 0.14f, 0.21f, 1.0f), ColBorder, 1, 3, 8, 3, 8, 3);
        var exHov = MakeBox(new Color(0.48f, 0.15f, 0.19f, 1.0f), ColRed, 1, 3, 8, 3, 8, 3);
        exitBtn.AddThemeStyleboxOverride("panel", exNorm);
        AttachHoverStyle(exitBtn, exNorm, exHov);
        var exH = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        exH.AddThemeConstantOverride("separation", 5);
        var pwrTex = LoadTex("res://assets/ui/workstation/icon_power.png");
        if (pwrTex != null)
        {
            exH.AddChild(new TextureRect
            {
                Texture = pwrTex,
                CustomMinimumSize = new Vector2(13, 13),
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered,
                SizeFlagsVertical = Control.SizeFlags.ShrinkCenter,
                MouseFilter = Control.MouseFilterEnum.Ignore
            });
        }
        var exLbl = MakeLabel("Exit", 10, ColTextPrimary, bold: true);
        exLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
        exH.AddChild(exLbl);
        exitBtn.AddChild(exH);
        exitBtn.GuiInput += (InputEvent ev) =>
        {
            if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
                ExitComputer();
        };
        h.AddChild(exitBtn);

        return wrap;
    }

    private PanelContainer MakeTaskbarAppPill(string title, string iconPath, out ColorRect indicator, Action onClick)
    {
        var pill = new PanelContainer
        {
            CustomMinimumSize = new Vector2(0, 30),
            MouseDefaultCursorShape = Control.CursorShape.PointingHand,
            MouseFilter = Control.MouseFilterEnum.Stop,
            SizeFlagsVertical = Control.SizeFlags.ShrinkCenter
        };
        pill.AddThemeStyleboxOverride("panel", MakeBox(new Color(0.055f, 0.095f, 0.165f, 0.9f), new Color(0, 0, 0, 0), 0, 3, 10, 4, 10, 4));

        var v = new VBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        v.AddThemeConstantOverride("separation", 2);
        pill.AddChild(v);

        var h = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        h.AddThemeConstantOverride("separation", 6);
        v.AddChild(h);

        var tex = LoadTex(iconPath);
        if (tex != null)
        {
            h.AddChild(new TextureRect
            {
                Texture = tex,
                CustomMinimumSize = new Vector2(16, 16),
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered,
                SizeFlagsVertical = Control.SizeFlags.ShrinkCenter,
                MouseFilter = Control.MouseFilterEnum.Ignore
            });
        }
        var l = MakeLabel(title, 10, ColTextPrimary, bold: true);
        l.MouseFilter = Control.MouseFilterEnum.Ignore;
        h.AddChild(l);

        indicator = new ColorRect
        {
            Color = ColBorderBright,
            CustomMinimumSize = new Vector2(18, 2),
            SizeFlagsHorizontal = Control.SizeFlags.ShrinkCenter,
            Visible = false,
            MouseFilter = Control.MouseFilterEnum.Ignore
        };
        v.AddChild(indicator);

        pill.GuiInput += (InputEvent ev) =>
        {
            if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
                onClick?.Invoke();
        };
        return pill;
    }

    private Control BuildMonitorBottomBezel()
    {
        var row = new HBoxContainer { CustomMinimumSize = new Vector2(0, 18) };
        row.AddThemeConstantOverride("separation", 8);

        var led = new PanelContainer { CustomMinimumSize = new Vector2(7, 7), SizeFlagsVertical = Control.SizeFlags.ShrinkCenter };
        led.AddThemeStyleboxOverride("panel", MakeBox(ColGreen, ColGreen, 0, 4));
        row.AddChild(led);

        row.AddChild(MakeLabel("CIB-WS-103  ·  BUREAU SECURE TERMINAL", 10, ColTextSubtle));
        row.AddChild(new Control { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill });
        row.AddChild(MakeLabel("[ESC] CLOSE WINDOW / EXIT PC", 10, ColTextSubtle));
        return row;
    }

    private Control BuildSidebar()
    {
        var side = new PanelContainer { CustomMinimumSize = new Vector2(220, 0) };
        side.AddThemeStyleboxOverride("panel", MakeBox(ColSidebarBg, new Color(0.118f, 0.196f, 0.314f, 1.0f), 0, 0, 11, 10, 11, 10, borderRight: 1));

        var vbox = new VBoxContainer();
        vbox.AddThemeConstantOverride("separation", 8);
        side.AddChild(vbox);

        // CIB HQ Illustration Card
        var hqFrame = new PanelContainer();
        hqFrame.AddThemeStyleboxOverride("panel", MakeBox(new Color(0.028f, 0.051f, 0.094f, 1.0f), ColBorder, 1, 2, 3, 3, 3, 3));
        var hqTex = LoadTex("res://assets/ui/workstation/cib_hq_illustration.png");
        if (hqTex != null)
        {
            hqFrame.AddChild(new TextureRect
            {
                Texture = hqTex,
                CustomMinimumSize = new Vector2(190, 102),
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered
            });
        }
        vbox.AddChild(hqFrame);

        var brandBox = new VBoxContainer();
        brandBox.AddThemeConstantOverride("separation", 1);
        brandBox.AddChild(MakeLabel("CIB HQ SYSTEM", 11, Colors.White, bold: true));
        brandBox.AddChild(MakeLabel("UNIT: R-103 DETECTIVES", 9, ColInfoBlue));
        brandBox.AddChild(MakeLabel("OFFICER: DET. AARAV MEHRA", 9, ColTextMuted));
        vbox.AddChild(brandBox);

        vbox.AddChild(MakeDivider());
        vbox.AddChild(MakeLabel("NAVIGATION", 9, ColTextSubtle, bold: true));

        _navCardWrappers.Clear();
        _navAccentBars.Clear();
        _navTitleLabels.Clear();
        _navSubLabels.Clear();
        _navHovered.Clear();

        for (int i = 0; i < TabMeta.Length; i++)
        {
            int tabIdx = i;
            var wrap = new PanelContainer
            {
                CustomMinimumSize = new Vector2(0, 48),
                MouseDefaultCursorShape = Control.CursorShape.PointingHand,
                MouseFilter = Control.MouseFilterEnum.Stop
            };
            wrap.AddThemeStyleboxOverride("panel", MakeBox(new Color(0, 0, 0, 0), new Color(0, 0, 0, 0), 0, 2));

            var row = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            row.AddThemeConstantOverride("separation", 8);
            wrap.AddChild(row);

            var accent = new ColorRect
            {
                Color = ColBorderBright,
                CustomMinimumSize = new Vector2(3, 0),
                SizeFlagsVertical = Control.SizeFlags.ExpandFill,
                MouseFilter = Control.MouseFilterEnum.Ignore
            };
            row.AddChild(accent);

            var icTex = LoadTex(TabMeta[i].IconPath);
            if (icTex != null)
            {
                row.AddChild(new TextureRect
                {
                    Texture = icTex,
                    CustomMinimumSize = new Vector2(18, 18),
                    ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                    StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered,
                    SizeFlagsVertical = Control.SizeFlags.ShrinkCenter,
                    MouseFilter = Control.MouseFilterEnum.Ignore
                });
            }

            var textCol = new VBoxContainer
            {
                SizeFlagsVertical = Control.SizeFlags.ShrinkCenter,
                SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
                MouseFilter = Control.MouseFilterEnum.Ignore
            };
            textCol.AddThemeConstantOverride("separation", 1);

            var tLbl = MakeLabel(TabMeta[i].Title, 11, ColTextPrimary, bold: true);
            tLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
            var sLbl = MakeLabel(TabMeta[i].Sub, 9, ColTextSubtle);
            sLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
            textCol.AddChild(tLbl);
            textCol.AddChild(sLbl);
            row.AddChild(textCol);

            _navCardWrappers.Add(wrap);
            _navAccentBars.Add(accent);
            _navTitleLabels.Add(tLbl);
            _navSubLabels.Add(sLbl);
            _navHovered.Add(false);

            wrap.MouseEntered += () =>
            {
                _navHovered[tabIdx] = true;
                ApplyNavItemStyle(tabIdx, _state.ActiveTabIndex == tabIdx, true);
            };
            wrap.MouseExited += () =>
            {
                _navHovered[tabIdx] = false;
                ApplyNavItemStyle(tabIdx, _state.ActiveTabIndex == tabIdx, false);
            };
            wrap.GuiInput += (InputEvent ev) =>
            {
                if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
                    SwitchTab(tabIdx);
            };

            vbox.AddChild(wrap);
        }

        vbox.AddChild(new Control { SizeFlagsVertical = Control.SizeFlags.ExpandFill });
        vbox.AddChild(MakeDivider());

        var statusRow = new HBoxContainer();
        statusRow.AddThemeConstantOverride("separation", 6);
        var dot = new PanelContainer { CustomMinimumSize = new Vector2(7, 7), SizeFlagsVertical = Control.SizeFlags.ShrinkCenter };
        dot.AddThemeStyleboxOverride("panel", MakeBox(ColGreen, ColGreen, 0, 4));
        statusRow.AddChild(dot);
        statusRow.AddChild(MakeLabel("CIB LOCAL SERVER  ·  ONLINE", 9, ColTextSubtle));
        vbox.AddChild(statusRow);

        return side;
    }

    private Control BuildMainArea()
    {
        var mainWrap = new PanelContainer
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill
        };
        mainWrap.AddThemeStyleboxOverride("panel", MakeBox(ColContentBg, ColBorder, 0, 0, 14, 10, 14, 10));

        var mainVBox = new VBoxContainer();
        mainVBox.AddThemeConstantOverride("separation", 8);
        mainWrap.AddChild(mainVBox);

        var hdr = new HBoxContainer();
        hdr.AddThemeConstantOverride("separation", 8);
        var titleCol = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        titleCol.AddThemeConstantOverride("separation", 1);
        _pageTitleLabel = MakeLabel("CASE OVERVIEW", 13, Colors.White, bold: true);
        _pageSubtitleLabel = MakeLabel("", 9, ColTextMuted);
        titleCol.AddChild(_pageTitleLabel);
        titleCol.AddChild(_pageSubtitleLabel);
        hdr.AddChild(titleCol);

        var caseChip = MakeBadge($"CASE {_state.ActiveCase.CaseId}  ·  {_state.ActiveCase.Status}", ColAccentSoft, ColInfoBlue, ColBorderBright);
        caseChip.SizeFlagsVertical = Control.SizeFlags.ShrinkCenter;
        hdr.AddChild(caseChip);
        mainVBox.AddChild(hdr);
        mainVBox.AddChild(MakeDivider());

        var stack = new Control
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill
        };
        mainVBox.AddChild(stack);

        _tabContainers[0] = BuildTabOverview();
        _tabContainers[1] = BuildTabLeads();
        _tabContainers[2] = BuildTabEvidence();
        _tabContainers[3] = BuildTabLocations();

        for (int i = 0; i < 4; i++)
        {
            _tabContainers[i].SetAnchorsPreset(Control.LayoutPreset.FullRect);
            stack.AddChild(_tabContainers[i]);
        }

        return mainWrap;
    }

    // ------------------------------------------------------------------ Tab 0: Case Overview
    private Control BuildTabOverview()
    {
        var root = new VBoxContainer { ClipContents = true };
        root.AddThemeConstantOverride("separation", 7);

        // Active Case Banner
        var banner = MakePanel(ColPanelBg, ColBorder, 10, 6);
        var bRow = new HBoxContainer();
        bRow.AddThemeConstantOverride("separation", 8);
        banner.AddChild(bRow);

        var bLeft = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        bLeft.AddThemeConstantOverride("separation", 1);
        bLeft.AddChild(MakeLabel($"ACTIVE CASE:  {_state.ActiveCase.Title.ToUpperInvariant()}", 12, Colors.White, bold: true));
        bLeft.AddChild(MakeLabel(_state.ActiveCase.Subtitle, 9, ColInfoBlue));
        bRow.AddChild(bLeft);

        bRow.AddChild(MakeBadge($"ID: {_state.ActiveCase.CaseId}", ColPanelAltBg, ColTextPrimary, ColBorder, fontSize: 8));
        bRow.AddChild(MakeBadge(_state.ActiveCase.Status, ColGreenBg, ColGreen, ColGreen, fontSize: 8));
        bRow.AddChild(MakeBadge($"STAGE {_state.ActiveCase.StageIndex}/{_state.ActiveCase.TotalStages}", ColAccentSoft, ColInfoBlue, ColBorderBright, fontSize: 8));
        root.AddChild(banner);

        var cols = new HBoxContainer { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        cols.AddThemeConstantOverride("separation", 8);
        root.AddChild(cols);

        // Left Column (Case Summary + Persons of Interest)
        var leftCol = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill, SizeFlagsStretchRatio = 2.08f };
        leftCol.AddThemeConstantOverride("separation", 7);
        cols.AddChild(leftCol);

        var sumPanel = MakePanel(ColPanelBg, ColBorder, 10, 7);
        var sumV = new VBoxContainer();
        sumV.AddThemeConstantOverride("separation", 5);
        sumPanel.AddChild(sumV);

        sumV.AddChild(MakeSectionTitle("CASE SUMMARY"));
        sumV.AddChild(MakeLabel(_state.ActiveCase.Description, 9, ColTextMuted, wrap: true));

        var metaGrid = new GridContainer { Columns = 2, SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        metaGrid.AddThemeConstantOverride("h_separation", 14);
        metaGrid.AddThemeConstantOverride("v_separation", 4);
        metaGrid.AddChild(MakeMetaPair("VICTIM", _state.ActiveCase.Victim));
        metaGrid.AddChild(MakeMetaPair("CRIME SCENE", _state.ActiveCase.CrimeScene));
        metaGrid.AddChild(MakeMetaPair("LEAD OFFICER", _state.ActiveCase.LeadInvestigator));
        metaGrid.AddChild(MakeMetaPair("DEADLINE", _state.ActiveCase.TimeWindow));
        sumV.AddChild(metaGrid);
        leftCol.AddChild(sumPanel);

        // Persons of Interest Panel
        var suspPanel = MakePanel(ColPanelBg, ColBorder, 10, 7);
        suspPanel.SizeFlagsVertical = Control.SizeFlags.ExpandFill;
        var suspV = new VBoxContainer();
        suspV.AddThemeConstantOverride("separation", 6);
        suspPanel.AddChild(suspV);

        suspV.AddChild(MakeSectionTitle("PERSONS OF INTEREST (3)"));

        var cardRow = new HBoxContainer();
        cardRow.AddThemeConstantOverride("separation", 7);
        _suspectCards.Clear();
        int sIdx = 1;
        foreach (var s in _state.Suspects)
        {
            string sid = s.SuspectId;
            string bureauId = $"ID: S-0{sIdx++}";
            var card = new PanelContainer
            {
                SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
                MouseDefaultCursorShape = Control.CursorShape.PointingHand,
                MouseFilter = Control.MouseFilterEnum.Stop
            };
            card.AddThemeStyleboxOverride("panel", MakeBox(ColPanelAltBg, ColBorder, 1, 2, 5, 5, 5, 5));

            var cv = new VBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            cv.AddThemeConstantOverride("separation", 3);
            card.AddChild(cv);

            var imgBorder = new PanelContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            imgBorder.AddThemeStyleboxOverride("panel", MakeBox(ColSidebarBg, ColBorder, 1, 1, 1, 1, 1, 1));
            var tex = LoadTex(s.PortraitPath);
            if (tex != null)
            {
                imgBorder.AddChild(new TextureRect
                {
                    Texture = tex,
                    CustomMinimumSize = new Vector2(0, 84),
                    ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                    StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered,
                    MouseFilter = Control.MouseFilterEnum.Ignore
                });
            }
            cv.AddChild(imgBorder);

            var nameRow = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            var nameLbl = MakeLabel(s.Name, 10, Colors.White, bold: true);
            nameLbl.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
            nameLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
            var idTag = MakeLabel(bureauId, 8, ColInfoBlue, bold: true);
            idTag.SizeFlagsVertical = Control.SizeFlags.ShrinkCenter;
            idTag.MouseFilter = Control.MouseFilterEnum.Ignore;
            nameRow.AddChild(nameLbl);
            nameRow.AddChild(idTag);
            cv.AddChild(nameRow);

            var occLbl = MakeLabel($"{s.Occupation} · Age {s.Age}", 8, ColTextMuted);
            occLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
            cv.AddChild(occLbl);

            var badge = MakeBadge(
                s.Interviewed ? "INTERVIEWED" : "PENDING",
                s.Interviewed ? ColGreenBg : ColAmberBg,
                s.Interviewed ? ColGreen : ColAmber,
                s.Interviewed ? ColGreen : ColAmber,
                fontSize: 8);
            badge.MouseFilter = Control.MouseFilterEnum.Ignore;
            cv.AddChild(badge);

            card.MouseEntered += () =>
            {
                if (_state.SelectedSuspectId != sid)
                    card.AddThemeStyleboxOverride("panel", MakeBox(ColRowHoverBg, ColBorderBright, 1, 2, 5, 5, 5, 5));
            };
            card.MouseExited += RefreshOverviewSuspectSelection;
            card.GuiInput += (InputEvent ev) =>
            {
                if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
                {
                    _state.SelectedSuspectId = sid;
                    RefreshOverviewSuspectSelection();
                }
            };

            _suspectCards[sid] = card;
            cardRow.AddChild(card);
        }
        suspV.AddChild(cardRow);

        var selBox = MakePanel(ColPanelAltBg, ColBorder, 8, 5);
        selBox.SizeFlagsVertical = Control.SizeFlags.ExpandFill;
        var selV = new VBoxContainer();
        selV.AddThemeConstantOverride("separation", 2);
        selBox.AddChild(selV);

        var selTop = new HBoxContainer();
        _selectedSuspectName = MakeLabel("", 10, Colors.White, bold: true);
        _selectedSuspectStatus = MakeLabel("", 8, ColInfoBlue, bold: true);
        selTop.AddChild(_selectedSuspectName);
        selTop.AddChild(new Control { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill });
        selTop.AddChild(_selectedSuspectStatus);
        selV.AddChild(selTop);

        _selectedSuspectMeta = MakeLabel("", 8, ColInfoBlue);
        _selectedSuspectDesc = MakeLabel("", 9, ColTextMuted, wrap: true);
        selV.AddChild(_selectedSuspectMeta);
        selV.AddChild(_selectedSuspectDesc);
        suspV.AddChild(selBox);

        leftCol.AddChild(suspPanel);

        // Right Column (Progress + Stage 3 Brief)
        var rightCol = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill, SizeFlagsStretchRatio = 1.0f };
        rightCol.AddThemeConstantOverride("separation", 7);
        cols.AddChild(rightCol);

        var progPanel = MakePanel(ColPanelBg, ColBorder, 10, 8);
        var progV = new VBoxContainer();
        progV.AddThemeConstantOverride("separation", 7);
        progPanel.AddChild(progV);

        progV.AddChild(MakeSectionTitle("INVESTIGATION PROGRESS"));

        var pctRow = new HBoxContainer();
        _overviewPctLabel = MakeLabel("59%", 26, Colors.White, bold: true);
        pctRow.AddChild(_overviewPctLabel);
        var pctSub = MakeLabel("CASE\nCOMPLETE", 8, ColTextSubtle, bold: true);
        pctSub.SizeFlagsVertical = Control.SizeFlags.ShrinkCenter;
        pctRow.AddChild(new Control { CustomMinimumSize = new Vector2(8, 0) });
        pctRow.AddChild(pctSub);
        progV.AddChild(pctRow);

        _overviewProgressBar = new ProgressBar
        {
            CustomMinimumSize = new Vector2(0, 9),
            ShowPercentage = false,
            MinValue = 0,
            MaxValue = 100
        };
        _overviewProgressBar.AddThemeStyleboxOverride("background", MakeBox(ColSidebarBg, ColBorder, 1, 2));
        _overviewProgressBar.AddThemeStyleboxOverride("fill", MakeBox(ColAccent, ColBorderBright, 0, 2));
        progV.AddChild(_overviewProgressBar);

        progV.AddChild(MakeDivider());
        progV.AddChild(MakeStatRow("Case Progress", out _statProgressVal));
        progV.AddChild(MakeStatRow("Suspects", out _statSuspectsVal));
        progV.AddChild(MakeStatRow("Evidence Collected", out _statEvidenceVal));
        progV.AddChild(MakeStatRow("Pending Leads", out _statLeadsVal));
        progV.AddChild(MakeStatRow("Unlocked Locations", out _statLocationsVal));
        rightCol.AddChild(progPanel);

        var stagePanel = MakePanel(ColPanelBg, ColBorder, 10, 8);
        stagePanel.SizeFlagsVertical = Control.SizeFlags.ExpandFill;
        var stageV = new VBoxContainer();
        stageV.AddThemeConstantOverride("separation", 5);
        stagePanel.AddChild(stageV);

        stageV.AddChild(MakeSectionTitle($"STAGE {_state.ActiveCase.StageIndex} BRIEF"));
        stageV.AddChild(MakeLabel(_state.ActiveCase.StageTitle.ToUpperInvariant(), 10, ColInfoBlue, bold: true));
        stageV.AddChild(MakeLabel(_state.ActiveCase.StageDescription, 9, ColTextMuted, wrap: true));
        stageV.AddChild(new Control { SizeFlagsVertical = Control.SizeFlags.ExpandFill });
        stageV.AddChild(MakeDivider());
        stageV.AddChild(MakeLabel("FILE REF: CASE-001  ·  SYNCED", 8, ColTextSubtle));
        rightCol.AddChild(stagePanel);

        return root;
    }

    // ------------------------------------------------------------------ Tab 1: Leads & Objectives
    private Control BuildTabLeads()
    {
        var host = new Control();
        _customLeadsMount = new Control { Visible = false };
        _customLeadsMount.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        host.AddChild(_customLeadsMount);

        var root = new VBoxContainer();
        root.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        root.AddThemeConstantOverride("separation", 8);
        _defaultLeadsRoot = root;
        host.AddChild(root);

        var topBar = MakePanel(ColPanelBg, ColBorder, 12, 7);
        var topRow = new HBoxContainer();
        topRow.AddThemeConstantOverride("separation", 10);
        _leadsSummaryLabel = MakeLabel("", 10, Colors.White, bold: true);
        topRow.AddChild(_leadsSummaryLabel);
        topRow.AddChild(new Control { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill });
        topRow.AddChild(MakeBadge("BUREAU LEADS REGISTRY", ColPanelAltBg, ColInfoBlue, ColBorder, fontSize: 8));
        topBar.AddChild(topRow);
        root.AddChild(topBar);

        var cols = new HBoxContainer { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        cols.AddThemeConstantOverride("separation", 8);
        root.AddChild(cols);

        var listPanel = MakePanel(ColPanelBg, ColBorder, 10, 8);
        listPanel.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        listPanel.SizeFlagsStretchRatio = 1.45f;
        var scroll = new ScrollContainer
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled
        };
        _leadsListBox = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        _leadsListBox.AddThemeConstantOverride("separation", 5);
        scroll.AddChild(_leadsListBox);
        listPanel.AddChild(scroll);
        cols.AddChild(listPanel);

        var detailPanel = MakePanel(ColPanelBg, ColBorder, 12, 10);
        detailPanel.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        detailPanel.SizeFlagsStretchRatio = 1.0f;
        var dv = new VBoxContainer();
        dv.AddThemeConstantOverride("separation", 7);
        detailPanel.AddChild(dv);

        dv.AddChild(MakeSectionTitle("SELECTED LEAD DETAILS"));
        _leadDetailTitle = MakeLabel("", 12, Colors.White, bold: true, wrap: true);
        dv.AddChild(_leadDetailTitle);

        var badges = new HBoxContainer();
        badges.AddThemeConstantOverride("separation", 6);
        _leadDetailPriority = MakeLabel("", 8, ColAmber, bold: true);
        _leadDetailStatus = MakeLabel("", 8, ColInfoBlue, bold: true);
        badges.AddChild(WrapMiniChip(_leadDetailPriority, ColAmberBg, ColAmber));
        badges.AddChild(WrapMiniChip(_leadDetailStatus, ColAccentSoft, ColBorderBright));
        dv.AddChild(badges);

        dv.AddChild(MakeDivider());
        dv.AddChild(MakeDynamicMetaRow("CATEGORY", out _leadDetailCategory));
        dv.AddChild(MakeDynamicMetaRow("RELATED TARGET", out _leadDetailTarget));
        dv.AddChild(MakeDivider());
        dv.AddChild(MakeLabel("INVESTIGATION BRIEF", 9, ColTextSubtle, bold: true));
        _leadDetailDesc = MakeLabel("", 10, ColTextMuted, wrap: true);
        dv.AddChild(_leadDetailDesc);
        dv.AddChild(new Control { SizeFlagsVertical = Control.SizeFlags.ExpandFill });

        _leadToggleBtn = MakeActionButton("Mark Objective Completed");
        _leadToggleBtn.Pressed += () => _state.ToggleLeadCompleted(_state.SelectedLeadId);
        dv.AddChild(_leadToggleBtn);
        cols.AddChild(detailPanel);

        return host;
    }

    // ------------------------------------------------------------------ Tab 2: Evidence & Timeline
    private Control BuildTabEvidence()
    {
        var host = new Control();
        _customEvidenceMount = new Control { Visible = false };
        _customEvidenceMount.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        host.AddChild(_customEvidenceMount);

        var root = new VBoxContainer();
        root.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        root.AddThemeConstantOverride("separation", 8);
        _defaultEvidenceRoot = root;
        host.AddChild(root);

        var subRow = new HBoxContainer();
        subRow.AddThemeConstantOverride("separation", 8);
        _evSubTabArchiveBtn = new Button { Text = "Evidence Archive (12)", CustomMinimumSize = new Vector2(180, 30), FocusMode = Control.FocusModeEnum.None, MouseDefaultCursorShape = Control.CursorShape.PointingHand };
        _evSubTabArchiveBtn.Pressed += () => SwitchEvidenceSubTab(0);
        _evSubTabTimelineBtn = new Button { Text = "Case Timeline (15)", CustomMinimumSize = new Vector2(170, 30), FocusMode = Control.FocusModeEnum.None, MouseDefaultCursorShape = Control.CursorShape.PointingHand };
        _evSubTabTimelineBtn.Pressed += () => SwitchEvidenceSubTab(1);
        subRow.AddChild(_evSubTabArchiveBtn);
        subRow.AddChild(_evSubTabTimelineBtn);
        subRow.AddChild(new Control { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill });
        subRow.AddChild(MakeBadge("EVIDENCE ARCHIVE v4.2", ColPanelAltBg, ColInfoBlue, ColBorder, fontSize: 8));
        root.AddChild(subRow);

        var subStack = new Control { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        root.AddChild(subStack);

        var arch = new HBoxContainer();
        arch.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        arch.AddThemeConstantOverride("separation", 8);
        _evArchivePane = arch;
        subStack.AddChild(arch);

        var listPanel = MakePanel(ColPanelBg, ColBorder, 10, 8);
        listPanel.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        listPanel.SizeFlagsStretchRatio = 1.3f;
        var archScroll = new ScrollContainer
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled
        };
        _cluesListBox = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        _cluesListBox.AddThemeConstantOverride("separation", 4);
        archScroll.AddChild(_cluesListBox);
        listPanel.AddChild(archScroll);
        arch.AddChild(listPanel);

        var detailPanel = MakePanel(ColPanelBg, ColBorder, 12, 10);
        detailPanel.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        detailPanel.SizeFlagsStretchRatio = 1.0f;
        var dv = new VBoxContainer();
        dv.AddThemeConstantOverride("separation", 7);
        detailPanel.AddChild(dv);

        dv.AddChild(MakeSectionTitle("EVIDENCE RECORD INSPECTION"));
        _clueDetailTitle = MakeLabel("", 12, Colors.White, bold: true, wrap: true);
        dv.AddChild(_clueDetailTitle);
        _clueDetailBadge = MakeLabel("", 8, ColGreen, bold: true);
        dv.AddChild(WrapMiniChip(_clueDetailBadge, ColGreenBg, ColGreen));
        dv.AddChild(MakeDivider());
        dv.AddChild(MakeDynamicMetaRow("CATEGORY", out _clueDetailType));
        dv.AddChild(MakeDynamicMetaRow("SOURCE", out _clueDetailSource));
        dv.AddChild(MakeDynamicMetaRow("LOGGED AT", out _clueDetailDate));
        dv.AddChild(MakeDivider());
        dv.AddChild(MakeLabel("DESCRIPTION", 9, ColTextSubtle, bold: true));
        _clueDetailDesc = MakeLabel("", 10, ColTextMuted, wrap: true);
        dv.AddChild(_clueDetailDesc);
        dv.AddChild(new Control { SizeFlagsVertical = Control.SizeFlags.ExpandFill });
        arch.AddChild(detailPanel);

        var tlPanel = MakePanel(ColPanelBg, ColBorder, 10, 8);
        tlPanel.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        _evTimelinePane = tlPanel;
        subStack.AddChild(tlPanel);

        var tlScroll = new ScrollContainer
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled
        };
        _timelineListBox = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        _timelineListBox.AddThemeConstantOverride("separation", 5);
        tlScroll.AddChild(_timelineListBox);
        tlPanel.AddChild(tlScroll);

        StyleSubTabButton(_evSubTabArchiveBtn, true);
        StyleSubTabButton(_evSubTabTimelineBtn, false);
        return host;
    }

    // ------------------------------------------------------------------ Tab 3: Locations (Display-Only)
    private Control BuildTabLocations()
    {
        var root = new VBoxContainer();
        root.AddThemeConstantOverride("separation", 8);

        var notice = MakePanel(new Color(0.086f, 0.133f, 0.212f, 1.0f), ColBorderBright, 12, 7);
        var nRow = new HBoxContainer();
        nRow.AddThemeConstantOverride("separation", 8);
        nRow.AddChild(MakeLabel("INFO", 9, ColInfoBlue, bold: true));
        nRow.AddChild(MakeLabel("Direct fast-travel is deferred in this phase. Exit the workstation and walk via the CIB Corridor.", 10, ColTextPrimary));
        notice.AddChild(nRow);
        root.AddChild(notice);

        var cols = new HBoxContainer { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        cols.AddThemeConstantOverride("separation", 8);
        root.AddChild(cols);

        var listPanel = MakePanel(ColPanelBg, ColBorder, 10, 8);
        listPanel.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        listPanel.SizeFlagsStretchRatio = 1.35f;
        var scroll = new ScrollContainer
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled
        };
        _locationsListBox = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        _locationsListBox.AddThemeConstantOverride("separation", 5);
        scroll.AddChild(_locationsListBox);
        listPanel.AddChild(scroll);
        cols.AddChild(listPanel);

        var detailPanel = MakePanel(ColPanelBg, ColBorder, 12, 10);
        detailPanel.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        detailPanel.SizeFlagsStretchRatio = 1.0f;
        var dv = new VBoxContainer();
        dv.AddThemeConstantOverride("separation", 7);
        detailPanel.AddChild(dv);

        dv.AddChild(MakeSectionTitle("LOCATION CLEARANCE RECORD"));
        _locDetailCode = MakeLabel("", 9, ColInfoBlue, bold: true);
        _locDetailTitle = MakeLabel("", 13, Colors.White, bold: true, wrap: true);
        _locDetailStatus = MakeLabel("", 8, ColGreen, bold: true);
        dv.AddChild(_locDetailCode);
        dv.AddChild(_locDetailTitle);
        dv.AddChild(WrapMiniChip(_locDetailStatus, ColPanelAltBg, ColBorder));
        dv.AddChild(MakeDivider());
        dv.AddChild(MakeDynamicMetaRow("DEPARTMENT", out _locDetailCategory));
        dv.AddChild(MakeDivider());
        dv.AddChild(MakeLabel("DESCRIPTION", 9, ColTextSubtle, bold: true));
        _locDetailDesc = MakeLabel("", 10, ColTextMuted, wrap: true);
        dv.AddChild(_locDetailDesc);
        dv.AddChild(MakeLabel("ACCESS / UNLOCK REQUIREMENT", 9, ColTextSubtle, bold: true));
        var reqBox = MakePanel(ColPanelAltBg, ColBorder, 8, 6);
        _locDetailReq = MakeLabel("", 10, ColTextPrimary, wrap: true);
        reqBox.AddChild(_locDetailReq);
        dv.AddChild(reqBox);
        dv.AddChild(new Control { SizeFlagsVertical = Control.SizeFlags.ExpandFill });

        var deferredBtn = new Button
        {
            Text = "Navigate to Location — Deferred",
            CustomMinimumSize = new Vector2(0, 32),
            Disabled = true,
            FocusMode = Control.FocusModeEnum.None
        };
        deferredBtn.AddThemeStyleboxOverride("disabled", MakeBox(ColSidebarBg, ColBorder, 1, 2));
        deferredBtn.AddThemeColorOverride("font_disabled_color", ColTextSubtle);
        deferredBtn.AddThemeFontSizeOverride("font_size", 10);
        dv.AddChild(deferredBtn);

        cols.AddChild(detailPanel);
        return root;
    }

    // ------------------------------------------------------------------ Dynamic Refresh
    public void RefreshAllDynamicViews()
    {
        if (!_built || _state == null)
            return;
        RefreshOverviewStats();
        RefreshOverviewSuspectSelection();
        RefreshLeadsListAndDetail();
        RefreshEvidenceAndTimeline();
        RefreshLocationsListAndDetail();
    }

    private void RefreshOverviewStats()
    {
        int pct = _state.GetProgressPercent();
        if (_overviewPctLabel != null) _overviewPctLabel.Text = $"{pct}%";
        if (_overviewProgressBar != null) _overviewProgressBar.Value = pct;
        if (_statProgressVal != null) _statProgressVal.Text = $"{pct}%";
        if (_statSuspectsVal != null) _statSuspectsVal.Text = $"{_state.Suspects.Count} ({_state.GetInterviewedSuspectCount()} interviewed)";
        if (_statEvidenceVal != null) _statEvidenceVal.Text = $"{_state.GetCollectedClueCount()} / {_state.Clues.Count}";
        if (_statLeadsVal != null) _statLeadsVal.Text = $"{_state.GetPendingLeadCount()} active";
        if (_statLocationsVal != null) _statLocationsVal.Text = $"{_state.GetUnlockedLocationCount()} / {_state.Locations.Count}";
    }

    private void RefreshOverviewSuspectSelection()
    {
        var sel = _state.GetSuspect(_state.SelectedSuspectId);
        if (sel == null)
            return;
        _state.SelectedSuspectId = sel.SuspectId;
        foreach (var (sid, card) in _suspectCards)
        {
            bool active = (sid == sel.SuspectId);
            card.AddThemeStyleboxOverride("panel", MakeBox(
                active ? ColAccentSoft : ColPanelAltBg,
                active ? ColBorderBright : ColBorder,
                active ? 2 : 1, 2, 5, 5, 5, 5));
        }
        _selectedSuspectName.Text = sel.Name;
        _selectedSuspectStatus.Text = sel.Interviewed ? "INTERVIEWED" : "INTERVIEW PENDING";
        _selectedSuspectStatus.AddThemeColorOverride("font_color", sel.Interviewed ? ColGreen : ColAmber);
        _selectedSuspectMeta.Text = $"{sel.Occupation}  ·  Age {sel.Age}  ·  {sel.RelationshipToVictim}";
        _selectedSuspectDesc.Text = sel.PublicDescription;
    }

    private void RefreshLeadsListAndDetail()
    {
        if (_leadsListBox == null)
            return;
        foreach (Node c in _leadsListBox.GetChildren()) c.QueueFree();

        int pendingCount = _state.GetPendingLeadCount();
        int doneCount = _state.GetCompletedLeadCount();
        _leadsSummaryLabel.Text = $"PENDING LEADS: {pendingCount}    ·    COMPLETED OBJECTIVES: {doneCount}";

        var sel = _state.GetLead(_state.SelectedLeadId);
        if (sel != null) _state.SelectedLeadId = sel.LeadId;

        AddGroupHeader(_leadsListBox, $"PENDING LEADS ({pendingCount})", ColAmber);
        foreach (var lead in _state.Leads.Where(l => !l.Completed))
            _leadsListBox.AddChild(MakeLeadRow(lead, sel?.LeadId == lead.LeadId));

        _leadsListBox.AddChild(new Control { CustomMinimumSize = new Vector2(0, 4) });
        AddGroupHeader(_leadsListBox, $"COMPLETED OBJECTIVES ({doneCount})", ColGreen);
        foreach (var lead in _state.Leads.Where(l => l.Completed))
            _leadsListBox.AddChild(MakeLeadRow(lead, sel?.LeadId == lead.LeadId));

        if (sel != null)
        {
            _leadDetailTitle.Text = sel.Title;
            _leadDetailPriority.Text = $"PRIORITY: {sel.Priority}";
            _leadDetailPriority.AddThemeColorOverride("font_color", sel.Priority == "HIGH" ? ColAmber : ColInfoBlue);
            _leadDetailStatus.Text = sel.Status;
            _leadDetailStatus.AddThemeColorOverride("font_color", sel.Completed ? ColGreen : ColInfoBlue);
            _leadDetailCategory.Text = sel.Category;
            _leadDetailTarget.Text = sel.RelatedTarget;
            _leadDetailDesc.Text = sel.Detail;
            _leadToggleBtn.Text = sel.Completed ? "Reopen Lead" : "Mark Objective Completed";
        }
    }

    private Control MakeLeadRow(WorkstationState.LeadEntry lead, bool selected)
    {
        var row = new PanelContainer
        {
            MouseDefaultCursorShape = Control.CursorShape.PointingHand,
            MouseFilter = Control.MouseFilterEnum.Stop
        };
        var normBox = MakeBox(selected ? ColAccentSoft : ColPanelAltBg, selected ? ColBorderBright : ColBorder, 1, 2, 10, 6, 10, 6);
        row.AddThemeStyleboxOverride("panel", normBox);
        if (!selected)
            AttachHoverStyle(row, normBox, MakeBox(ColRowHoverBg, ColBorderBright, 1, 2, 10, 6, 10, 6));

        var h = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        h.AddThemeConstantOverride("separation", 8);
        row.AddChild(h);

        var check = MakeLabel(lead.Completed ? "[✓]" : "[  ]", 10, lead.Completed ? ColGreen : ColTextSubtle, bold: true);
        check.MouseFilter = Control.MouseFilterEnum.Ignore;
        h.AddChild(check);

        var title = MakeLabel(lead.Title, 10, lead.Completed ? ColTextMuted : ColTextPrimary, wrap: true);
        title.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        title.MouseFilter = Control.MouseFilterEnum.Ignore;
        h.AddChild(title);

        var prLbl = MakeLabel(lead.Completed ? "DONE" : lead.Priority, 8,
            lead.Completed ? ColGreen : (lead.Priority == "HIGH" ? ColAmber : ColInfoBlue), bold: true);
        prLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
        prLbl.SizeFlagsVertical = Control.SizeFlags.ShrinkCenter;
        h.AddChild(prLbl);

        string lid = lead.LeadId;
        row.GuiInput += (InputEvent ev) =>
        {
            if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
            {
                _state.SelectedLeadId = lid;
                RefreshLeadsListAndDetail();
            }
        };
        return row;
    }

    private void RefreshEvidenceAndTimeline()
    {
        if (_cluesListBox == null || _timelineListBox == null)
            return;

        int collectedCount = _state.GetCollectedClueCount();
        int availCount = _state.GetAvailableClueCount();
        _evSubTabArchiveBtn.Text = $"Evidence Archive ({collectedCount})";
        _evSubTabTimelineBtn.Text = $"Case Timeline ({_state.TimelineEvents.Count})";

        foreach (Node c in _cluesListBox.GetChildren()) c.QueueFree();
        var sel = _state.GetClue(_state.SelectedClueId);
        if (sel != null) _state.SelectedClueId = sel.ClueId;

        AddGroupHeader(_cluesListBox, $"COLLECTED EVIDENCE ({collectedCount})", ColGreen);
        foreach (var clue in _state.Clues.Where(c => c.Collected))
            _cluesListBox.AddChild(MakeClueRow(clue, sel?.ClueId == clue.ClueId));

        _cluesListBox.AddChild(new Control { CustomMinimumSize = new Vector2(0, 4) });
        AddGroupHeader(_cluesListBox, $"PENDING COLLECTION ({availCount})", ColAmber);
        foreach (var clue in _state.Clues.Where(c => !c.Collected))
            _cluesListBox.AddChild(MakeClueRow(clue, sel?.ClueId == clue.ClueId));

        if (sel != null)
        {
            _clueDetailTitle.Text = sel.Title;
            _clueDetailBadge.Text = sel.Collected ? "COLLECTED · VERIFIED" : "PENDING COLLECTION";
            _clueDetailBadge.AddThemeColorOverride("font_color", sel.Collected ? ColGreen : ColAmber);
            _clueDetailType.Text = sel.ClueType.Replace("_", " ").ToUpperInvariant();
            _clueDetailSource.Text = sel.Source;
            _clueDetailDate.Text = sel.DiscoveredAt;
            _clueDetailDesc.Text = sel.Description;
        }

        foreach (Node c in _timelineListBox.GetChildren()) c.QueueFree();
        foreach (var ev in _state.TimelineEvents)
        {
            var card = MakePanel(ColPanelAltBg, ColBorder, 10, 6);
            var h = new HBoxContainer();
            h.AddThemeConstantOverride("separation", 10);
            card.AddChild(h);

            var timeCol = new VBoxContainer { CustomMinimumSize = new Vector2(168, 0) };
            timeCol.AddThemeConstantOverride("separation", 2);
            timeCol.AddChild(MakeLabel(ev.TimeText, 9, Colors.White, bold: true, wrap: true));
            Color cCol = ev.Certainty == "ESTIMATED" ? ColGreen : (ev.Certainty == "UNVERIFIED" ? ColRed : (ev.Certainty == "APPROXIMATE" ? ColInfoBlue : ColAmber));
            timeCol.AddChild(MakeLabel(ev.Certainty, 8, cCol, bold: true));
            h.AddChild(timeCol);

            h.AddChild(new ColorRect { Color = ColBorder, CustomMinimumSize = new Vector2(1, 0), SizeFlagsVertical = Control.SizeFlags.ExpandFill });

            var body = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
            body.AddThemeConstantOverride("separation", 2);
            body.AddChild(MakeLabel(ev.Description, 9, ColTextPrimary, wrap: true));
            body.AddChild(MakeLabel($"INVOLVED: {ev.InvolvedLabels}", 8, ColTextSubtle));
            h.AddChild(body);

            _timelineListBox.AddChild(card);
        }
    }

    private Control MakeClueRow(WorkstationState.ClueEntry clue, bool selected)
    {
        var row = new PanelContainer
        {
            MouseDefaultCursorShape = Control.CursorShape.PointingHand,
            MouseFilter = Control.MouseFilterEnum.Stop
        };
        var normBox = MakeBox(selected ? ColAccentSoft : ColPanelAltBg, selected ? ColBorderBright : ColBorder, 1, 2, 10, 5, 10, 5);
        row.AddThemeStyleboxOverride("panel", normBox);
        if (!selected)
            AttachHoverStyle(row, normBox, MakeBox(ColRowHoverBg, ColBorderBright, 1, 2, 10, 5, 10, 5));

        var h = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        h.AddThemeConstantOverride("separation", 8);
        row.AddChild(h);

        var idLbl = MakeLabel(clue.ClueId.Replace("clue_", "EV-"), 9, clue.Collected ? ColInfoBlue : ColAmber, bold: true);
        idLbl.CustomMinimumSize = new Vector2(46, 0);
        idLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
        h.AddChild(idLbl);

        var title = MakeLabel(clue.Title, 10, clue.Collected ? ColTextPrimary : ColTextMuted, wrap: true);
        title.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        title.MouseFilter = Control.MouseFilterEnum.Ignore;
        h.AddChild(title);

        var typeLbl = MakeLabel(clue.ClueType.Split('_')[0].ToUpperInvariant(), 8, ColTextSubtle);
        typeLbl.SizeFlagsVertical = Control.SizeFlags.ShrinkCenter;
        typeLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
        h.AddChild(typeLbl);

        string cid = clue.ClueId;
        row.GuiInput += (InputEvent ev) =>
        {
            if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
            {
                _state.SelectedClueId = cid;
                RefreshEvidenceAndTimeline();
            }
        };
        return row;
    }

    private void RefreshLocationsListAndDetail()
    {
        if (_locationsListBox == null)
            return;
        foreach (Node c in _locationsListBox.GetChildren()) c.QueueFree();

        var sel = _state.GetLocation(_state.SelectedLocationId);
        if (sel != null) _state.SelectedLocationId = sel.LocationId;

        AddGroupHeader(_locationsListBox, $"UNLOCKED LOCATIONS ({_state.GetUnlockedLocationCount()})", ColGreen);
        foreach (var loc in _state.Locations.Where(l => l.Unlocked))
            _locationsListBox.AddChild(MakeLocationRow(loc, sel?.LocationId == loc.LocationId));

        _locationsListBox.AddChild(new Control { CustomMinimumSize = new Vector2(0, 4) });
        AddGroupHeader(_locationsListBox, $"LOCKED DESTINATIONS ({_state.GetLockedLocationCount()})", ColRed);
        foreach (var loc in _state.Locations.Where(l => !l.Unlocked))
            _locationsListBox.AddChild(MakeLocationRow(loc, sel?.LocationId == loc.LocationId));

        if (sel != null)
        {
            _locDetailCode.Text = $"SECTOR CODE:  {sel.RoomCode}";
            _locDetailTitle.Text = sel.Name;
            _locDetailStatus.Text = sel.IsCurrent ? "CURRENT LOCATION" : (sel.Unlocked ? "UNLOCKED · ACCESSIBLE" : "LOCKED · RESTRICTED");
            _locDetailStatus.AddThemeColorOverride("font_color", sel.IsCurrent ? ColInfoBlue : (sel.Unlocked ? ColGreen : ColRed));
            _locDetailCategory.Text = sel.Category;
            _locDetailDesc.Text = sel.Description;
            _locDetailReq.Text = sel.UnlockRequirement;
        }
    }

    private Control MakeLocationRow(WorkstationState.LocationEntry loc, bool selected)
    {
        var row = new PanelContainer
        {
            MouseDefaultCursorShape = Control.CursorShape.PointingHand,
            MouseFilter = Control.MouseFilterEnum.Stop
        };
        var normBox = MakeBox(selected ? ColAccentSoft : ColPanelAltBg, selected ? ColBorderBright : ColBorder, 1, 2, 10, 7, 10, 7);
        row.AddThemeStyleboxOverride("panel", normBox);
        if (!selected)
            AttachHoverStyle(row, normBox, MakeBox(ColRowHoverBg, ColBorderBright, 1, 2, 10, 7, 10, 7));

        var h = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        h.AddThemeConstantOverride("separation", 10);
        row.AddChild(h);

        var codeLbl = MakeLabel(loc.RoomCode, 10, loc.Unlocked ? ColInfoBlue : ColTextSubtle, bold: true);
        codeLbl.CustomMinimumSize = new Vector2(54, 0);
        codeLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
        h.AddChild(codeLbl);

        var nameCol = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill, MouseFilter = Control.MouseFilterEnum.Ignore };
        nameCol.AddThemeConstantOverride("separation", 1);
        var nLbl = MakeLabel(loc.Name, 10, loc.Unlocked ? Colors.White : ColTextMuted, bold: true);
        var cLbl = MakeLabel(loc.Category, 8, ColTextSubtle);
        nLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
        cLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
        nameCol.AddChild(nLbl);
        nameCol.AddChild(cLbl);
        h.AddChild(nameCol);

        string badgeTxt = loc.IsCurrent ? "CURRENT" : (loc.Unlocked ? "OPEN" : "LOCKED");
        Color badgeCol = loc.IsCurrent ? ColInfoBlue : (loc.Unlocked ? ColGreen : ColRed);
        var stLbl = MakeLabel(badgeTxt, 8, badgeCol, bold: true);
        stLbl.SizeFlagsVertical = Control.SizeFlags.ShrinkCenter;
        stLbl.MouseFilter = Control.MouseFilterEnum.Ignore;
        h.AddChild(stLbl);

        string id = loc.LocationId;
        row.GuiInput += (InputEvent ev) =>
        {
            if (ev is InputEventMouseButton mb && mb.Pressed && mb.ButtonIndex == MouseButton.Left)
            {
                _state.SelectedLocationId = id;
                RefreshLocationsListAndDetail();
            }
        };
        return row;
    }

    // ------------------------------------------------------------------ Helpers
    private static void AttachHoverStyle(PanelContainer panel, StyleBoxFlat normal, StyleBoxFlat hover)
    {
        panel.MouseEntered += () => panel.AddThemeStyleboxOverride("panel", hover);
        panel.MouseExited += () => panel.AddThemeStyleboxOverride("panel", normal);
    }

    private void AddGroupHeader(VBoxContainer box, string text, Color color)
        => box.AddChild(MakeLabel(text, 9, color, bold: true));

    private Control MakeStatRow(string labelText, out Label valueLabel)
    {
        var h = new HBoxContainer();
        var l = MakeLabel(labelText, 9, ColTextMuted);
        l.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        valueLabel = MakeLabel("", 9, Colors.White, bold: true);
        h.AddChild(l);
        h.AddChild(valueLabel);
        return h;
    }

    private Control MakeMetaPair(string key, string val)
    {
        var v = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        v.AddThemeConstantOverride("separation", 1);
        v.AddChild(MakeLabel(key, 8, ColTextSubtle, bold: true));
        v.AddChild(MakeLabel(val, 9, ColTextPrimary, wrap: true));
        return v;
    }

    private Control MakeDynamicMetaRow(string key, out Label valLbl)
    {
        var v = new VBoxContainer();
        v.AddThemeConstantOverride("separation", 1);
        v.AddChild(MakeLabel(key, 8, ColTextSubtle, bold: true));
        valLbl = MakeLabel("", 10, ColTextPrimary, wrap: true);
        v.AddChild(valLbl);
        return v;
    }

    private static Label MakeSectionTitle(string text)
        => MakeLabel(text, 9, ColInfoBlue, bold: true);

    private static Label MakeLabel(string text, int fontSize, Color color, bool bold = false, bool wrap = false)
    {
        var l = new Label { Text = text };
        l.AddThemeFontSizeOverride("font_size", fontSize);
        l.AddThemeColorOverride("font_color", color);
        if (bold)
            l.AddThemeConstantOverride("outline_size", 0);
        if (wrap)
            l.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        return l;
    }

    private static PanelContainer MakePanel(Color bg, Color border, int padX, int padY)
    {
        var p = new PanelContainer();
        p.AddThemeStyleboxOverride("panel", MakeBox(bg, border, 1, 2, padX, padY, padX, padY));
        return p;
    }

    private static PanelContainer MakeBadge(string text, Color bg, Color fg, Color border, int fontSize = 9)
    {
        var p = new PanelContainer { SizeFlagsVertical = Control.SizeFlags.ShrinkCenter };
        p.AddThemeStyleboxOverride("panel", MakeBox(bg, border, 1, 2, 7, 2, 7, 2));
        p.AddChild(MakeLabel(text, fontSize, fg, bold: true));
        return p;
    }

    private static PanelContainer WrapMiniChip(Label lbl, Color bg, Color border)
    {
        var p = new PanelContainer { SizeFlagsHorizontal = Control.SizeFlags.ShrinkBegin };
        p.AddThemeStyleboxOverride("panel", MakeBox(bg, border, 1, 2, 7, 3, 7, 3));
        p.AddChild(lbl);
        return p;
    }

    private static ColorRect MakeDivider()
        => new() { Color = ColBorder, CustomMinimumSize = new Vector2(0, 1) };

    private static Button MakeWindowButton(string text, Color hoverBg, string tooltip)
    {
        var b = new Button
        {
            Text = text,
            TooltipText = tooltip,
            CustomMinimumSize = new Vector2(28, 24),
            SizeFlagsVertical = Control.SizeFlags.ShrinkCenter,
            FocusMode = Control.FocusModeEnum.None,
            MouseDefaultCursorShape = Control.CursorShape.PointingHand
        };
        b.AddThemeStyleboxOverride("normal", MakeBox(ColPanelAltBg, ColBorder, 1, 2));
        b.AddThemeStyleboxOverride("hover", MakeBox(hoverBg, ColBorderBright, 1, 2));
        b.AddThemeStyleboxOverride("pressed", MakeBox(hoverBg.Darkened(0.15f), ColBorderBright, 1, 2));
        b.AddThemeColorOverride("font_color", ColTextPrimary);
        b.AddThemeFontSizeOverride("font_size", 10);
        return b;
    }

    private static Button MakeActionButton(string text)
    {
        var b = new Button
        {
            Text = text,
            CustomMinimumSize = new Vector2(0, 32),
            FocusMode = Control.FocusModeEnum.None,
            MouseDefaultCursorShape = Control.CursorShape.PointingHand
        };
        b.AddThemeStyleboxOverride("normal", MakeBox(ColAccent, ColBorderBright, 1, 2));
        b.AddThemeStyleboxOverride("hover", MakeBox(ColAccent.Lightened(0.1f), Colors.White, 1, 2));
        b.AddThemeStyleboxOverride("pressed", MakeBox(ColAccent.Darkened(0.15f), ColBorderBright, 1, 2));
        b.AddThemeColorOverride("font_color", Colors.White);
        b.AddThemeFontSizeOverride("font_size", 11);
        return b;
    }

    private void StyleSubTabButton(Button btn, bool active)
    {
        if (btn == null) return;
        btn.AddThemeStyleboxOverride("normal", MakeBox(active ? ColAccentSoft : ColSidebarBg, active ? ColBorderBright : ColBorder, 1, 2, 12, 4, 12, 4));
        btn.AddThemeStyleboxOverride("hover", MakeBox(ColAccentSoft, ColBorderBright, 1, 2, 12, 4, 12, 4));
        btn.AddThemeStyleboxOverride("pressed", MakeBox(ColAccentSoft, ColBorderBright, 1, 2, 12, 4, 12, 4));
        btn.AddThemeColorOverride("font_color", active ? Colors.White : ColTextMuted);
        btn.AddThemeFontSizeOverride("font_size", 10);
    }

    private static StyleBoxFlat MakeBox(
        Color bg, Color border, int borderWidth, int radius,
        int padL = 0, int padT = 0, int padR = 0, int padB = 0,
        int borderBottom = -1, int borderRight = -1)
    {
        return new StyleBoxFlat
        {
            BgColor = bg,
            BorderColor = border,
            BorderWidthLeft = borderWidth,
            BorderWidthTop = borderWidth,
            BorderWidthRight = borderRight >= 0 ? borderRight : borderWidth,
            BorderWidthBottom = borderBottom >= 0 ? borderBottom : borderWidth,
            CornerRadiusTopLeft = radius,
            CornerRadiusTopRight = radius,
            CornerRadiusBottomLeft = radius,
            CornerRadiusBottomRight = radius,
            ContentMarginLeft = padL,
            ContentMarginTop = padT,
            ContentMarginRight = padR,
            ContentMarginBottom = padB
        };
    }

    private static Texture2D LoadTex(string resPath)
    {
        if (!ResourceLoader.Exists(resPath))
            return null;
        return ResourceLoader.Load<Texture2D>(resPath);
    }
}
