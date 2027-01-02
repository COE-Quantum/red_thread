using Godot;
using System.Threading.Tasks;

// Root script for res://scenes/detective_department.tscn (1114 x 835).
public partial class DetectiveDepartment : Node2D
{
    private ArnavController _player;
    private AnimatedSprite2D _doorAnim;
    private CollisionShape2D _doorBlocker;
    private Camera2D _camera;
    private DynamicRoomCamera _dynamicCam;
    private PanelContainer _promptPill;
    private Label _promptLabel;
    private Tween _promptTween;
    private bool _promptVisibleState;

    private CibWorkstation _workstation;
    private CibWorkstation _leadsMountedOn;
    private WorkstationState _wsState;
    private bool _suppressAutoOpenOnSit;

    private readonly System.Collections.Generic.Dictionary<string, OfficeInteractable> _interactablesById = new();
    private OfficeInteractable _hoveredInteractable;

    private bool _closeUp;
    private bool _leaving;
    private Vector2 _door;
    private Vector2 _spawnPos;
    private readonly Vector2 _size = new Vector2(1114, 835);

    private string _capturePath = "";
    private string _demoPose = "";
    private bool _fullRoomMode;
    private bool _demoPoseReady = true;
    private int _quitAfterFrames = -1;
    private int _renderedFrames;

    public override void _Ready()
    {
        _player = GetNodeOrNull<ArnavController>("Furniture/Arnav");
        _doorAnim = GetNodeOrNull<AnimatedSprite2D>("Entrance/DoorExitHinge/DoorExitAnim");
        _doorBlocker = GetNodeOrNull<CollisionShape2D>("Collisions/DoorExitBlocker/Shape");
        if (_player == null)
        {
            GD.PushError("R-103 needs the Arnav player under Furniture/Arnav.");
            SetProcess(false);
            SetProcessUnhandledInput(false);
            return;
        }

        _player.room_size = _size;
        _player.nav_bounds = new Rect2(70, 232, 990, 480);

        var entry = GetNodeOrNull<Node2D>("Entrance/DoorWood")
                 ?? GetNodeOrNull<Node2D>("Entrance/ExitDoor");
        _door = new Vector2(entry?.GlobalPosition.X ?? 555f, 700f);

        var marker = GetNodeOrNull<Marker2D>("SpawnFromCorridor");
        _spawnPos = marker?.GlobalPosition ?? new Vector2(614, 702);
        _player.GlobalPosition = _spawnPos;

        _doorAnim?.Play("closed");

        _camera = GetNodeOrNull<Camera2D>("SceneCamera");
        if (_camera == null)
        {
            _camera = new Camera2D { Name = "SceneCamera" };
            AddChild(_camera);
        }
        _camera.Enabled = true;
        _camera.MakeCurrent();

        _dynamicCam = new DynamicRoomCamera
        {
            Camera = _camera,
            Target = _player,
            RoomRect = new Rect2(Vector2.Zero, _size),
            BaseZoom = 1.15f,
            SitZoom = 1.32f,
            CloseupZoom = 1.50f,
            LookAheadWalkDist = 52.0f,
            LookAheadIdleDist = 18.0f,
            LookAheadSitDist = 36.0f,
            VerticalBias = -20.0f,
        };

        _promptPill = GetNodeOrNull<PanelContainer>("HudLayer/PromptPill");
        _promptLabel = GetNodeOrNull<Label>("HudLayer/PromptPill/PromptMargin/PromptLabel");
        if (_promptPill != null)
        {
            _promptPill.Visible = false;
            _promptPill.Modulate = new Color(1, 1, 1, 0);
        }

        ParseCliArgs();
        bool enteringFromCorridor = false;
        var rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
        if (rt != null)
        {
            string incomingSpawn = rt.ConsumeSpawnId();
            if (incomingSpawn == "from_corridor" && string.IsNullOrEmpty(_demoPose) && !_fullRoomMode)
                enteringFromCorridor = true;
            _player.HoldingDossier = rt.ConsumeCarriedDossier(_player.HoldingDossier);
        }

        _player.FacingDir = "up";
        _player.PlayCurrentIdle();
        _player.ActionTriggered += OnArnavActionTriggered;
        _player.SeatedChanged += OnPlayerSeatedChanged;

        _wsState = GetNodeOrNull<WorkstationState>("/root/WorkstationState");
        _wsState?.RecordRoomLocation("res://scenes/detective_department.tscn", "from_corridor");

        _workstation = GetNodeOrNull<CibWorkstation>("WorkstationLayer");
        if (_workstation == null)
        {
            var wsPacked = ResourceLoader.Load<PackedScene>("res://scenes/ui/cib_workstation.tscn");
            if (wsPacked != null)
            {
                _workstation = wsPacked.Instantiate<CibWorkstation>();
                AddChild(_workstation);
            }
        }
        if (_workstation != null)
        {
            _workstation.MinimizeRequested += OnWorkstationMinimizeRequested;
            _workstation.CloseRequested += OnWorkstationCloseRequested;
        }

        Node interactables = GetNodeOrNull("Interactables");
        if (interactables != null)
        {
            foreach (Node child in interactables.GetChildren())
            {
                if (child is OfficeInteractable ia)
                {
                    _interactablesById[ia.object_id] = ia;
                    ia.Interacted += OnInteractableClicked;
                    ia.HoveredChanged += OnInteractableHovered;
                }
            }
        }

        if (_fullRoomMode || !string.IsNullOrEmpty(_demoPose))
        {
            _demoPoseReady = false;
            CallDeferred(nameof(ApplyDemoPoseDeferred));
        }
        else if (enteringFromCorridor)
        {
            Callable.From(() => { _ = PlayEntryAnimation(); }).CallDeferred();
        }

        Refresh();
    }

    private void ParseCliArgs()
    {
        foreach (string arg in OS.GetCmdlineArgs())
            ProcessArg(arg);
        foreach (string arg in OS.GetCmdlineUserArgs())
            ProcessArg(arg);
    }

    private void ProcessArg(string arg)
    {
        if (arg.StartsWith("--capture-screenshot="))
            _capturePath = arg.Substring("--capture-screenshot=".Length).Trim().Trim('"');
        else if (arg.StartsWith("--quit-after=") && int.TryParse(arg.Substring("--quit-after=".Length), out int q))
            _quitAfterFrames = q;
        else if (arg.StartsWith("--demo-pose="))
            _demoPose = arg.Substring("--demo-pose=".Length).Trim();
        else if (arg == "--full-room")
            _fullRoomMode = true;
    }

    private async void ApplyDemoPoseDeferred()
    {
        if (_fullRoomMode || _demoPose == "full_room_no_player")
        {
            if (_player != null)
                _player.Visible = false;
        }
        else if (_demoPose == "with_arnav" && _player != null)
        {
            _player.GlobalPosition = _spawnPos;
            _player.FacingDir = "up";
            _player.PlayCurrentIdle();
        }
        else if ((_demoPose == "seat_chief_chair" || _demoPose == "seat_chief_read") && _player != null)
        {
            var seat = GetInteractable("seat_chief_chair");
            if (seat != null)
            {
                _suppressAutoOpenOnSit = true;
                _player.GlobalPosition = seat.GetEntryPosition();
                _player.HoldingDossier = (_demoPose == "seat_chief_read");
                await _player.SitInSeat(seat);
                _player.SeatedReading = (_demoPose == "seat_chief_read");
                _player.PlaySeatedLoop();
                _suppressAutoOpenOnSit = false;
                _closeUp = true;
            }
        }
        else if (_demoPose.StartsWith("workstation_") && _player != null)
        {
            var seat = GetInteractable("seat_chief_chair");
            if (seat != null)
            {
                _suppressAutoOpenOnSit = true;
                _player.GlobalPosition = seat.GetEntryPosition();
                _player.HoldingDossier = false;
                await _player.SitInSeat(seat);
                _player.SeatedReading = false;
                _player.PlaySeatedLoop();
                _suppressAutoOpenOnSit = false;
                _closeUp = true;
            }
            if (_workstation != null)
            {
                if (_demoPose == "workstation_desktop")
                {
                    _workstation.CloseCibApp();
                    _workstation.CloseRecycleBin();
                    OpenWorkstation(false);
                }
                else if (_demoPose == "workstation_bin")
                {
                    _workstation.CloseCibApp();
                    OpenWorkstation(false);
                    _workstation.OpenRecycleBin();
                }
                else
                {
                    int tab = _demoPose switch
                    {
                        "workstation_leads" => 1,
                        "workstation_evidence" => 2,
                        "workstation_timeline" => 2,
                        "workstation_locations" => 3,
                        _ => 0
                    };
                    if (_demoPose == "workstation_evidence")
                        _workstation.SwitchEvidenceSubTab(0);
                    else if (_demoPose == "workstation_timeline")
                        _workstation.SwitchEvidenceSubTab(1);
                    OpenWorkstation(true, tab);
                }
            }
        }
        Refresh();
        if (_dynamicCam != null && !_fullRoomMode && _demoPose != "full_room_no_player")
            _dynamicCam.Snap(GetViewportRect().Size);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        _demoPoseReady = true;
    }

    private async Task PlayEntryAnimation()
    {
        if (_doorAnim == null || _player == null)
            return;

        _leaving = true;
        _player.SetPhysicsProcess(false);
        _player.SetProcessUnhandledInput(false);
        if (_doorBlocker != null)
            _doorBlocker.Disabled = true;

        _doorAnim.Play("open");

        Vector2 thresholdStep = new Vector2(555, 703);
        _player.GlobalPosition = new Vector2(555, 728);
        _player.FacingDir = "up";
        _player.PlayWalk("up");

        Tween tw = CreateTween();
        tw.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
        tw.TweenProperty(_player, "global_position", thresholdStep, 0.22);
        await ToSignal(tw, Tween.SignalName.Finished);

        if (_spawnPos.DistanceTo(thresholdStep) > 2.0f)
        {
            _player.FacingDir = _spawnPos.X >= thresholdStep.X ? "right" : "left";
            _player.PlayWalk(_player.FacingDir);
            Tween tw2 = CreateTween();
            tw2.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
            tw2.TweenProperty(_player, "global_position", _spawnPos, 0.28);
            await ToSignal(tw2, Tween.SignalName.Finished);
        }

        _player.FacingDir = "up";
        _player.PlayCurrentIdle();
        _player.ActionTriggered += OnArnavActionTriggered;
        _player.SeatedChanged += OnPlayerSeatedChanged;

        _wsState = GetNodeOrNull<WorkstationState>("/root/WorkstationState");
        _wsState?.RecordRoomLocation("res://scenes/detective_department.tscn", "from_corridor");

        _workstation = GetNodeOrNull<CibWorkstation>("WorkstationLayer");
        if (_workstation == null)
        {
            var wsPacked = ResourceLoader.Load<PackedScene>("res://scenes/ui/cib_workstation.tscn");
            if (wsPacked != null)
            {
                _workstation = wsPacked.Instantiate<CibWorkstation>();
                AddChild(_workstation);
            }
        }
        if (_workstation != null)
        {
            _workstation.MinimizeRequested += OnWorkstationMinimizeRequested;
            _workstation.CloseRequested += OnWorkstationCloseRequested;
        }

        Node interactables = GetNodeOrNull("Interactables");
        if (interactables != null)
        {
            foreach (Node child in interactables.GetChildren())
            {
                if (child is OfficeInteractable ia)
                {
                    _interactablesById[ia.object_id] = ia;
                    ia.Interacted += OnInteractableClicked;
                    ia.HoveredChanged += OnInteractableHovered;
                }
            }
        }
        _doorAnim.Play("closing");
        await ToSignal(GetTree().CreateTimer(0.38), SceneTreeTimer.SignalName.Timeout);
        _doorAnim.Play("closed");
        if (_doorBlocker != null)
            _doorBlocker.Disabled = false;

        _player.SetPhysicsProcess(true);
        _player.SetProcessUnhandledInput(true);
        _leaving = false;
    }

    private async Task ExitToCorridor()
    {
        if (_leaving || _player == null)
            return;

        var rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
        if (rt == null || rt.IsTransitioning)
            return;
        if (_doorAnim == null)
        {
            GD.PushError("DoorExitAnim not found!");
            return;
        }

        _leaving = true;
        _player.SetPhysicsProcess(false);
        _player.SetProcessUnhandledInput(false);
        _player.Velocity = Vector2.Zero;
        if (_doorBlocker != null)
            _doorBlocker.Disabled = true;

        _doorAnim.Play("opening");
        await ToSignal(GetTree().CreateTimer(0.38), SceneTreeTimer.SignalName.Timeout);
        if (_doorAnim.SpriteFrames != null && _doorAnim.SpriteFrames.HasAnimation("open"))
            _doorAnim.Play("open");

        Vector2 thresholdStep = new Vector2(555, 703);
        if (_player.GlobalPosition.DistanceTo(thresholdStep) > 4.0f)
        {
            Vector2 sideTarget = new Vector2(555, _player.GlobalPosition.Y);
            _player.FacingDir = sideTarget.X >= _player.GlobalPosition.X ? "right" : "left";
            _player.PlayWalk(_player.FacingDir);
            Tween twSide = CreateTween();
            twSide.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
            twSide.TweenProperty(_player, "global_position", sideTarget, 0.22);
            await ToSignal(twSide, Tween.SignalName.Finished);
        }

        _player.FacingDir = "down";
        _player.PlayWalk("down");
        Tween tw = CreateTween();
        tw.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
        tw.TweenProperty(_player, "global_position", new Vector2(555, 728), 0.24);
        await ToSignal(tw, Tween.SignalName.Finished);

        rt.TransitionTo("res://scenes/corridor.tscn", "from_detectives", _player.HoldingDossier);
    }

    public OfficeInteractable GetInteractable(string objectId)
    {
        return _interactablesById.TryGetValue(objectId, out OfficeInteractable ia) ? ia : null;
    }

    private void OnInteractableClicked(OfficeInteractable ia)
    {
        if (_leaving || _player == null)
            return;
        _ = _player.RequestInteractWith(ia);
    }

    private void OnInteractableHovered(OfficeInteractable ia, bool hovered)
    {
        if (hovered)
            _hoveredInteractable = ia;
        else if (_hoveredInteractable == ia)
            _hoveredInteractable = null;
    }

    private void OnArnavActionTriggered(OfficeInteractable ia)
    {
    }

    private void OnPlayerSeatedChanged(bool isSeated, string seatId)
    {
        if (seatId != "seat_chief_chair")
            return;
        if (isSeated)
        {
            if (!_suppressAutoOpenOnSit)
                OpenWorkstation();
        }
        else
        {
            CloseWorkstationOnly();
            if (_wsState != null)
                _wsState.WorkstationMinimized = false;
        }
    }
    private void LoadLeadsUI()
{
    if (_leadsMountedOn == _workstation)
        return;

    var scene = ResourceLoader.Load<PackedScene>(
        "res://scenes/ui/leads_objective_overview.tscn"
    );

    if (scene == null)
    {
        GD.PushError("Leads UI scene not found");
        return;
    }

    Control leadsView = scene.Instantiate<Control>();

    _workstation.MountCustomLeadsView(leadsView);

    _leadsMountedOn = _workstation;
}

    public void OpenWorkstation(bool openCibImmediately = false, int? forcedTab = null)
    {
        if (_workstation == null || _player == null)
            return;
        _player.SetPhysicsProcess(false);
        _player.SetProcessUnhandledInput(false);
        _player.Velocity = Vector2.Zero;
        if (_promptPill != null)
            _promptPill.Visible = false;
            LoadLeadsUI();
        _workstation.OpenWorkstation(openCibImmediately, forcedTab);
    }

    private void CloseWorkstationOnly()
    {
        if (_workstation != null && _workstation.IsOpen)
            _workstation.CloseWorkstation();
        if (_player != null && !_leaving)
        {
            _player.SetPhysicsProcess(true);
            _player.SetProcessUnhandledInput(true);
        }
    }

    private void OnWorkstationMinimizeRequested()
    {
        CloseWorkstationOnly();
        if (_wsState != null)
            _wsState.WorkstationMinimized = true;
    }

    private void OnWorkstationCloseRequested()
    {
        CloseWorkstationOnly();
        if (_wsState != null)
            _wsState.WorkstationMinimized = false;
        if (_player != null && _player.IsSeated())
            _ = _player.StandUp();
    }

    private bool AtDoor() => _player != null && _player.GlobalPosition.DistanceTo(_door) <= 75;

    private void UpdateSoftPrompt()
    {
        if (_promptPill == null || _promptLabel == null || _player == null)
            return;
        string txt = "";
        if (!string.IsNullOrEmpty(_demoPose) || _fullRoomMode || _leaving || (_workstation != null && _workstation.IsOpen))
        {
            txt = "";
        }
        else if (_player.IsSeated() && _player.ActiveSeat != null)
        {
            string stanceHint = _player.SeatedReading ? "Work at Desk" : "Hold Dossier";
            txt = $"Press C to Open Workstation   •   [E] Stand Up   •   [Q] {stanceHint}";
        }
        else if (!_player.IsBusyTransition())
        {
            OfficeInteractable target = _hoveredInteractable ?? _player.NearestTarget;
            if (target != null)
                txt = target.object_id == "seat_chief_chair" ? "Press E to Use Computer" : "Press E to Sit";
            else if (AtDoor())
                txt = "Press E to Return to Corridor";
        }
        bool wantShow = !string.IsNullOrEmpty(txt);
        if (wantShow)
            _promptLabel.Text = txt;
        if (wantShow != _promptVisibleState)
        {
            _promptVisibleState = wantShow;
            if (_promptTween != null && _promptTween.IsRunning())
                _promptTween.Kill();
            _promptTween = CreateTween();
            _promptTween.SetTrans(Tween.TransitionType.Cubic).SetEase(Tween.EaseType.Out);
            if (wantShow)
            {
                _promptPill.Visible = true;
                _promptTween.TweenProperty(_promptPill, "modulate:a", 1.0f, 0.14);
            }
            else
            {
                _promptTween.TweenProperty(_promptPill, "modulate:a", 0.0f, 0.12);
                _promptTween.TweenCallback(Callable.From(() => _promptPill.Visible = false));
            }
        }
    }

    public override async void _Process(double delta)
    {
        if (_dynamicCam != null && !_fullRoomMode && _demoPose != "full_room_no_player")
        {
            _dynamicCam.Paused = false;
            _closeUp = _dynamicCam.CloseupActive;
            _dynamicCam.Update((float)delta, GetViewportRect().Size);
        }
        else
        {
            Refresh();
        }
        UpdateSoftPrompt();

        if ((!string.IsNullOrEmpty(_capturePath) || _quitAfterFrames > 0) && _demoPoseReady)
        {
            _renderedFrames++;
            const int captureFrame = 6;
            if (!string.IsNullOrEmpty(_capturePath) && _renderedFrames == captureFrame)
            {
                string savePath = _capturePath;
                _capturePath = "";
                if (_promptPill != null)
                    _promptPill.Visible = false;
                await ToSignal(RenderingServer.Singleton, RenderingServer.SignalName.FramePostDraw);
                Image img = GetViewport().GetTexture().GetImage();
                img?.SavePng(savePath);
            }
            if (_quitAfterFrames > 0 && _renderedFrames >= Mathf.Max(_quitAfterFrames, captureFrame + 2))
            {
                GetTree().Quit(0);
            }
        }
    }

    private void Refresh()
    {
        if (_camera == null || _player == null)
            return;
        if (_fullRoomMode || _demoPose == "full_room_no_player")
        {
            Vector2 view = GetViewportRect().Size;
            float zoom = Mathf.Min(view.X / _size.X, view.Y / _size.Y);
            if (zoom > 0)
                _camera.Zoom = Vector2.One * zoom;
            _camera.GlobalPosition = _size / 2;
            return;
        }
        if (_dynamicCam != null)
        {
            _dynamicCam.Snap(GetViewportRect().Size);
            _closeUp = _dynamicCam.CloseupActive;
        }
    }

    public override void _UnhandledInput(InputEvent e)
    {
        if (_leaving || _player == null || (_workstation != null && _workstation.IsOpen))
            return;

        if (_dynamicCam != null && _dynamicCam.HandleZoomInput(e, GetViewportRect().Size))
        {
            GetViewport().SetInputAsHandled();
            return;
        }

        if (e is InputEventKey key && key.Pressed && !key.Echo && key.Keycode == Key.C && _player.IsSeated() && _player.ActiveSeat?.object_id == "seat_chief_chair")
        {
            OpenWorkstation();
        }
        else if (e.IsActionPressed("toggle_camera"))
        {
            _closeUp = !_closeUp;
            if (_dynamicCam != null)
                _dynamicCam.CloseupActive = _closeUp;
        }
        else if (e.IsActionPressed("interact") && !_player.IsSeated() && _player.NearestTarget == null && AtDoor() && !_player.IsBusyTransition())
        {
            _ = ExitToCorridor();
        }
        else if (e is InputEventMouseButton m && m.Pressed && m.ButtonIndex == MouseButton.Left)
        {
            _player.WalkToPoint(GetGlobalMousePosition());
            return;
        }
        else
        {
            return;
        }

        GetViewport().SetInputAsHandled();
    }
}
