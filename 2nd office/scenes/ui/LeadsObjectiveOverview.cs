using Godot;
using System.Linq;

public partial class LeadsObjectiveOverview : Control
{
	private WorkstationState state;
	private ProgressBar caseProgress;
	private VBoxContainer leadsList;
	private Label leadTitle;
	private RichTextLabel leadInfo;
	private Button completeButton;
	private string priorityFilter = "ALL";
	private readonly ButtonGroup leadGroup = new ButtonGroup();

	public override void _Ready()
	{
		state = GetNode<WorkstationState>("/root/WorkstationState");
		caseProgress = GetNode<ProgressBar>("CaseProgress");
		leadsList = GetNode<VBoxContainer>("LeadsScroll/LeadsList");
		leadTitle = GetNode<Label>("DetailsPanel/LeadTitle");
		leadInfo = GetNode<RichTextLabel>("DetailsPanel/LeadInfo");
		completeButton = GetNode<Button>("DetailsPanel/CompleteButton");
		completeButton.Pressed += ToggleObjective;
		completeButton.Disabled = true;
		GetNode<Button>("PriorityFilters/AllButton").Pressed
		+= () => SetFilter("ALL");

		GetNode<Button>("PriorityFilters/HighButton").Pressed
		+= () => SetFilter("HIGH");

		GetNode<Button>("PriorityFilters/MediumButton").Pressed
		+= () => SetFilter("MEDIUM");

		StyleControls();
		StyleFilters();
		RefreshUI();
		state.DataChanged += RefreshUI;
	}

	private void RefreshUI()
	{
		caseProgress.Value = state.GetProgressPercent();
		ShowLeads();
	}
	
	private void ShowLeads()
{
	foreach (Node child in leadsList.GetChildren())
		child.QueueFree();

	AddSection("PENDING LEADS", false);
	AddSection("COMPLETED OBJECTIVES", true);
}

private void AddSection(string title, bool completed)
{
	Label heading = new Label();

	int count = state.Leads.Count(lead =>
	lead.Completed == completed &&
	(completed || priorityFilter == "ALL" ||
	lead.Priority == priorityFilter));
	heading.Text = $"{title} ({count})";

	Color color = completed
		? new Color("#36B78B")
		: new Color("#E5B044");

	heading.AddThemeColorOverride("font_color", color);
	heading.AddThemeFontSizeOverride("font_size", 13);

	leadsList.AddChild(heading);

	foreach (var lead in state.Leads)
	{
		if (lead.Completed != completed)
			continue;
			if (!completed && priorityFilter != "ALL"
			&& lead.Priority != priorityFilter)
			continue;

		Button card = new Button();
		card.ToggleMode = true;
		card.ButtonGroup = leadGroup;
		card.ButtonPressed = state.SelectedLeadId == lead.LeadId;

		card.AddThemeStyleboxOverride("normal",
		  CreateCardStyle("#131F35", "#243B5E"));

		card.AddThemeStyleboxOverride("hover",
		  CreateCardStyle("#1B2D4B", "#3B82F6"));

		card.AddThemeStyleboxOverride("pressed",
		  CreateCardStyle("#1B2D4B", "#3B82F6"));

		card.AddThemeStyleboxOverride("hover_pressed",
		  CreateCardStyle("#1B2D4B", "#3B82F6"));

		card.AddThemeColorOverride("font_color",
			new Color("#E8EEF7"));

		card.Text = completed
			? "✓ " + lead.Title
			: lead.Title;

		card.CustomMinimumSize = new Vector2(0, 55);
		card.Alignment = HorizontalAlignment.Left;
		card.AutowrapMode = TextServer.AutowrapMode.WordSmart;
		card.TooltipText = lead.Title;

		card.AddThemeFontSizeOverride("font_size", 12);

		if (completed)
			card.AddThemeColorOverride("font_color", color);

		card.Pressed += () =>
		{
			state.SelectedLeadId = lead.LeadId;
			ShowDetails(lead);
		};

		leadsList.AddChild(card);
		if (!completed)
		AddPriorityBadge(card, lead.Priority);
	}
}
	private void ShowDetails(WorkstationState.LeadEntry lead)
{
	leadTitle.Text = lead.Title;
	completeButton.Disabled = false;
	
	completeButton.Text = lead.Completed
	? "Reopen Lead"
	: "Mark Objective Completed";

	leadInfo.Text =
		$"[color=#E5B044]Priority: {lead.Priority}[/color]\n\n" +
		$"[color=#7EA8DE]Status: {lead.Status}[/color]\n\n" +
		$"Category: {lead.Category}\n\n" +
		$"Related Target: {lead.RelatedTarget}\n\n" +
		$"[b]Investigation Brief[/b]\n\n" +
		lead.Detail;
}
	private void ToggleObjective()
	{
	state.ToggleLeadCompleted(state.SelectedLeadId);

	var lead = state.GetLead(state.SelectedLeadId);

	if (lead != null)
		ShowDetails(lead);
	}
	private StyleBoxFlat CreateCardStyle(string background, string border)
{
	StyleBoxFlat style = new StyleBoxFlat();

	style.BgColor = new Color(background);
	style.BorderColor = new Color(border);

	style.SetBorderWidthAll(1);
	style.SetCornerRadiusAll(5);

	style.ContentMarginLeft = 10;
	style.ContentMarginRight = 85;

	return style;
}
private void AddPriorityBadge(Button card, string priority)
{
	Label badge = new Label();
	badge.Text = priority;

	bool high = priority == "HIGH";

	StyleBoxFlat style = new StyleBoxFlat();

	style.BgColor = new Color(
		high ? "#3C2E13" : "#1B2D4B");

	style.SetCornerRadiusAll(4);

	badge.AddThemeStyleboxOverride("normal", style);

	badge.AddThemeColorOverride("font_color",
		new Color(high ? "#E5B044" : "#7EA8DE"));

	badge.AddThemeFontSizeOverride("font_size", 10);

	badge.HorizontalAlignment = HorizontalAlignment.Center;
	badge.VerticalAlignment = VerticalAlignment.Center;
	badge.MouseFilter = Control.MouseFilterEnum.Ignore;

	card.AddChild(badge);

	badge.SetAnchorsPreset(LayoutPreset.CenterRight);
	badge.OffsetLeft = -78;
	badge.OffsetRight = -8;
	badge.OffsetTop = -11;
	badge.OffsetBottom = 11;
}
private void StyleControls()
{
	Panel panel = GetNode<Panel>("DetailsPanel");

	StyleBoxFlat panelStyle = new StyleBoxFlat();

	panelStyle.BgColor = new Color("#131F35");
	panelStyle.BorderColor = new Color("#243B5E");
	panelStyle.SetBorderWidthAll(1);
	panelStyle.SetCornerRadiusAll(6);

	panel.AddThemeStyleboxOverride("panel", panelStyle);

	StyleBoxFlat buttonStyle = new StyleBoxFlat();

	buttonStyle.BgColor = new Color("#2F6FED");
	buttonStyle.SetCornerRadiusAll(5);

	completeButton.AddThemeStyleboxOverride(
		"normal", buttonStyle);

	StyleBoxFlat hoverStyle = new StyleBoxFlat();

	hoverStyle.BgColor = new Color("#3B82F6");
	hoverStyle.SetCornerRadiusAll(5);

	completeButton.AddThemeStyleboxOverride(
		"hover", hoverStyle);

	leadTitle.AddThemeColorOverride(
		"font_color", new Color("#E8EEF7"));
}
private void StyleFilters()
{
	var filters = GetNode<HBoxContainer>("PriorityFilters");

	foreach (Button button in filters.GetChildren())
	{
		bool selected = button.Text.Trim().ToUpper() == priorityFilter;

		StyleBoxFlat style = new StyleBoxFlat();

		style.BgColor = new Color(
			selected ? "#2F6FED" : "#131F35");

		style.BorderColor = new Color("#243B5E");
		style.SetBorderWidthAll(1);
		style.SetCornerRadiusAll(5);

		button.AddThemeStyleboxOverride("normal", style);
		button.AddThemeFontSizeOverride("font_size", 12);
	}
}
private void SetFilter(string priority)
{
	priorityFilter = priority;
	StyleFilters();
	ShowLeads();
}

	public override void _ExitTree()
	{
		if (state != null)
			state.DataChanged -= RefreshUI;
	}
}
