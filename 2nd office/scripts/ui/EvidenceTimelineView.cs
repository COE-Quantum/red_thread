using Godot;
using CibOffice.UI;
using System;
using System.Collections.Generic;
using System.Linq;

/// <summary>
/// RT-023-09 Evidence Archive & Investigation Timeline view mounted into CibWorkstation.
/// Reads strictly from /root/WorkstationState (single shared data source — zero duplicate data or API wiring).
/// Sized cleanly for the ~708x515 workstation content slot with zero overflow/clipping.
/// </summary>
public partial class EvidenceTimelineView : Control
{
    // Exact CibWorkstation Color Palette (from HANDOFF_ANAND.md)
    private static readonly Color ColContentBg = new("#0E1728");
    private static readonly Color ColPanelBg = new("#131F35");
    private static readonly Color ColRowBg = new("#101A2D");
    private static readonly Color ColRowHover = new("#1B2D4B");
    private static readonly Color ColBorder = new("#243B5E");
    private static readonly Color ColAccent = new("#3B82F6");
    private static readonly Color ColPrimaryBtn = new("#2F6FED");

    private static readonly Color ColText = new("#E8EEF7");
    private static readonly Color ColMuted = new("#94A8C4");
    private static readonly Color ColInfo = new("#7EA8DE");

    private static readonly Color ColGreen = new("#36B78B");
    private static readonly Color ColGreenBg = new("#13352D");
    private static readonly Color ColAmber = new("#E5B044");
    private static readonly Color ColAmberBg = new("#3C2E13");
    private static readonly Color ColRed = new("#E0585E");
    private static readonly Color ColRedBg = new("#3E181B");

    private WorkstationState _state;
    private bool _subscribed = false;

    private string _statusFilter = "All";      // All | Collected | Pending
    private string _categoryFilter = "All";
    private string _certaintyFilter = "All";   // All | APPROXIMATE | ESTIMATED | UNVERIFIED | UNDETERMINED
    private string _searchQuery = "";
    private bool _oldestFirst = true;

    private Button _btnArchiveTab;
    private Button _btnTimelineTab;
    private Label _summaryPill;
    private LineEdit _searchInput;
    private Button _btnSort;
    private HBoxContainer _filterRow;

    private HBoxContainer _archivePane;
    private VBoxContainer _clueListBox;
    private VBoxContainer _clueDetailBox;
    private Button _btnPrev;
    private Button _btnNext;

    private Control _timelinePane;
    private VBoxContainer _timelineListBox;

    private bool _built = false;

    public override void _Ready()
    {
        SetAnchorsPreset(LayoutPreset.FullRect);
        BindState();
        BuildUi();
        RefreshAll();
    }

    public override void _ExitTree()
    {
        if (_subscribed && _state != null)
        {
            _state.DataChanged -= OnStateDataChanged;
            _subscribed = false;
        }
    }

    private void BindState()
    {
        _state = GetNodeOrNull<WorkstationState>("/root/WorkstationState");
        if (_state == null)
        {
            GD.PushWarning("EvidenceTimelineView: /root/WorkstationState autoload not found.");
            return;
        }
        if (!_subscribed)
        {
            _state.DataChanged += OnStateDataChanged;
            _subscribed = true;
        }
    }

    private void OnStateDataChanged()
    {
        if (_built)
            RefreshAll();
    }

    private void BuildUi()
    {
        if (_built) return;
        _built = true;

        var bg = new ColorRect { Color = ColContentBg, MouseFilter = MouseFilterEnum.Ignore };
        bg.SetAnchorsPreset(LayoutPreset.FullRect);
        AddChild(bg);

        var root = new VBoxContainer();
        root.SetAnchorsPreset(LayoutPreset.FullRect);
        root.AddThemeConstantOverride("separation", 8);
        AddChild(root);

        // 1. Sub-tab switcher + live counts
        var topRow = new HBoxContainer();
        topRow.AddThemeConstantOverride("separation", 8);
        root.AddChild(topRow);

        _btnArchiveTab = MakeSubTabBtn("Evidence Archive");
        _btnArchiveTab.Pressed += () => SwitchSubTab(0);
        topRow.AddChild(_btnArchiveTab);

        _btnTimelineTab = MakeSubTabBtn("Case Timeline");
        _btnTimelineTab.Pressed += () => SwitchSubTab(1);
        topRow.AddChild(_btnTimelineTab);

        var spacer = new Control { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        topRow.AddChild(spacer);

        var pillWrap = new PanelContainer();
        pillWrap.AddThemeStyleboxOverride("panel", MakeBox(ColPanelBg, ColBorder, 1, 10, 9, 3));
        _summaryPill = MakeLabel("", 10, ColInfo);
        pillWrap.AddChild(_summaryPill);
        topRow.AddChild(pillWrap);

        // 2. Search + chronological sort row
        var ctrlRow = new HBoxContainer();
        ctrlRow.AddThemeConstantOverride("separation", 6);
        root.AddChild(ctrlRow);

        _searchInput = new LineEdit
        {
            PlaceholderText = "Search clues, sources, events...",
            SizeFlagsHorizontal = SizeFlags.ExpandFill,
            CustomMinimumSize = new Vector2(140, 26),
            ClearButtonEnabled = true,
        };
        _searchInput.AddThemeStyleboxOverride("normal", MakeBox(ColRowBg, ColBorder, 1, 5, 8, 2));
        _searchInput.AddThemeStyleboxOverride("focus", MakeBox(ColPanelBg, ColAccent, 1, 5, 8, 2));
        _searchInput.AddThemeColorOverride("font_color", ColText);
        _searchInput.AddThemeColorOverride("font_placeholder_color", ColMuted);
        _searchInput.AddThemeFontSizeOverride("font_size", 11);
        _searchInput.TextChanged += txt => { _searchQuery = txt?.Trim() ?? ""; RefreshAll(); };
        ctrlRow.AddChild(_searchInput);

        _btnSort = MakeButton("Oldest -> Newest", ColPanelBg, ColBorder, ColInfo, 10, 5, 9, 3);
        _btnSort.CustomMinimumSize = new Vector2(118, 26);
        _btnSort.Pressed += () => { _oldestFirst = !_oldestFirst; RefreshAll(); };
        ctrlRow.AddChild(_btnSort);

        // 3. Filter pill row
        _filterRow = new HBoxContainer();
        _filterRow.AddThemeConstantOverride("separation", 4);
        root.AddChild(_filterRow);

        // 4. ARCHIVE PANE (left list + right detail inspector sized cleanly for 708px width)
        _archivePane = new HBoxContainer
        {
            SizeFlagsVertical = SizeFlags.ExpandFill,
            SizeFlagsHorizontal = SizeFlags.ExpandFill,
        };
        _archivePane.AddThemeConstantOverride("separation", 10);
        root.AddChild(_archivePane);

        var listPanel = new PanelContainer
        {
            SizeFlagsHorizontal = SizeFlags.ExpandFill,
            SizeFlagsStretchRatio = 1.02f,
            SizeFlagsVertical = SizeFlags.ExpandFill,
            CustomMinimumSize = new Vector2(0, 0),
        };
        listPanel.AddThemeStyleboxOverride("panel", MakeBox(ColPanelBg, ColBorder, 1, 6, 6, 6));
        _archivePane.AddChild(listPanel);

        var listScroll = new ScrollContainer
        {
            SizeFlagsVertical = SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
        };
        listPanel.AddChild(listScroll);

        _clueListBox = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _clueListBox.AddThemeConstantOverride("separation", 6);
        listScroll.AddChild(_clueListBox);

        var detailPanel = new PanelContainer
        {
            SizeFlagsHorizontal = SizeFlags.ExpandFill,
            SizeFlagsStretchRatio = 1.18f,
            SizeFlagsVertical = SizeFlags.ExpandFill,
            CustomMinimumSize = new Vector2(0, 0),
        };
        detailPanel.AddThemeStyleboxOverride("panel", MakeBox(ColPanelBg, ColBorder, 1, 6, 12, 10));
        _archivePane.AddChild(detailPanel);

        var detailVbox = new VBoxContainer { SizeFlagsVertical = SizeFlags.ExpandFill };
        detailVbox.AddThemeConstantOverride("separation", 8);
        detailPanel.AddChild(detailVbox);

        var detailScroll = new ScrollContainer
        {
            SizeFlagsVertical = SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
        };
        detailVbox.AddChild(detailScroll);

        _clueDetailBox = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _clueDetailBox.AddThemeConstantOverride("separation", 8);
        detailScroll.AddChild(_clueDetailBox);

        detailVbox.AddChild(new ColorRect { Color = ColBorder, CustomMinimumSize = new Vector2(0, 1) });

        var navRow = new HBoxContainer();
        navRow.AddThemeConstantOverride("separation", 8);
        detailVbox.AddChild(navRow);

        _btnPrev = MakeButton("<< Prev", ColRowBg, ColBorder, ColText, 11, 5, 8, 4);
        _btnPrev.SizeFlagsHorizontal = SizeFlags.ExpandFill;
        _btnPrev.Pressed += () => StepClue(-1);
        navRow.AddChild(_btnPrev);

        _btnNext = MakeButton("Next >>", ColPrimaryBtn, ColAccent, Colors.White, 11, 5, 8, 4);
        _btnNext.SizeFlagsHorizontal = SizeFlags.ExpandFill;
        _btnNext.Pressed += () => StepClue(1);
        navRow.AddChild(_btnNext);

        // 5. TIMELINE PANE (numbered chronological spine)
        var tlPanel = new PanelContainer
        {
            SizeFlagsVertical = SizeFlags.ExpandFill,
            SizeFlagsHorizontal = SizeFlags.ExpandFill,
            Visible = false,
        };
        tlPanel.AddThemeStyleboxOverride("panel", MakeBox(ColPanelBg, ColBorder, 1, 6, 8, 8));
        root.AddChild(tlPanel);
        _timelinePane = tlPanel;

        var tlScroll = new ScrollContainer
        {
            SizeFlagsVertical = SizeFlags.ExpandFill,
            HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
        };
        tlPanel.AddChild(tlScroll);

        _timelineListBox = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _timelineListBox.AddThemeConstantOverride("separation", 8);
        tlScroll.AddChild(_timelineListBox);
    }

    public void SwitchSubTab(int subTab)
    {
        if (_state == null) BindState();
        int s = Mathf.Clamp(subTab, 0, 1);
        if (_state != null) _state.EvidenceSubTab = s;
        RefreshAll();
    }

    private void StepClue(int delta)
    {
        var list = GetFilteredClues();
        if (list.Count == 0 || _state == null) return;
        int idx = list.FindIndex(c => c.ClueId == _state.SelectedClueId);
        idx = idx < 0 ? 0 : (idx + delta + list.Count) % list.Count;
        _state.SelectedClueId = list[idx].ClueId;
        RefreshAll();
    }

    public void RefreshAll()
    {
        if (_state == null)
        {
            BindState();
            if (_state == null) return;
        }

        int sub = Mathf.Clamp(_state.EvidenceSubTab, 0, 1);
        bool isArchive = (sub == 0);
        _archivePane.Visible = isArchive;
        _timelinePane.Visible = !isArchive;

        StyleSubTabBtn(_btnArchiveTab, isArchive);
        StyleSubTabBtn(_btnTimelineTab, !isArchive);
        _btnArchiveTab.Text = $"Evidence Archive ({_state.GetCollectedClueCount()}/{_state.Clues.Count})";
        _btnTimelineTab.Text = $"Case Timeline ({_state.TimelineEvents.Count})";
        _btnSort.Text = _oldestFirst ? "Oldest -> Newest" : "Newest -> Oldest";

        if (isArchive)
        {
            _summaryPill.Text = $"{_state.GetCollectedClueCount()} Collected · {_state.GetAvailableClueCount()} Pending";
            RebuildArchiveFilters();
            var clues = GetFilteredClues();
            RebuildClueList(clues);
            var selected = clues.FirstOrDefault(c => c.ClueId == _state.SelectedClueId) ?? clues.FirstOrDefault();
            if (selected != null) _state.SelectedClueId = selected.ClueId;
            RebuildClueDetail(selected);
        }
        else
        {
            _summaryPill.Text = $"{_state.TimelineEvents.Count} Chronological Events";
            RebuildTimelineFilters();
            var events = GetFilteredEvents();
            RebuildTimelineList(events);
        }
    }

    private void RebuildArchiveFilters()
    {
        ClearChildren(_filterRow);
        foreach (string st in new[] { "All", "Collected", "Pending" })
        {
            bool active = _statusFilter == st;
            Color accent = st == "Collected" ? ColGreen : (st == "Pending" ? ColAmber : ColAccent);
            Color bg = active ? (st == "Collected" ? ColGreenBg : (st == "Pending" ? ColAmberBg : new Color("#193055"))) : ColRowBg;
            var b = MakeButton(st, bg, active ? accent : ColBorder, active ? accent.Lightened(0.20f) : ColMuted, 10, 10, 8, 2);
            b.Pressed += () => { _statusFilter = st; RefreshAll(); };
            _filterRow.AddChild(b);
        }
        _filterRow.AddChild(new ColorRect { Color = ColBorder, CustomMinimumSize = new Vector2(1, 18) });
        foreach (string cat in new[] { "All", "Physical", "Forensic", "Digital", "Document", "Witness" })
        {
            bool active = _categoryFilter == cat;
            var b = MakeButton(cat, active ? new Color("#193055") : ColRowBg, active ? ColAccent : ColBorder, active ? ColText : ColMuted, 10, 10, 7, 2);
            b.Pressed += () => { _categoryFilter = cat; RefreshAll(); };
            _filterRow.AddChild(b);
        }
    }

    private void RebuildTimelineFilters()
    {
        ClearChildren(_filterRow);
        foreach (string cert in new[] { "All", "APPROXIMATE", "ESTIMATED", "UNVERIFIED", "UNDETERMINED" })
        {
            bool active = _certaintyFilter == cert;
            var (fg, bg) = CertaintyColors(cert);
            var b = MakeButton(cert == "All" ? "All Events" : cert, active ? bg : ColRowBg, active ? fg : ColBorder, active ? fg : ColMuted, 9, 10, 8, 2);
            b.Pressed += () => { _certaintyFilter = cert; RefreshAll(); };
            _filterRow.AddChild(b);
        }
    }

    private void RebuildClueList(List<WorkstationState.ClueEntry> clues)
    {
        ClearChildren(_clueListBox);
        if (clues.Count == 0)
        {
            _clueListBox.AddChild(MakeLabel("No evidence matches filter.", 11, ColMuted));
            return;
        }

        foreach (var clue in clues)
        {
            bool selected = clue.ClueId == _state.SelectedClueId;
            Color catCol = CategoryColor(clue.ClueType);

            var btn = new Button
            {
                SizeFlagsHorizontal = SizeFlags.ExpandFill,
                CustomMinimumSize = new Vector2(0, 56),
            };
            btn.AddThemeStyleboxOverride("normal", MakeBox(selected ? ColRowHover : ColRowBg, selected ? ColAccent : ColBorder, selected ? 2 : 1, 5));
            btn.AddThemeStyleboxOverride("hover", MakeBox(ColRowHover, ColAccent, 1, 5));
            btn.AddThemeStyleboxOverride("pressed", MakeBox(ColRowHover, ColAccent, 2, 5));
            btn.AddThemeStyleboxOverride("focus", MakeBox(ColRowHover, ColAccent, 2, 5));

            var m = new MarginContainer { MouseFilter = MouseFilterEnum.Ignore };
            m.SetAnchorsPreset(LayoutPreset.FullRect);
            m.AddThemeConstantOverride("margin_left", 6);
            m.AddThemeConstantOverride("margin_right", 8);
            m.AddThemeConstantOverride("margin_top", 5);
            m.AddThemeConstantOverride("margin_bottom", 5);
            btn.AddChild(m);

            var row = new HBoxContainer { MouseFilter = MouseFilterEnum.Ignore };
            row.AddThemeConstantOverride("separation", 8);
            m.AddChild(row);

            row.AddChild(new EvidenceIconTile
            {
                ClueType = clue.ClueType,
                Accent = catCol,
                CustomMinimumSize = new Vector2(36, 42),
            });

            var col = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill, MouseFilter = MouseFilterEnum.Ignore };
            col.AddThemeConstantOverride("separation", 2);
            col.Alignment = BoxContainer.AlignmentMode.Center;
            row.AddChild(col);

            var topLine = new HBoxContainer { MouseFilter = MouseFilterEnum.Ignore };
            topLine.AddThemeConstantOverride("separation", 5);
            col.AddChild(topLine);
            var idLbl = MakeLabel(clue.ClueId.Replace("_", " ").ToUpperInvariant(), 9, ColInfo);
            topLine.AddChild(idLbl);
            var sp = new Control { SizeFlagsHorizontal = SizeFlags.ExpandFill, MouseFilter = MouseFilterEnum.Ignore };
            topLine.AddChild(sp);
            topLine.AddChild(MakeBadge(
                clue.Collected ? "COLLECTED" : "PENDING",
                clue.Collected ? ColGreen : ColAmber,
                clue.Collected ? ColGreenBg : ColAmberBg,
                8
            ));

            var title = MakeLabel(clue.Title, 11, ColText);
            title.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
            col.AddChild(title);

            var sub = MakeLabel($"{FormatCategory(clue.ClueType)} · {clue.DiscoveredAt}", 9, ColMuted);
            sub.TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis;
            col.AddChild(sub);

            string cid = clue.ClueId;
            btn.Pressed += () => { _state.SelectedClueId = cid; RefreshAll(); };
            _clueListBox.AddChild(btn);
        }
    }

    private void RebuildClueDetail(WorkstationState.ClueEntry clue)
    {
        ClearChildren(_clueDetailBox);
        if (clue == null)
        {
            _clueDetailBox.AddChild(MakeLabel("Select an evidence record to inspect details.", 12, ColMuted));
            _btnPrev.Disabled = true;
            _btnNext.Disabled = true;
            return;
        }
        _btnPrev.Disabled = false;
        _btnNext.Disabled = false;

        Color catCol = CategoryColor(clue.ClueType);

        var headerRow = new HBoxContainer();
        headerRow.AddThemeConstantOverride("separation", 10);
        _clueDetailBox.AddChild(headerRow);

        headerRow.AddChild(new EvidenceIconTile
        {
            ClueType = clue.ClueType,
            Accent = catCol,
            Large = true,
            CustomMinimumSize = new Vector2(68, 68),
        });

        var hCol = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        hCol.AddThemeConstantOverride("separation", 4);
        hCol.Alignment = BoxContainer.AlignmentMode.Center;
        headerRow.AddChild(hCol);

        var title = MakeLabel(clue.Title, 15, ColText);
        title.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        hCol.AddChild(title);

        var badges = new HBoxContainer();
        badges.AddThemeConstantOverride("separation", 6);
        hCol.AddChild(badges);
        badges.AddChild(MakeBadge(clue.ClueId.Replace("_", " ").ToUpperInvariant(), ColInfo, ColRowBg, 9));
        badges.AddChild(MakeBadge(
            clue.Collected ? "COLLECTED" : "PENDING",
            clue.Collected ? ColGreen : ColAmber,
            clue.Collected ? ColGreenBg : ColAmberBg,
            9
        ));

        _clueDetailBox.AddChild(new ColorRect { Color = ColBorder, CustomMinimumSize = new Vector2(0, 1) });

        var desc = MakeLabel(clue.Description, 12, ColText);
        desc.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        _clueDetailBox.AddChild(desc);

        var metaPanel = new PanelContainer();
        metaPanel.AddThemeStyleboxOverride("panel", MakeBox(ColRowBg, ColBorder, 1, 5, 10, 8));
        _clueDetailBox.AddChild(metaPanel);

        var mc = new VBoxContainer();
        mc.AddThemeConstantOverride("separation", 5);
        metaPanel.AddChild(mc);
        mc.AddChild(MakeMetaRow("CATEGORY", FormatCategory(clue.ClueType)));
        mc.AddChild(MakeMetaRow("DISCOVERED", clue.DiscoveredAt));
        mc.AddChild(MakeMetaRow("SOURCE", clue.Source));
        mc.AddChild(MakeMetaRow("STATUS", clue.Collected ? "Catalogued in archive" : "Pending release / verification"));
    }

    private void RebuildTimelineList(List<WorkstationState.TimelineEventEntry> events)
    {
        ClearChildren(_timelineListBox);
        if (events.Count == 0)
        {
            _timelineListBox.AddChild(MakeLabel("No timeline events match filter.", 12, ColMuted));
            return;
        }

        int num = _oldestFirst ? 1 : events.Count;
        int step = _oldestFirst ? 1 : -1;

        foreach (var ev in events)
        {
            var (fg, bg) = CertaintyColors(ev.Certainty);

            var row = new HBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
            row.AddThemeConstantOverride("separation", 10);

            var spine = new VBoxContainer { CustomMinimumSize = new Vector2(28, 0) };
            spine.AddThemeConstantOverride("separation", 0);
            var dot = new PanelContainer { CustomMinimumSize = new Vector2(24, 24), SizeFlagsHorizontal = SizeFlags.ShrinkCenter };
            dot.AddThemeStyleboxOverride("panel", MakeBox(bg, fg, 1, 12));
            var dc = new CenterContainer();
            dc.AddChild(MakeLabel(num.ToString(), 10, fg));
            dot.AddChild(dc);
            spine.AddChild(dot);

            spine.AddChild(new ColorRect
            {
                Color = ColBorder,
                CustomMinimumSize = new Vector2(2, 0),
                SizeFlagsHorizontal = SizeFlags.ShrinkCenter,
                SizeFlagsVertical = SizeFlags.ExpandFill,
            });
            row.AddChild(spine);

            var card = new PanelContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
            card.AddThemeStyleboxOverride("panel", MakeBox(ColRowBg, ColBorder, 1, 6, 10, 8));
            row.AddChild(card);

            var col = new VBoxContainer();
            col.AddThemeConstantOverride("separation", 4);
            card.AddChild(col);

            var hdr = new HBoxContainer();
            hdr.AddThemeConstantOverride("separation", 6);
            col.AddChild(hdr);
            hdr.AddChild(MakeLabel(ev.TimeText, 11, ColInfo));
            hdr.AddChild(MakeBadge(ev.Certainty, fg, bg, 8));
            var eid = MakeLabel(ev.EventId.Replace("_", " ").ToUpperInvariant(), 9, ColMuted);
            eid.SizeFlagsHorizontal = SizeFlags.ExpandFill;
            eid.HorizontalAlignment = HorizontalAlignment.Right;
            hdr.AddChild(eid);

            var desc = MakeLabel(ev.Description, 11, ColText);
            desc.AutowrapMode = TextServer.AutowrapMode.WordSmart;
            col.AddChild(desc);

            if (!string.IsNullOrEmpty(ev.InvolvedLabels))
            {
                var inv = MakeLabel($"Involved: {ev.InvolvedLabels}", 10, ColMuted);
                inv.AutowrapMode = TextServer.AutowrapMode.WordSmart;
                col.AddChild(inv);
            }

            _timelineListBox.AddChild(row);
            num += step;
        }
    }

    private List<WorkstationState.ClueEntry> GetFilteredClues()
    {
        IEnumerable<WorkstationState.ClueEntry> q = _state.Clues;
        if (_statusFilter == "Collected") q = q.Where(c => c.Collected);
        else if (_statusFilter == "Pending") q = q.Where(c => !c.Collected);
        if (_categoryFilter != "All") q = q.Where(c => FormatCategory(c.ClueType) == _categoryFilter);
        if (!string.IsNullOrEmpty(_searchQuery))
        {
            string s = _searchQuery.ToLowerInvariant();
            q = q.Where(c =>
                c.Title.ToLowerInvariant().Contains(s) ||
                c.Description.ToLowerInvariant().Contains(s) ||
                c.Source.ToLowerInvariant().Contains(s) ||
                c.ClueId.ToLowerInvariant().Contains(s));
        }
        q = _oldestFirst ? q.OrderBy(c => c.DiscoveredAt).ThenBy(c => c.ClueId) : q.OrderByDescending(c => c.DiscoveredAt).ThenByDescending(c => c.ClueId);
        return q.ToList();
    }

    private List<WorkstationState.TimelineEventEntry> GetFilteredEvents()
    {
        IEnumerable<WorkstationState.TimelineEventEntry> q = _state.TimelineEvents;
        if (_certaintyFilter != "All") q = q.Where(e => e.Certainty == _certaintyFilter);
        if (!string.IsNullOrEmpty(_searchQuery))
        {
            string s = _searchQuery.ToLowerInvariant();
            q = q.Where(e =>
                e.Description.ToLowerInvariant().Contains(s) ||
                e.TimeText.ToLowerInvariant().Contains(s) ||
                e.InvolvedLabels.ToLowerInvariant().Contains(s));
        }
        return _oldestFirst ? q.ToList() : q.Reverse().ToList();
    }

    // ---- Style Helpers ----

    private static StyleBoxFlat MakeBox(Color bg, Color border, int bw, int radius, int px = 0, int py = 0) => new()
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
        ContentMarginLeft = px,
        ContentMarginRight = px,
        ContentMarginTop = py,
        ContentMarginBottom = py,
    };

    private static Label MakeLabel(string text, int fontSize, Color color)
    {
        var l = new Label { Text = text };
        l.AddThemeFontSizeOverride("font_size", fontSize);
        l.AddThemeColorOverride("font_color", color);
        return l;
    }

    private static PanelContainer MakeBadge(string text, Color fg, Color bg, int fontSize)
    {
        var p = new PanelContainer { MouseFilter = MouseFilterEnum.Ignore };
        p.AddThemeStyleboxOverride("panel", MakeBox(bg, new Color(fg.R, fg.G, fg.B, 0.70f), 1, 4, 5, 1));
        p.AddChild(MakeLabel(text, fontSize, fg));
        return p;
    }

    private static Button MakeSubTabBtn(string text)
    {
        var b = new Button { Text = text, CustomMinimumSize = new Vector2(150, 28) };
        b.AddThemeFontSizeOverride("font_size", 11);
        return b;
    }

    private static void StyleSubTabBtn(Button b, bool active)
    {
        b.AddThemeStyleboxOverride("normal", MakeBox(active ? new Color("#193055") : ColRowBg, active ? ColAccent : ColBorder, active ? 2 : 1, 5, 10, 4));
        b.AddThemeStyleboxOverride("hover", MakeBox(ColRowHover, ColAccent, 1, 5, 10, 4));
        b.AddThemeStyleboxOverride("pressed", MakeBox(new Color("#193055"), ColAccent, 2, 5, 10, 4));
        b.AddThemeColorOverride("font_color", active ? ColText : ColMuted);
    }

    private static Button MakeButton(string text, Color bg, Color border, Color fg, int fontSize, int radius, int px, int py)
    {
        var b = new Button { Text = text };
        b.AddThemeStyleboxOverride("normal", MakeBox(bg, border, 1, radius, px, py));
        b.AddThemeStyleboxOverride("hover", MakeBox(bg.Lightened(0.08f), ColAccent, 1, radius, px, py));
        b.AddThemeStyleboxOverride("pressed", MakeBox(ColRowHover, ColAccent, 1, radius, px, py));
        b.AddThemeColorOverride("font_color", fg);
        b.AddThemeColorOverride("font_hover_color", Colors.White);
        b.AddThemeFontSizeOverride("font_size", fontSize);
        return b;
    }

    private static HBoxContainer MakeMetaRow(string key, string value)
    {
        var r = new HBoxContainer();
        r.AddThemeConstantOverride("separation", 8);
        var k = MakeLabel(key, 9, ColInfo);
        k.CustomMinimumSize = new Vector2(76, 0);
        r.AddChild(k);
        var v = MakeLabel(value, 11, ColText);
        v.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        v.SizeFlagsHorizontal = SizeFlags.ExpandFill;
        r.AddChild(v);
        return r;
    }

    private static (Color Fg, Color Bg) CertaintyColors(string cert) => cert switch
    {
        "ESTIMATED" => (ColGreen, ColGreenBg),
        "UNVERIFIED" => (ColRed, ColRedBg),
        "UNDETERMINED" => (ColAmber, ColAmberBg),
        "APPROXIMATE" => (ColInfo, new Color("#152A47")),
        _ => (ColAccent, new Color("#152A47")),
    };

    private static string FormatCategory(string clueType) => clueType switch
    {
        "physical_evidence" => "Physical",
        "forensic_evidence" => "Forensic",
        "digital_evidence" => "Digital",
        "document" => "Document",
        "witness_statement" => "Witness",
        "financial_record" => "Financial",
        "circumstantial_evidence" => "Circumstantial",
        _ => "Evidence",
    };

    private static Color CategoryColor(string clueType) => clueType switch
    {
        "physical_evidence" => new Color("#D8A44C"),
        "forensic_evidence" => ColGreen,
        "digital_evidence" => ColAccent,
        "document" => new Color("#D2C274"),
        "witness_statement" => new Color("#A78BFA"),
        "financial_record" => new Color("#4ADE80"),
        "circumstantial_evidence" => ColRed,
        _ => ColInfo,
    };

    private static void ClearChildren(Node parent)
    {
        foreach (Node c in parent.GetChildren())
        {
            parent.RemoveChild(c);
            c.QueueFree();
        }
    }
}
