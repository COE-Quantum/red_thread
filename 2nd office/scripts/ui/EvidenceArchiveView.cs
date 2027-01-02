using Godot;
using CibOffice.UI;
using System;
using System.Collections.Generic;
using System.Linq;

/// <summary>
/// Evidence Archive & Investigation Timeline UI (RT-023-09).
/// Reads from bundled case data (res://data/case_001).
/// - Archive tab: blueprint-teal detective clue grid + right dossier inspector with Previous/Next.
/// - Timeline tab: numbered chronological reconstruction spine + right linked-evidence sidebar.
/// </summary>
public partial class EvidenceArchiveView : CanvasLayer
{
    public enum TabKind
    {
        Archive = 0,
        Timeline = 1,
    }

    [Signal]
    public delegate void OverlayVisibilityChangedEventHandler(bool isOpen);

    [Export] public bool StartOpen { get; set; } = false;
    [Export] public bool StandaloneMode { get; set; } = false;
    [Export] public TabKind DefaultTab { get; set; } = TabKind.Archive;

    // Reference-matched Slate-Teal Dossier + Cream/Brass Palette (Archive) & Deep Navy (Timeline)
    private static readonly Color ColBackdrop = new(0.02f, 0.03f, 0.04f, 0.84f);
    private static readonly Color ColFrameBorder = new(0.76f, 0.72f, 0.58f, 0.86f);
    private static readonly Color ColTealPanel = new(0.11f, 0.19f, 0.21f, 0.96f);
    private static readonly Color ColTealCard = new(0.10f, 0.17f, 0.19f, 0.96f);
    private static readonly Color ColTealCardHover = new(0.14f, 0.24f, 0.26f, 0.99f);
    private static readonly Color ColTealCardSel = new(0.16f, 0.27f, 0.28f, 1.0f);
    private static readonly Color ColTealBorder = new(0.38f, 0.50f, 0.50f, 0.65f);
    private static readonly Color ColSlotBorder = new(0.28f, 0.38f, 0.39f, 0.36f);
    private static readonly Color ColInspectorBg = new(0.12f, 0.20f, 0.22f, 0.98f);

    private static readonly Color ColNavyBg = new(0.055f, 0.072f, 0.125f, 0.99f);
    private static readonly Color ColNavyCard = new(0.090f, 0.118f, 0.185f, 0.97f);
    private static readonly Color ColNavyBorder = new(0.22f, 0.28f, 0.42f, 0.85f);
    private static readonly Color ColRailBlue = new(0.28f, 0.44f, 0.74f, 0.72f);

    private static readonly Color ColCream = new(0.92f, 0.90f, 0.82f, 1.0f);
    private static readonly Color ColGold = new(0.88f, 0.76f, 0.44f, 1.0f);
    private static readonly Color ColMuted = new(0.64f, 0.71f, 0.71f, 1.0f);
    private static readonly Color ColSubtle = new(0.46f, 0.54f, 0.54f, 0.85f);

    private CaseArchiveData _data;
    private TabKind _activeTab = TabKind.Archive;
    private bool _oldestFirst = true;
    private string _selectedCategory = "All";
    private string _selectedEra = "All";
    private string _searchQuery = "";
    private string _selectedClueId = "";
    private string _selectedEventId = "";
    private string _archiveNotice = "";

    private Control _rootOverlay;
    private PanelContainer _outerFrame;
    private BlueprintGridBg _gridBg;
    private ColorRect _navyBg;
    private Button _btnTabArchive;
    private Button _btnTabTimeline;
    private Button _btnSort;
    private LineEdit _searchInput;
    private HBoxContainer _filterBar;
    private Label _subtitleLabel;
    private Label _caseBadgeLabel;
    private Label _footerLabel;

    // Archive body nodes
    private HBoxContainer _archiveBody;
    private GridContainer _clueGrid;
    private VBoxContainer _inspectorContent;
    private Button _btnPrev;
    private Button _btnNext;

    // Timeline body nodes
    private HBoxContainer _timelineBody;
    private Label _timelineTitle;
    private Label _timelineSubtitle;
    private HBoxContainer _timelinePills;
    private VBoxContainer _timelineSpineList;
    private VBoxContainer _timelineSidebarFeed;

    // CLI screenshot support (StandaloneMode only)
    private string _capturePath = "";
    private int _quitAfterFrames = -1;
    private int _framesRendered = 0;

    public bool IsOpen => _rootOverlay != null && _rootOverlay.Visible;
    public CaseArchiveData LoadedData => _data;

    public override void _Ready()
    {
        Layer = 40;
        var ws = GetNodeOrNull<WorkstationState>("/root/WorkstationState");
        _data = CaseArchiveData.LoadFromSuppliedData(fallbackState: ws);
        _activeTab = DefaultTab;

        if (_data.Clues.Count > 0)
            _selectedClueId = _data.Clues.OrderBy(c => c.ChronoOrder).ThenBy(c => c.OriginalIndex).First().ClueId;
        if (_data.Events.Count > 0)
            _selectedEventId = _data.Events[0].EventId;

        BuildUI();
        if (StandaloneMode)
        {
            ParseCliArgs();
            if (!string.IsNullOrEmpty(_capturePath) || _quitAfterFrames > 0)
                StartOpen = true;
        }

        SetOpen(StartOpen, emitSignal: false);
        RefreshAll();
    }

    private void ParseCliArgs()
    {
        foreach (string arg in OS.GetCmdlineArgs().Concat(OS.GetCmdlineUserArgs()))
        {
            if (arg.StartsWith("--capture-screenshot="))
                _capturePath = arg.Substring("--capture-screenshot=".Length).Trim().Trim('"');
            else if (arg.StartsWith("--quit-after=") && int.TryParse(arg.Substring("--quit-after=".Length), out int q))
                _quitAfterFrames = q;
            else if (arg == "--tab=timeline")
                _activeTab = TabKind.Timeline;
            else if (arg == "--tab=archive")
                _activeTab = TabKind.Archive;
            else if (arg.StartsWith("--select="))
            {
                string id = arg.Substring("--select=".Length).Trim();
                if (id.StartsWith("clue_")) _selectedClueId = id;
                else if (id.StartsWith("event_")) _selectedEventId = id;
            }
        }
    }

    public override async void _Process(double delta)
    {
        if (!StandaloneMode || (string.IsNullOrEmpty(_capturePath) && _quitAfterFrames <= 0))
            return;

        _framesRendered++;
        const int captureFrame = 5;
        if (!string.IsNullOrEmpty(_capturePath) && _framesRendered == captureFrame)
        {
            string outPath = _capturePath;
            _capturePath = "";
            await ToSignal(RenderingServer.Singleton, RenderingServer.SignalName.FramePostDraw);
            Image img = GetViewport().GetTexture().GetImage();
            img?.SavePng(outPath);
        }
        if (_quitAfterFrames > 0 && _framesRendered >= Mathf.Max(_quitAfterFrames, captureFrame + 2))
            GetTree().Quit(0);
    }

    public override void _UnhandledInput(InputEvent @event)
    {
        if (!IsOpen || @event is not InputEventKey ek || !ek.Pressed || ek.Echo)
            return;
        if (ek.Keycode == Key.Escape)
        {
            Close();
            GetViewport().SetInputAsHandled();
        }
        else if (_activeTab == TabKind.Archive && ek.Keycode == Key.Left && !_searchInput.HasFocus())
        {
            StepClue(-1);
            GetViewport().SetInputAsHandled();
        }
        else if (_activeTab == TabKind.Archive && ek.Keycode == Key.Right && !_searchInput.HasFocus())
        {
            StepClue(1);
            GetViewport().SetInputAsHandled();
        }
    }

    // ---- Public API (also used by automated verification) ----

    public void OpenArchive(string focusClueId = "")
    {
        _activeTab = TabKind.Archive;
        if (!string.IsNullOrEmpty(focusClueId))
        {
            if (_data.Clues.Any(c => c.ClueId == focusClueId))
            {
                _selectedClueId = focusClueId;
                _selectedCategory = "All";
                _searchQuery = "";
                if (_searchInput != null) _searchInput.Text = "";
                _archiveNotice = "";
            }
            else
            {
                _archiveNotice = "Requested evidence not discovered yet — showing collected archive";
            }
        }
        else
        {
            _archiveNotice = "";
        }
        SetOpen(true);
        RefreshAll();
    }

    public void OpenTimeline(string focusEventId = "")
    {
        // Timeline tab clear notice
        _activeTab = TabKind.Timeline;
        _archiveNotice = "";
        if (!string.IsNullOrEmpty(focusEventId) && _data.Events.Any(e => e.EventId == focusEventId))
        {
            _selectedEventId = focusEventId;
            _selectedEra = "All";
        }
        SetOpen(true);
        RefreshAll();
    }

    public void SetDiscoveredClueIds(IEnumerable<string> discoveredClueIds)
    {
        var ws = GetNodeOrNull<WorkstationState>("/root/WorkstationState");
        _data = CaseArchiveData.LoadFromSuppliedData(discoveredClueIds, ws);
        if (!_data.Clues.Any(c => c.ClueId == _selectedClueId))
            _selectedClueId = _data.Clues.OrderBy(c => c.ChronoOrder).ThenBy(c => c.OriginalIndex).FirstOrDefault()?.ClueId ?? "";
        if (_caseBadgeLabel != null)
            _caseBadgeLabel.Text = FormatCaseBadgeText();
        RefreshAll();
    }

    private string FormatCaseBadgeText()
        => $"{_data.CaseInfo.Title.ToUpperInvariant()}  ·  {_data.Clues.Count} CLUES  ·  {_data.Events.Count} EVENTS";

    public void Close() => SetOpen(false);

    public void Toggle(TabKind preferredTab)
    {
        if (IsOpen) Close();
        else if (preferredTab == TabKind.Timeline) OpenTimeline();
        else OpenArchive();
    }

    public void SelectCategory(string category) { _selectedCategory = category; _archiveNotice = ""; RefreshAll(); }
    public void SelectEra(string era) { _selectedEra = era; RefreshAll(); }
    public void SetSearchQuery(string q) { _searchQuery = q?.Trim() ?? ""; _archiveNotice = ""; if (_searchInput != null) _searchInput.Text = _searchQuery; RefreshAll(); }
    public void ToggleSortOrder() { _oldestFirst = !_oldestFirst; RefreshAll(); }
    public int GetFilteredClueCount() => GetFilteredClues().Count;
    public int GetFilteredEventCount() => GetFilteredEvents().Count;
    public string GetSelectedClueId() => _selectedClueId;
    public string GetSelectedEventId() => _selectedEventId;

    public bool IsTimelineChronological()
    {
        var list = GetFilteredEvents();
        for (int i = 1; i < list.Count; i++)
        {
            if (_oldestFirst && list[i].OrderIndex < list[i - 1].OrderIndex) return false;
            if (!_oldestFirst && list[i].OrderIndex > list[i - 1].OrderIndex) return false;
        }
        return true;
    }

    public void StepClue(int delta)
    {
        var list = GetFilteredClues();
        if (list.Count == 0) return;
        int idx = list.FindIndex(c => c.ClueId == _selectedClueId);
        if (idx < 0) idx = 0;
        else idx = (idx + delta + list.Count) % list.Count;
        _selectedClueId = list[idx].ClueId;
        RefreshAll();
    }

    private void SetOpen(bool open, bool emitSignal = true)
    {
        if (_rootOverlay != null) _rootOverlay.Visible = open;
        if (emitSignal) EmitSignal(SignalName.OverlayVisibilityChanged, open);
    }

    // ---- Layout Construction ----

    private void BuildUI()
    {
        _rootOverlay = new ColorRect
        {
            Name = "OverlayRoot",
            Color = ColBackdrop,
            MouseFilter = Control.MouseFilterEnum.Stop,
        };
        _rootOverlay.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        AddChild(_rootOverlay);

        var outerMargin = new MarginContainer();
        outerMargin.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        outerMargin.AddThemeConstantOverride("margin_left", 24);
        outerMargin.AddThemeConstantOverride("margin_right", 24);
        outerMargin.AddThemeConstantOverride("margin_top", 20);
        outerMargin.AddThemeConstantOverride("margin_bottom", 20);
        _rootOverlay.AddChild(outerMargin);

        _outerFrame = new PanelContainer();
        _outerFrame.AddThemeStyleboxOverride("panel", MakeBox(Colors.Transparent, ColFrameBorder, 2, 4));
        _outerFrame.ClipChildren = CanvasItem.ClipChildrenMode.Disabled;
        outerMargin.AddChild(_outerFrame);

        // Dual backgrounds behind content: blueprint grid (Archive) vs deep navy (Timeline)
        _gridBg = new BlueprintGridBg { Name = "BlueprintGridBg" };
        _gridBg.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        _outerFrame.AddChild(_gridBg);

        _navyBg = new ColorRect { Name = "NavyBg", Color = ColNavyBg, Visible = false, MouseFilter = Control.MouseFilterEnum.Ignore };
        _navyBg.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        _outerFrame.AddChild(_navyBg);

        var pad = new MarginContainer();
        pad.AddThemeConstantOverride("margin_left", 18);
        pad.AddThemeConstantOverride("margin_right", 18);
        pad.AddThemeConstantOverride("margin_top", 12);
        pad.AddThemeConstantOverride("margin_bottom", 12);
        _outerFrame.AddChild(pad);

        var rootCol = new VBoxContainer { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        rootCol.AddThemeConstantOverride("separation", 10);
        pad.AddChild(rootCol);

        // Top tab bar (underlined dossier style matching Reference 1)
        var topBar = new HBoxContainer();
        topBar.AddThemeConstantOverride("separation", 16);
        rootCol.AddChild(topBar);

        _btnTabArchive = MakeTopTabButton("EVIDENCE ARCHIVE");
        _btnTabArchive.Pressed += () => { _activeTab = TabKind.Archive; RefreshAll(); };
        topBar.AddChild(_btnTabArchive);

        _btnTabTimeline = MakeTopTabButton("INVESTIGATION TIMELINE");
        _btnTabTimeline.Pressed += () => { _activeTab = TabKind.Timeline; RefreshAll(); };
        topBar.AddChild(_btnTabTimeline);

        var topSpacer = new Control { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        topBar.AddChild(topSpacer);

        var caseBadge = MakeBadge(FormatCaseBadgeText(), ColGold);
        _caseBadgeLabel = caseBadge.GetChild<Label>(0);
        topBar.AddChild(caseBadge);

        var closeBtn = MakeButton("X", new Color(0.14f, 0.22f, 0.23f), ColFrameBorder, ColCream, 13, 16, padX: 11, padY: 5);
        closeBtn.CustomMinimumSize = new Vector2(32, 32);
        closeBtn.TooltipText = "Close (Esc)";
        closeBtn.Pressed += Close;
        topBar.AddChild(closeBtn);

        rootCol.AddChild(MakeDivider(new Color(ColFrameBorder.R, ColFrameBorder.G, ColFrameBorder.B, 0.35f)));

        // ---- ARCHIVE BODY (Reference 1: left grid + right inspector) ----
        _archiveBody = new HBoxContainer { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        _archiveBody.AddThemeConstantOverride("separation", 16);
        rootCol.AddChild(_archiveBody);

        var leftCol = new VBoxContainer
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsStretchRatio = 2.05f,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            CustomMinimumSize = new Vector2(0, 0),
            ClipContents = true,
        };
        leftCol.AddThemeConstantOverride("separation", 10);
        _archiveBody.AddChild(leftCol);

        // Subtitle + search/sort row
        var subRow = new HBoxContainer();
        subRow.AddThemeConstantOverride("separation", 10);
        leftCol.AddChild(subRow);

        _subtitleLabel = MakeLabel("> browse & inspect collected evidence", 12, ColCream);
        _subtitleLabel.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        _subtitleLabel.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
        subRow.AddChild(_subtitleLabel);

        _searchInput = new LineEdit
        {
            PlaceholderText = "Search clues...",
            CustomMinimumSize = new Vector2(158, 30),
            ClearButtonEnabled = true,
        };
        _searchInput.AddThemeStyleboxOverride("normal", MakeBox(new Color(0.07f, 0.13f, 0.14f), ColTealBorder, 1, 4, 10, 4));
        _searchInput.AddThemeStyleboxOverride("focus", MakeBox(new Color(0.09f, 0.16f, 0.18f), ColGold, 1, 4, 10, 4));
        _searchInput.AddThemeColorOverride("font_color", ColCream);
        _searchInput.AddThemeColorOverride("font_placeholder_color", ColMuted);
        _searchInput.AddThemeFontSizeOverride("font_size", 11);
        _searchInput.TextChanged += txt => { _searchQuery = txt?.Trim() ?? ""; _archiveNotice = ""; RefreshAll(); };
        subRow.AddChild(_searchInput);

        _btnSort = MakeButton("Oldest -> Newest", ColTealCard, ColTealBorder, ColGold, 11, 4, 8, 4);
        _btnSort.CustomMinimumSize = new Vector2(120, 30);
        _btnSort.Pressed += ToggleSortOrder;
        subRow.AddChild(_btnSort);

        // Category pills
        _filterBar = new HBoxContainer();
        _filterBar.AddThemeConstantOverride("separation", 5);
        leftCol.AddChild(_filterBar);

        // Scrollable 3-column clue grid
        var gridScroll = new ScrollContainer
        {
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
        };
        leftCol.AddChild(gridScroll);

        var gridPad = new MarginContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        gridPad.AddThemeConstantOverride("margin_right", 8);
        gridPad.AddThemeConstantOverride("margin_bottom", 8);
        gridScroll.AddChild(gridPad);

        _clueGrid = new GridContainer { Columns = 3, SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        _clueGrid.AddThemeConstantOverride("h_separation", 8);
        _clueGrid.AddThemeConstantOverride("v_separation", 8);
        gridPad.AddChild(_clueGrid);

        // Right Inspector Drawer (matching Reference 1's framed full-height right panel)
        var inspectorPanel = new PanelContainer
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsStretchRatio = 1.0f,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            CustomMinimumSize = new Vector2(280, 0),
        };
        inspectorPanel.AddThemeStyleboxOverride("panel", MakeBox(ColInspectorBg, ColFrameBorder, 2, 4));
        _archiveBody.AddChild(inspectorPanel);

        var inspOuter = new MarginContainer();
        inspOuter.AddThemeConstantOverride("margin_left", 16);
        inspOuter.AddThemeConstantOverride("margin_right", 16);
        inspOuter.AddThemeConstantOverride("margin_top", 14);
        inspOuter.AddThemeConstantOverride("margin_bottom", 12);
        inspectorPanel.AddChild(inspOuter);

        var inspVbox = new VBoxContainer { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        inspVbox.AddThemeConstantOverride("separation", 10);
        inspOuter.AddChild(inspVbox);

        var inspScroll = new ScrollContainer
        {
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
        };
        inspVbox.AddChild(inspScroll);

        _inspectorContent = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        _inspectorContent.AddThemeConstantOverride("separation", 10);
        inspScroll.AddChild(_inspectorContent);

        inspVbox.AddChild(MakeDivider(ColTealBorder));

        // Bottom previous / next bar matching Reference 1
        var navFooter = new HBoxContainer();
        navFooter.AddThemeConstantOverride("separation", 10);
        inspVbox.AddChild(navFooter);

        _btnPrev = MakeButton("<< previous", ColTealCard, ColTealBorder, ColCream, 11, 4, 6, 6);
        _btnPrev.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        _btnPrev.Pressed += () => StepClue(-1);
        navFooter.AddChild(_btnPrev);

        _btnNext = MakeButton("next >>", ColTealCard, ColTealBorder, ColCream, 11, 4, 6, 6);
        _btnNext.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        _btnNext.Pressed += () => StepClue(1);
        navFooter.AddChild(_btnNext);

        // ---- TIMELINE BODY (Reference 2: centered header + numbered spine + right case feed) ----
        _timelineBody = new HBoxContainer
        {
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            Visible = false,
        };
        _timelineBody.AddThemeConstantOverride("separation", 16);
        rootCol.AddChild(_timelineBody);

        var tlMain = new VBoxContainer
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsStretchRatio = 2.65f,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
        };
        tlMain.AddThemeConstantOverride("separation", 10);
        _timelineBody.AddChild(tlMain);

        // Centered header + pills (matching Reference 2!)
        var tlHeaderCol = new VBoxContainer();
        tlHeaderCol.AddThemeConstantOverride("separation", 4);
        tlMain.AddChild(tlHeaderCol);

        _timelineTitle = MakeLabel($"{_data.CaseInfo.Title} - Timeline Reconstruction", 21, Colors.White);
        _timelineTitle.HorizontalAlignment = HorizontalAlignment.Center;
        tlHeaderCol.AddChild(_timelineTitle);

        _timelineSubtitle = MakeLabel("Chronological sequence of investigation events", 12, new Color(0.68f, 0.74f, 0.86f));
        _timelineSubtitle.HorizontalAlignment = HorizontalAlignment.Center;
        tlHeaderCol.AddChild(_timelineSubtitle);

        _timelinePills = new HBoxContainer { Alignment = BoxContainer.AlignmentMode.Center };
        _timelinePills.AddThemeConstantOverride("separation", 8);
        tlMain.AddChild(_timelinePills);

        var tlScroll = new ScrollContainer
        {
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
        };
        tlMain.AddChild(tlScroll);

        var tlPad = new MarginContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        tlPad.AddThemeConstantOverride("margin_left", 6);
        tlPad.AddThemeConstantOverride("margin_right", 10);
        tlPad.AddThemeConstantOverride("margin_top", 6);
        tlPad.AddThemeConstantOverride("margin_bottom", 8);
        tlScroll.AddChild(tlPad);

        _timelineSpineList = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        _timelineSpineList.AddThemeConstantOverride("separation", 12);
        tlPad.AddChild(_timelineSpineList);

        // Right-side Case Log & Evidence Feed sidebar (matching Reference 2!)
        var sidebar = new PanelContainer
        {
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
            SizeFlagsStretchRatio = 1.0f,
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
        };
        sidebar.AddThemeStyleboxOverride("panel", MakeBox(new Color(0.07f, 0.09f, 0.145f, 0.98f), ColNavyBorder, 1, 8));
        _timelineBody.AddChild(sidebar);

        var sbPad = new MarginContainer();
        sbPad.AddThemeConstantOverride("margin_left", 14);
        sbPad.AddThemeConstantOverride("margin_right", 14);
        sbPad.AddThemeConstantOverride("margin_top", 14);
        sbPad.AddThemeConstantOverride("margin_bottom", 12);
        sidebar.AddChild(sbPad);

        var sbCol = new VBoxContainer { SizeFlagsVertical = Control.SizeFlags.ExpandFill };
        sbCol.AddThemeConstantOverride("separation", 10);
        sbPad.AddChild(sbCol);

        sbCol.AddChild(MakeLabel("Case Evidence Feed", 14, Colors.White));
        sbCol.AddChild(MakeLabel("Review clues linked to timeline events", 11, new Color(0.62f, 0.68f, 0.80f)));
        sbCol.AddChild(MakeDivider(ColNavyBorder));

        var sbScroll = new ScrollContainer
        {
            SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
        };
        sbCol.AddChild(sbScroll);

        _timelineSidebarFeed = new VBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
        _timelineSidebarFeed.AddThemeConstantOverride("separation", 8);
        sbScroll.AddChild(_timelineSidebarFeed);

        // Footer bar
        _footerLabel = MakeLabel("", 11, ColMuted);
        rootCol.AddChild(_footerLabel);
    }

    // ---- Refresh & Rendering ----

    private void RefreshAll()
    {
        bool isArchive = _activeTab == TabKind.Archive;
        _gridBg.Visible = isArchive;
        _navyBg.Visible = !isArchive;
        _archiveBody.Visible = isArchive;
        _timelineBody.Visible = !isArchive;

        _outerFrame.AddThemeStyleboxOverride("panel", MakeBox(
            Colors.Transparent,
            isArchive ? ColFrameBorder : ColNavyBorder,
            isArchive ? 2 : 1,
            isArchive ? 4 : 8
        ));

        StyleTopTab(_btnTabArchive, isArchive, isArchive);
        StyleTopTab(_btnTabTimeline, !isArchive, isArchive);

        if (isArchive)
        {
            _subtitleLabel.Text = string.IsNullOrEmpty(_archiveNotice)
                ? "> browse & inspect collected evidence"
                : $"> {_archiveNotice}";
            _btnSort.Text = _oldestFirst ? "Oldest -> Newest" : "Newest -> Oldest";
            RebuildCategoryBar();
            var clues = GetFilteredClues();
            RebuildClueGrid(clues);
            var selected = clues.FirstOrDefault(c => c.ClueId == _selectedClueId) ?? clues.FirstOrDefault();
            if (selected != null) _selectedClueId = selected.ClueId;
            RebuildInspector(selected);
            _footerLabel.Text = $"Showing {clues.Count} of {_data.Clues.Count} evidence items  ·  Source: res://data/case_001  ·  Arrow keys / Esc supported";
        }
        else
        {
            RebuildTimelinePills();
            var events = GetFilteredEvents();
            RebuildTimelineSpine(events);
            RebuildTimelineSidebar(events);
            _footerLabel.Text = $"Showing {events.Count} of {_data.Events.Count} chronological events  ·  Click any clue card to open in Evidence Archive  ·  Esc to close";
        }
    }

    private void RebuildCategoryBar()
    {
        ClearChildren(_filterBar);
        string[] cats = { "All", "Physical", "Forensic", "Digital", "Document", "Witness", "Circumstantial", "Financial" };
        foreach (string cat in cats)
        {
            bool active = _selectedCategory == cat;
            var accent = cat == "All" ? ColGold : CategoryColorByLabel(cat);
            var btn = MakeButton(
                cat,
                active ? new Color(accent.R * 0.25f + 0.08f, accent.G * 0.25f + 0.12f, accent.B * 0.25f + 0.13f) : ColTealCard,
                active ? accent : ColTealBorder,
                active ? accent.Lightened(0.25f) : ColMuted,
                10,
                11,
                padX: 9,
                padY: 3
            );
            btn.Pressed += () => SelectCategory(cat);
            _filterBar.AddChild(btn);
        }
    }

    private void RebuildTimelinePills()
    {
        ClearChildren(_timelinePills);
        var eras = new (string Label, Color Accent)[]
        {
            ("All", new Color(0.36f, 0.56f, 0.94f)),
            ("Before Day 1", new Color(0.68f, 0.50f, 0.94f)),
            ("Day 1", new Color(0.88f, 0.62f, 0.26f)),
            ("Day 2–5", new Color(0.30f, 0.78f, 0.54f)),
        };
        foreach (var (era, accent) in eras)
        {
            bool active = _selectedEra == era;
            var b = MakeButton(
                era == "All" ? "All Events" : era,
                active ? new Color(accent.R * 0.28f + 0.06f, accent.G * 0.28f + 0.07f, accent.B * 0.28f + 0.10f) : ColNavyCard,
                accent,
                active ? Colors.White : accent.Lightened(0.30f),
                11,
                6,
                padX: 12,
                padY: 5
            );
            b.Pressed += () => SelectEra(era);
            _timelinePills.AddChild(b);
        }

        var sortBtn = MakeButton(
            _oldestFirst ? "Order: Chronological" : "Order: Reverse",
            ColNavyCard,
            new Color(0.45f, 0.56f, 0.78f),
            new Color(0.84f, 0.88f, 0.96f),
            11,
            6,
            padX: 12,
            padY: 5
        );
        sortBtn.Pressed += ToggleSortOrder;
        _timelinePills.AddChild(sortBtn);
    }

    private void RebuildClueGrid(List<ClueEntry> clues)
    {
        ClearChildren(_clueGrid);
        foreach (var clue in clues)
        {
            bool selected = clue.ClueId == _selectedClueId;
            Color accent = CategoryColor(clue.ClueType);

            var card = new Button
            {
                SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
                CustomMinimumSize = new Vector2(180, 92),
                ClipText = false,
            };
            card.AddThemeStyleboxOverride("normal", MakeBox(selected ? ColTealCardSel : ColTealCard, selected ? ColGold : ColTealBorder, selected ? 2 : 1, 3));
            card.AddThemeStyleboxOverride("hover", MakeBox(ColTealCardHover, ColCream, 2, 3));
            card.AddThemeStyleboxOverride("pressed", MakeBox(ColTealCardSel, ColGold, 2, 3));
            card.AddThemeStyleboxOverride("focus", MakeBox(ColTealCardSel, ColGold, 2, 3));

            var margin = new MarginContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            margin.SetAnchorsPreset(Control.LayoutPreset.FullRect);
            margin.AddThemeConstantOverride("margin_left", 8);
            margin.AddThemeConstantOverride("margin_right", 8);
            margin.AddThemeConstantOverride("margin_top", 8);
            margin.AddThemeConstantOverride("margin_bottom", 8);
            card.AddChild(margin);

            var row = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            row.AddThemeConstantOverride("separation", 9);
            margin.AddChild(row);

            var icon = new EvidenceIconTile
            {
                ClueType = clue.ClueType,
                Accent = accent,
                CustomMinimumSize = new Vector2(54, 68),
            };
            row.AddChild(icon);

            var info = new VBoxContainer
            {
                SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
                MouseFilter = Control.MouseFilterEnum.Ignore,
            };
            info.AddThemeConstantOverride("separation", 3);
            info.Alignment = BoxContainer.AlignmentMode.Center;
            row.AddChild(info);

            var title = MakeLabel(clue.Title, 12, selected ? Colors.White : ColCream);
            title.AutowrapMode = TextServer.AutowrapMode.WordSmart;
            title.MaxLinesVisible = 2;
            info.AddChild(title);

            var metaRow = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            metaRow.AddThemeConstantOverride("separation", 6);
            info.AddChild(metaRow);
            metaRow.AddChild(MakeTag(clue.CategoryLabel, accent, 9));

            var dateLbl = MakeLabel(ShortDate(clue.ChronoLabel), 9, ColMuted);
            dateLbl.AutowrapMode = TextServer.AutowrapMode.Off;
            dateLbl.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
            dateLbl.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
            info.AddChild(dateLbl);

            string cid = clue.ClueId;
            card.Pressed += () => { _selectedClueId = cid; _archiveNotice = ""; RefreshAll(); };
            _clueGrid.AddChild(card);
        }

        // Fill remaining row slots with subtle blueprint "clue slot" placeholders (Reference 1 feel)
        int cols = _clueGrid.Columns;
        int targetTotal = Mathf.Max(12, ((clues.Count + cols - 1) / cols) * cols);
        for (int i = clues.Count; i < targetTotal; i++)
        {
            var slot = new PanelContainer
            {
                SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
                CustomMinimumSize = new Vector2(0, 96),
                MouseFilter = Control.MouseFilterEnum.Ignore,
            };
            slot.AddThemeStyleboxOverride("panel", MakeBox(new Color(0.08f, 0.14f, 0.15f, 0.45f), ColSlotBorder, 1, 3));
            var center = new CenterContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            slot.AddChild(center);
            center.AddChild(MakeLabel("clue slot", 11, ColSubtle));
            _clueGrid.AddChild(slot);
        }
    }

    private void RebuildInspector(ClueEntry clue)
    {
        ClearChildren(_inspectorContent);
        if (clue == null)
        {
            _inspectorContent.AddChild(MakeLabel(_data.Clues.Count == 0 ? "No evidence discovered yet." : "No evidence matches the current filter.", 13, ColMuted));
            _btnPrev.Disabled = true;
            _btnNext.Disabled = true;
            return;
        }
        _btnPrev.Disabled = false;
        _btnNext.Disabled = false;

        Color accent = CategoryColor(clue.ClueType);

        // Centered showcase emblem box matching Reference 1
        var iconWrap = new CenterContainer();
        _inspectorContent.AddChild(iconWrap);
        var bigIcon = new EvidenceIconTile
        {
            ClueType = clue.ClueType,
            Accent = accent,
            Large = true,
            CustomMinimumSize = new Vector2(154, 112),
        };
        iconWrap.AddChild(bigIcon);

        // Centered title & tag
        var title = MakeLabel(clue.Title, 18, Colors.White);
        title.HorizontalAlignment = HorizontalAlignment.Center;
        title.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        _inspectorContent.AddChild(title);

        var tagRow = new HBoxContainer { Alignment = BoxContainer.AlignmentMode.Center };
        tagRow.AddThemeConstantOverride("separation", 6);
        tagRow.AddChild(MakeTag(clue.ClueId.Replace("_", " ").ToUpperInvariant(), ColGold, 10));
        tagRow.AddChild(MakeTag(clue.CategoryLabel, accent, 10));
        _inspectorContent.AddChild(tagRow);

        _inspectorContent.AddChild(MakeDivider(ColTealBorder));

        // Description
        var desc = MakeLabel(clue.Description, 12, ColCream);
        desc.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        _inspectorContent.AddChild(desc);

        // Metadata box
        var metaPanel = new PanelContainer();
        metaPanel.AddThemeStyleboxOverride("panel", MakeBox(new Color(0.08f, 0.14f, 0.15f, 0.90f), ColTealBorder, 1, 4, 10, 8));
        _inspectorContent.AddChild(metaPanel);

        var mc = new VBoxContainer();
        mc.AddThemeConstantOverride("separation", 6);
        metaPanel.AddChild(mc);
        mc.AddChild(MakeMetaRow("DISCOVERY", clue.ChronoLabel));
        mc.AddChild(MakeMetaRow("SOURCE", clue.Source));
        mc.AddChild(MakeMetaRow("SUBJECT", _data.ResolveEntityName(clue.SourceEntityId)));

        var relRow = new HBoxContainer();
        relRow.AddThemeConstantOverride("separation", 8);
        var relLbl = MakeLabel("RELIABILITY", 9, ColGold);
        relLbl.CustomMinimumSize = new Vector2(72, 0);
        relRow.AddChild(relLbl);
        var bar = new ProgressBar
        {
            MinValue = 0,
            MaxValue = 100,
            Value = Mathf.Round(clue.Reliability * 100),
            ShowPercentage = false,
            CustomMinimumSize = new Vector2(0, 10),
            SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
        };
        bar.AddThemeStyleboxOverride("background", MakeBox(new Color(0.10f, 0.16f, 0.17f), ColTealBorder, 1, 4));
        bar.AddThemeStyleboxOverride("fill", MakeBox(accent, Colors.Transparent, 0, 4));
        relRow.AddChild(bar);
        relRow.AddChild(MakeLabel($"{Mathf.RoundToInt(clue.Reliability * 100)}%", 10, ColCream));
        mc.AddChild(relRow);

        // Linked timeline jumps
        if (clue.LinkedEventIds.Count > 0)
        {
            _inspectorContent.AddChild(MakeLabel("LINKED TIMELINE EVENTS", 10, ColGold));
            foreach (string eid in clue.LinkedEventIds)
            {
                var ev = _data.Events.FirstOrDefault(e => e.EventId == eid);
                if (ev == null) continue;
                var btn = MakeButton($"Event {ev.DisplayNumber}: {ShortDate(ev.DisplayTime)}  ->", ColTealCard, ColTealBorder, ColCream, 11, 4, 10, 5);
                btn.Alignment = HorizontalAlignment.Left;
                string target = ev.EventId;
                btn.Pressed += () => OpenTimeline(target);
                _inspectorContent.AddChild(btn);
            }
        }
    }

    private void RebuildTimelineSpine(List<TimelineEntry> events)
    {
        ClearChildren(_timelineSpineList);
        if (events.Count == 0)
        {
            _timelineSpineList.AddChild(MakeLabel("No timeline events match this filter.", 13, ColMuted));
            return;
        }

        foreach (var ev in events)
        {
            bool highlighted = ev.EventId == _selectedEventId;
            Color qColor = QualifierColor(ev.Qualifier);

            var row = new HBoxContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
            row.AddThemeConstantOverride("separation", 14);

            // Numbered circular spine node + vertical line (Reference 2!)
            var spine = new VBoxContainer { CustomMinimumSize = new Vector2(36, 0) };
            spine.AddThemeConstantOverride("separation", 0);
            var numBadge = new PanelContainer { CustomMinimumSize = new Vector2(32, 32), SizeFlagsHorizontal = Control.SizeFlags.ShrinkCenter };
            numBadge.AddThemeStyleboxOverride("panel", MakeBox(
                highlighted ? new Color(qColor.R * 0.40f, qColor.G * 0.40f, qColor.B * 0.40f, 1.0f) : new Color(0.10f, 0.14f, 0.24f, 1.0f),
                qColor,
                highlighted ? 2 : 1,
                16
            ));
            var numCenter = new CenterContainer();
            numBadge.AddChild(numCenter);
            numCenter.AddChild(MakeLabel(ev.DisplayNumber.ToString(), 12, Colors.White));
            spine.AddChild(numBadge);

            var rail = new ColorRect
            {
                Color = ColRailBlue,
                CustomMinimumSize = new Vector2(2, 0),
                SizeFlagsHorizontal = Control.SizeFlags.ShrinkCenter,
                SizeFlagsVertical = Control.SizeFlags.ExpandFill,
            };
            spine.AddChild(rail);
            row.AddChild(spine);

            // Event card
            var card = new PanelContainer { SizeFlagsHorizontal = Control.SizeFlags.ExpandFill };
            card.AddThemeStyleboxOverride("panel", MakeBox(
                highlighted ? new Color(0.13f, 0.17f, 0.26f, 0.99f) : ColNavyCard,
                highlighted ? ColGold : ColNavyBorder,
                highlighted ? 2 : 1,
                8,
                padX: 16,
                padY: 12
            ));
            row.AddChild(card);

            var col = new VBoxContainer();
            col.AddThemeConstantOverride("separation", 6);
            card.AddChild(col);

            // Top timestamp + location/qualifier row
            var hdr = new HBoxContainer();
            hdr.AddThemeConstantOverride("separation", 10);
            col.AddChild(hdr);
            hdr.AddChild(MakeLabel(ev.DisplayTime, 12, new Color(0.56f, 0.78f, 1.0f)));
            hdr.AddChild(MakeTag(ev.Qualifier, qColor, 9));
            if (ev.InvolvedEntityIds.Count > 0)
            {
                string people = string.Join(", ", ev.InvolvedEntityIds.Select(id => _data.ResolveEntityName(id)));
                var ppl = MakeLabel(people, 11, new Color(0.92f, 0.76f, 0.42f));
                ppl.AutowrapMode = TextServer.AutowrapMode.Off;
                ppl.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
                ppl.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
                hdr.AddChild(ppl);
            }

            // Bold headline
            var head = MakeLabel(ev.Headline, 15, Colors.White);
            head.AutowrapMode = TextServer.AutowrapMode.WordSmart;
            col.AddChild(head);

            // Detail bullet points (matching Reference 2's scannable list!)
            foreach (string bullet in ev.DetailBullets)
            {
                var bl = MakeLabel($"•  {bullet}", 12, new Color(0.76f, 0.80f, 0.88f));
                bl.AutowrapMode = TextServer.AutowrapMode.WordSmart;
                col.AddChild(bl);
            }

            // Linked clue jump chips
            if (ev.LinkedClueIds.Count > 0)
            {
                var chips = new HFlowContainer();
                chips.AddThemeConstantOverride("h_separation", 6);
                chips.AddThemeConstantOverride("v_separation", 6);
                foreach (string cid in ev.LinkedClueIds)
                {
                    var clue = _data.Clues.FirstOrDefault(c => c.ClueId == cid);
                    if (clue == null) continue;
                    Color cc = CategoryColor(clue.ClueType);
                    var chip = MakeButton(
                        $"{clue.Title}  ->",
                        new Color(cc.R * 0.20f + 0.06f, cc.G * 0.20f + 0.07f, cc.B * 0.20f + 0.11f),
                        cc,
                        cc.Lightened(0.32f),
                        11,
                        5,
                        padX: 10,
                        padY: 4
                    );
                    string targetClue = cid;
                    chip.Pressed += () => OpenArchive(targetClue);
                    chips.AddChild(chip);
                }
                col.AddChild(chips);
            }

            _timelineSpineList.AddChild(row);
        }
    }

    private void RebuildTimelineSidebar(List<TimelineEntry> visibleEvents)
    {
        ClearChildren(_timelineSidebarFeed);

        // Compact counts by qualifier
        var statsBox = new PanelContainer();
        statsBox.AddThemeStyleboxOverride("panel", MakeBox(ColNavyCard, ColNavyBorder, 1, 6, 10, 8));
        _timelineSidebarFeed.AddChild(statsBox);
        var sc = new VBoxContainer();
        sc.AddThemeConstantOverride("separation", 4);
        statsBox.AddChild(sc);
        foreach (string q in new[] { "APPROXIMATE", "ESTIMATED", "UNVERIFIED", "UNDETERMINED" })
        {
            int count = visibleEvents.Count(e => e.Qualifier == q);
            if (count == 0) continue;
            var r = new HBoxContainer();
            r.AddChild(MakeTag(q, QualifierColor(q), 9));
            var cLbl = MakeLabel($"{count} events", 11, new Color(0.78f, 0.82f, 0.90f));
            cLbl.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
            cLbl.HorizontalAlignment = HorizontalAlignment.Right;
            r.AddChild(cLbl);
            sc.AddChild(r);
        }

        // Scrollable cards of unique clues linked to the visible events
        var linkedClueIds = visibleEvents.SelectMany(e => e.LinkedClueIds).Distinct().ToList();
        foreach (string cid in linkedClueIds)
        {
            var clue = _data.Clues.FirstOrDefault(c => c.ClueId == cid);
            if (clue == null) continue;
            Color accent = CategoryColor(clue.ClueType);

            var feedCard = new Button
            {
                SizeFlagsHorizontal = Control.SizeFlags.ExpandFill,
                CustomMinimumSize = new Vector2(0, 60),
                Alignment = HorizontalAlignment.Left,
            };
            feedCard.AddThemeStyleboxOverride("normal", MakeBox(ColNavyCard, ColNavyBorder, 1, 6));
            feedCard.AddThemeStyleboxOverride("hover", MakeBox(new Color(0.13f, 0.17f, 0.25f), accent, 1, 6));
            feedCard.AddThemeStyleboxOverride("pressed", MakeBox(new Color(0.16f, 0.20f, 0.30f), ColGold, 1, 6));

            var fm = new MarginContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            fm.SetAnchorsPreset(Control.LayoutPreset.FullRect);
            fm.AddThemeConstantOverride("margin_left", 10);
            fm.AddThemeConstantOverride("margin_right", 10);
            fm.AddThemeConstantOverride("margin_top", 7);
            fm.AddThemeConstantOverride("margin_bottom", 7);
            feedCard.AddChild(fm);

            var fv = new VBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            fv.AddThemeConstantOverride("separation", 2);
            fm.AddChild(fv);

            var fh = new HBoxContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
            fh.AddChild(MakeLabel(clue.Title, 12, Colors.White));
            fv.AddChild(fh);

            var fd = MakeLabel($"{clue.CategoryLabel}  ·  {ShortDate(clue.ChronoLabel)}", 10, new Color(0.62f, 0.70f, 0.84f));
            fd.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
            fv.AddChild(fd);

            string targetClue = cid;
            feedCard.Pressed += () => OpenArchive(targetClue);
            _timelineSidebarFeed.AddChild(feedCard);
        }
    }

    // ---- Queries ----

    private List<ClueEntry> GetFilteredClues()
    {
        IEnumerable<ClueEntry> q = _data.Clues;
        if (_selectedCategory != "All")
            q = q.Where(c => c.CategoryLabel == _selectedCategory);
        if (!string.IsNullOrEmpty(_searchQuery))
        {
            string s = _searchQuery.ToLowerInvariant();
            q = q.Where(c =>
                c.Title.ToLowerInvariant().Contains(s) ||
                c.Description.ToLowerInvariant().Contains(s) ||
                c.Source.ToLowerInvariant().Contains(s) ||
                c.ClueId.ToLowerInvariant().Contains(s) ||
                c.CategoryLabel.ToLowerInvariant().Contains(s));
        }
        q = _oldestFirst
            ? q.OrderBy(c => c.ChronoOrder).ThenBy(c => c.OriginalIndex)
            : q.OrderByDescending(c => c.ChronoOrder).ThenByDescending(c => c.OriginalIndex);
        return q.ToList();
    }

    private List<TimelineEntry> GetFilteredEvents()
    {
        IEnumerable<TimelineEntry> q = _data.Events;
        if (_selectedEra != "All")
            q = q.Where(e => e.Era == _selectedEra);
        q = _oldestFirst ? q.OrderBy(e => e.OrderIndex) : q.OrderByDescending(e => e.OrderIndex);
        return q.ToList();
    }

    // ---- Style Helpers ----

    private static StyleBoxFlat MakeBox(Color bg, Color border, int bw, int radius, int padX = 0, int padY = 0)
    {
        return new StyleBoxFlat
        {
            BgColor = bg,
            BorderColor = border,
            BorderWidthLeft = bw,
            BorderWidthRight = bw,
            BorderWidthTop = bw,
            BorderWidthBottom = bw,
            CornerRadiusTopLeft = radius,
            CornerRadiusTopRight = radius,
            CornerRadiusBottomLeft = radius,
            CornerRadiusBottomRight = radius,
            ContentMarginLeft = padX,
            ContentMarginRight = padX,
            ContentMarginTop = padY,
            ContentMarginBottom = padY,
        };
    }

    private static Button MakeTopTabButton(string text)
    {
        var b = new Button { Text = text, Flat = false, CustomMinimumSize = new Vector2(210, 36) };
        b.AddThemeFontSizeOverride("font_size", 13);
        return b;
    }

    private static void StyleTopTab(Button b, bool active, bool tealTheme)
    {
        Color accent = tealTheme ? ColFrameBorder : new Color(0.45f, 0.68f, 1.0f);
        var normal = new StyleBoxFlat
        {
            BgColor = active ? new Color(accent.R, accent.G, accent.B, 0.14f) : Colors.Transparent,
            BorderColor = active ? accent : new Color(accent.R, accent.G, accent.B, 0.28f),
            BorderWidthBottom = active ? 3 : 1,
            ContentMarginLeft = 14,
            ContentMarginRight = 14,
            ContentMarginTop = 6,
            ContentMarginBottom = 6,
        };
        var hover = (StyleBoxFlat)normal.Duplicate();
        hover.BgColor = new Color(accent.R, accent.G, accent.B, 0.20f);
        b.AddThemeStyleboxOverride("normal", normal);
        b.AddThemeStyleboxOverride("hover", hover);
        b.AddThemeStyleboxOverride("pressed", normal);
        b.AddThemeStyleboxOverride("focus", normal);
        b.AddThemeColorOverride("font_color", active ? Colors.White : ColMuted);
        b.AddThemeColorOverride("font_hover_color", Colors.White);
    }

    private static Label MakeLabel(string text, int fontSize, Color color)
    {
        var lbl = new Label { Text = text };
        lbl.AddThemeFontSizeOverride("font_size", fontSize);
        lbl.AddThemeColorOverride("font_color", color);
        return lbl;
    }

    private static Control MakeDivider(Color color) => new ColorRect { Color = color, CustomMinimumSize = new Vector2(0, 1) };

    private static PanelContainer MakeBadge(string text, Color accent)
    {
        var p = new PanelContainer();
        p.AddThemeStyleboxOverride("panel", MakeBox(new Color(0.08f, 0.13f, 0.15f, 0.85f), new Color(accent.R, accent.G, accent.B, 0.55f), 1, 10, 10, 4));
        p.AddChild(MakeLabel(text, 10, accent));
        return p;
    }

    private static PanelContainer MakeTag(string text, Color accent, int fontSize)
    {
        var p = new PanelContainer { MouseFilter = Control.MouseFilterEnum.Ignore };
        p.AddThemeStyleboxOverride("panel", MakeBox(
            new Color(accent.R * 0.22f, accent.G * 0.22f, accent.B * 0.22f, 0.92f),
            new Color(accent.R, accent.G, accent.B, 0.72f),
            1, 4, 6, 2
        ));
        p.AddChild(MakeLabel(text, fontSize, accent.Lightened(0.30f)));
        return p;
    }

    private static Button MakeButton(string text, Color bg, Color border, Color fg, int fontSize, int radius, int padX = 12, int padY = 6)
    {
        var b = new Button { Text = text };
        b.AddThemeStyleboxOverride("normal", MakeBox(bg, border, 1, radius, padX, padY));
        b.AddThemeStyleboxOverride("hover", MakeBox(bg.Lightened(0.10f), ColGold, 1, radius, padX, padY));
        b.AddThemeStyleboxOverride("pressed", MakeBox(ColTealCardSel, ColGold, 1, radius, padX, padY));
        b.AddThemeColorOverride("font_color", fg);
        b.AddThemeColorOverride("font_hover_color", Colors.White);
        b.AddThemeFontSizeOverride("font_size", fontSize);
        return b;
    }

    private static HBoxContainer MakeMetaRow(string key, string value)
    {
        var r = new HBoxContainer();
        r.AddThemeConstantOverride("separation", 8);
        var k = MakeLabel(key, 9, ColGold);
        k.CustomMinimumSize = new Vector2(72, 0);
        r.AddChild(k);
        var v = MakeLabel(value, 11, ColCream);
        v.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        v.SizeFlagsHorizontal = Control.SizeFlags.ExpandFill;
        r.AddChild(v);
        return r;
    }

    private static string ShortDate(string s)
    {
        if (string.IsNullOrEmpty(s)) return "";
        int semi = s.IndexOf(';');
        string trimmed = semi > 0 ? s.Substring(0, semi).Trim() : s;
        return trimmed.Length > 28 ? trimmed.Substring(0, 26) + "..." : trimmed;
    }

    private static Color CategoryColor(string clueType) => clueType switch
    {
        "physical_evidence" => new Color(0.84f, 0.64f, 0.30f),
        "forensic_evidence" => new Color(0.28f, 0.78f, 0.64f),
        "digital_evidence" => new Color(0.36f, 0.68f, 0.96f),
        "document" => new Color(0.82f, 0.76f, 0.46f),
        "witness_statement" => new Color(0.72f, 0.56f, 0.94f),
        "financial_record" => new Color(0.42f, 0.80f, 0.46f),
        "circumstantial_evidence" => new Color(0.88f, 0.48f, 0.42f),
        _ => new Color(0.62f, 0.68f, 0.70f),
    };

    private static Color CategoryColorByLabel(string label) => label switch
    {
        "Physical" => CategoryColor("physical_evidence"),
        "Forensic" => CategoryColor("forensic_evidence"),
        "Digital" => CategoryColor("digital_evidence"),
        "Document" => CategoryColor("document"),
        "Witness" => CategoryColor("witness_statement"),
        "Financial" => CategoryColor("financial_record"),
        "Circumstantial" => CategoryColor("circumstantial_evidence"),
        _ => ColGold,
    };

    private static Color QualifierColor(string qualifier) => qualifier switch
    {
        "ESTIMATED" => new Color(0.92f, 0.46f, 0.40f),
        "UNVERIFIED" => new Color(0.94f, 0.72f, 0.28f),
        "APPROXIMATE" => new Color(0.40f, 0.70f, 0.98f),
        "UNDETERMINED" => new Color(0.70f, 0.56f, 0.92f),
        _ => new Color(0.78f, 0.70f, 0.44f),
    };

    private static void ClearChildren(Node parent)
    {
        foreach (Node child in parent.GetChildren())
        {
            parent.RemoveChild(child);
            child.QueueFree();
        }
    }
}
