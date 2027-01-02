using Godot;
using Godot.Collections;
using System.Threading.Tasks;

public partial class BriefingRoom : Node2D
{
    [Signal]
    public delegate void InteractionPerformedEventHandler(string objectId, Dictionary result);

    private const float ROOM_W = 1103.0f;
    private const float ROOM_H = 828.0f;
    private const float VIEWPORT_W = 1114.0f;
    private const float VIEWPORT_H = 835.0f;
    private const float DEFAULT_ZOOM = 1.16f;
    private const float CLOSEUP_ZOOM = 1.48f;

    public bool DoorOpen { get; private set; } = false;
    public bool CloseupCameraActive { get; private set; } = false;
    private bool _exitArmed = false;
    private bool _leaving = false;

    private readonly System.Collections.Generic.Dictionary<string, OfficeInteractable> _interactablesById = new();
    private OfficeInteractable _hoveredInteractable = null;
    private bool _promptVisibleState = false;
    private Tween _promptTween = null;
    private Tween _camTween = null;
    private Tween _doorLightTween = null;

    private string _capturePath = "";
    private string _demoPose = "";
    private bool _fullRoomMode = false;
    private bool _demoPoseReady = true;
    private int _quitAfterFrames = -1;
    private int _renderedFrames = 0;

    private AnimatedSprite2D _doorAnim;
    private CollisionShape2D _doorBlocker;
    private Area2D _corridorExitTrigger;
    private Marker2D _spawnFromCorridor;
    private PointLight2D _doorSpillLight;
    private ArnavController _arnav;
    private Camera2D _sceneCamera;
    private DynamicRoomCamera _dynamicCam;
    private PanelContainer _promptPill;
    private Label _promptLabel;
    private EvidenceArchiveView _archiveView;
    private Button _hudTimelineBtn;

    public override void _Ready()
    {
        _doorAnim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorBriefingHinge/DoorBriefingAnim");
        _doorBlocker = GetNodeOrNull<CollisionShape2D>("Collisions/DoorBriefingBlocker/Shape");
        _corridorExitTrigger = GetNodeOrNull<Area2D>("WallFixtures/DoorBriefingHinge/CorridorExitTrigger");
        _spawnFromCorridor = GetNodeOrNull<Marker2D>("SpawnFromCorridor");
        _doorSpillLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightDoorSpill");
        _arnav = GetNodeOrNull<ArnavController>("Furniture/Arnav");
        _sceneCamera = GetNodeOrNull<Camera2D>("SceneCamera");
        _promptPill = GetNodeOrNull<PanelContainer>("HudLayer/PromptPill");
        _promptLabel = GetNodeOrNull<Label>("HudLayer/PromptPill/PromptMargin/PromptLabel");

        if (_promptPill != null)
        {
            _promptPill.Visible = false;
            _promptPill.Modulate = new Color(1, 1, 1, 0);
        }

        if (_doorAnim != null)
        {
            _doorAnim.Play("closed");
            _doorAnim.AnimationFinished += OnDoorAnimationFinished;
        }

        if (_doorSpillLight != null)
        {
            _doorSpillLight.Enabled = false;
            _doorSpillLight.Energy = 0.0f;
        }

        if (_arnav != null)
        {
            _arnav.ActionTriggered += OnArnavActionTriggered;
            if (_spawnFromCorridor != null)
                _arnav.GlobalPosition = _spawnFromCorridor.GlobalPosition;
            RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
            if (rt != null)
            {
                rt.ConsumeSpawnId();
                _arnav.HoldingDossier = rt.ConsumeCarriedDossier(_arnav.HoldingDossier);
            }
            _arnav.FacingDir = "down";
            _arnav.PlayCurrentIdle();
        }

        if (_corridorExitTrigger != null)
            _corridorExitTrigger.BodyEntered += OnExitTriggerEntered;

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

        SetupArchiveOverlay();
        _dynamicCam = new DynamicRoomCamera
        {
            Camera = _sceneCamera,
            Target = _arnav,
            RoomRect = new Rect2(0, 0, ROOM_W, ROOM_H),
            BaseZoom = DEFAULT_ZOOM,
            SitZoom = 1.32f,
            CloseupZoom = CLOSEUP_ZOOM,
            LookAheadWalkDist = 52.0f,
            LookAheadIdleDist = 18.0f,
            LookAheadSitDist = 36.0f,
            VerticalBias = -18.0f,
        };
        SnapCamera();
        ParseCliArgs();
        if (_fullRoomMode || _demoPose == "full_room_no_player")
            _dynamicCam.Paused = true;
        if (_fullRoomMode || !string.IsNullOrEmpty(_demoPose))
        {
            _demoPoseReady = false;
            CallDeferred(nameof(ApplyDemoPoseDeferred));
        }
        else
        {
            GetTree().CreateTimer(0.5).Timeout += () => _exitArmed = true;
        }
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
            if (_arnav != null)
                _arnav.Visible = false;
            if (_sceneCamera != null)
            {
                _sceneCamera.Zoom = new Vector2(DEFAULT_ZOOM, DEFAULT_ZOOM);
                _sceneCamera.GlobalPosition = new Vector2(ROOM_W * 0.5f, ROOM_H * 0.5f);
            }
        }
        else if (_demoPose == "with_arnav" && _arnav != null)
        {
            _arnav.GlobalPosition = new Vector2(920.0f, 440.0f);
            _arnav.FacingDir = "left";
            _arnav.PlayCurrentIdle();
            SnapCamera();
        }
        else if (_demoPose == "door_open" && _arnav != null)
        {
            SetDoorOpen(true, true);
            _arnav.GlobalPosition = new Vector2(944.0f, 304.0f);
            _arnav.FacingDir = "up";
            _arnav.PlayCurrentIdle();
            SnapCamera();
        }
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        _demoPoseReady = true;
    }

    public override async void _Process(double delta)
    {
        if (!_fullRoomMode && _demoPose != "full_room_no_player" && _dynamicCam != null)
            _dynamicCam.Update((float)delta, GetViewportRect().Size);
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

    private Vector2 ClampedCam(Vector2 pos, float z)
    {
        float hw = (VIEWPORT_W * 0.5f) / z;
        float hh = (VIEWPORT_H * 0.5f) / z;
        float tx = ROOM_W <= hw * 2.0f ? ROOM_W * 0.5f : Mathf.Clamp(pos.X, hw, ROOM_W - hw);
        float ty = ROOM_H <= hh * 2.0f ? ROOM_H * 0.5f : Mathf.Clamp(pos.Y, hh, ROOM_H - hh);
        return new Vector2(tx, ty);
    }

    private void SnapCamera()
    {
        if (_dynamicCam != null)
        {
            _dynamicCam.Snap(new Vector2(VIEWPORT_W, VIEWPORT_H));
            return;
        }
        if (_sceneCamera == null)
            return;
        float z = CloseupCameraActive ? CLOSEUP_ZOOM : DEFAULT_ZOOM;
        _sceneCamera.Zoom = new Vector2(z, z);
        _sceneCamera.GlobalPosition = ClampedCam((CloseupCameraActive && _arnav != null) ? _arnav.GlobalPosition : new Vector2(ROOM_W * 0.5f, ROOM_H * 0.5f), z);
    }

    public void SetCloseupCamera(bool active, bool instant = false)
    {
        CloseupCameraActive = active;
        if (_dynamicCam != null)
        {
            _dynamicCam.SetCloseup(active, instant, GetViewportRect().Size);
            return;
        }
        if (_sceneCamera == null)
            return;
        float z = active ? CLOSEUP_ZOOM : DEFAULT_ZOOM;
        _sceneCamera.Zoom = new Vector2(z, z);
    }

    public override void _UnhandledInput(InputEvent @event)
    {
        if (@event is InputEventKey ek && ek.Pressed && !ek.Echo && ek.Keycode == Key.J && !_leaving && _archiveView != null)
        {
            _archiveView.Toggle(EvidenceArchiveView.TabKind.Timeline);
            GetViewport().SetInputAsHandled();
            return;
        }
        if (_archiveView != null && _archiveView.IsOpen)
            return;
        if (_dynamicCam != null && _dynamicCam.HandleZoomInput(@event, GetViewportRect().Size))
        {
            GetViewport().SetInputAsHandled();
            return;
        }
        if (@event.IsActionPressed("toggle_camera"))
        {
            SetCloseupCamera(!(_dynamicCam?.CloseupActive ?? CloseupCameraActive));
            GetViewport().SetInputAsHandled();
            return;
        }
        if (@event is InputEventMouseButton mb && mb.ButtonIndex == MouseButton.Left && mb.Pressed && _arnav != null && !_leaving && _hoveredInteractable == null)
        {
            _arnav.WalkToPoint(GetGlobalMousePosition());
        }
    }

    private void OnInteractableClicked(OfficeInteractable ia)
    {
        if (_leaving)
            return;
        if (_arnav != null)
            _ = _arnav.RequestInteractWith(ia);
        else
            HandleInteraction(ia);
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
        HandleInteraction(ia);
    }

    private void OnExitTriggerEntered(Node2D body)
    {
        if (body != _arnav || !_exitArmed || _leaving || !string.IsNullOrEmpty(_demoPose) || !DoorOpen)
            return;
        _leaving = true;
        RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
        if (rt != null && !rt.IsTransitioning)
            rt.TransitionTo("res://scenes/corridor.tscn", "from_briefing", _arnav.HoldingDossier);
    }

    private void UpdateSoftPrompt()
    {
        if (_promptPill == null || _promptLabel == null || _arnav == null)
            return;
        string txt = "";
        if (!_leaving && (_archiveView == null || !_archiveView.IsOpen) && !_arnav.IsBusyTransition())
        {
            if (_arnav.NearestTarget != null)
                txt = $"Press E to {ContextualVerb(_arnav.NearestTarget)}";
            else if (_hoveredInteractable != null)
                txt = $"Click to {ContextualVerb(_hoveredInteractable)}";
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

    private string ContextualVerb(OfficeInteractable ia) => ia.object_id switch
    {
        "door_briefing_exit" => "Return to Corridor",
        _ => !string.IsNullOrEmpty(ia.prompt_verb) ? ia.prompt_verb : "Inspect " + ia.display_name,
    };

    public OfficeInteractable GetInteractable(string objectId)
    {
        return _interactablesById.TryGetValue(objectId, out OfficeInteractable ia) ? ia : null;
    }

    public Dictionary TriggerInteractable(string objectId)
    {
        OfficeInteractable ia = GetInteractable(objectId);
        if (ia == null)
            return new Dictionary { { "ok", false }, { "error", "Unknown interactable: " + objectId } };
        return HandleInteraction(ia);
    }

    private Dictionary HandleInteraction(OfficeInteractable ia)
    {
        var result = new Dictionary
        {
            { "ok", true },
            { "object_id", ia.object_id },
            { "kind", (int)ia.interaction_kind },
        };

        switch (ia.object_id)
        {
            case "door_briefing_exit":
                result["returning_to_corridor"] = true;
                if (DisplayServer.GetName() == "headless")
                    SetDoorOpen(true, true);
                else
                    _ = ExitToCorridorSequence();
                break;

            case "screen_map":
                _archiveView?.OpenTimeline("event_011");
                result["opened_timeline"] = "event_011";
                break;

            case "screen_cctv":
                _archiveView?.OpenTimeline("event_015");
                result["opened_timeline"] = "event_015";
                break;

            case "table_conference":
                _archiveView?.OpenTimeline();
                result["opened_timeline"] = "all";
                break;

            case "chair_head":
                _archiveView?.OpenArchive("clue_004");
                result["opened_archive"] = "clue_004";
                break;
        }

        EmitSignal(SignalName.InteractionPerformed, ia.object_id, result);
        return result;
    }

    private async Task ExitToCorridorSequence()
    {
        if (_leaving)
            return;
        _leaving = true;
        if (!DoorOpen)
        {
            SetDoorOpen(true);
            await ToSignal(GetTree().CreateTimer(0.32), SceneTreeTimer.SignalName.Timeout);
        }
        if (_arnav != null && _spawnFromCorridor != null)
        {
            _arnav.SetPhysicsProcess(false);
            _arnav.SetProcessUnhandledInput(false);
            _arnav.Velocity = Vector2.Zero;
            Tween tw = CreateTween();
            tw.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
            tw.TweenProperty(_arnav, "global_position", _spawnFromCorridor.GlobalPosition + new Vector2(0, -18), 0.22);
            _arnav.FacingDir = "up";
            _arnav.PlayWalk("up");
            await ToSignal(tw, Tween.SignalName.Finished);
        }
        RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
        rt?.TransitionTo("res://scenes/corridor.tscn", "from_briefing", _arnav != null && _arnav.HoldingDossier);
    }

    public void SetDoorOpen(bool openState, bool instant = false)
    {
        DoorOpen = openState;
        if (_doorBlocker != null)
            _doorBlocker.Disabled = openState;

        if (instant)
        {
            _doorAnim?.Play(openState ? "open" : "closed");
            if (_doorSpillLight != null)
            {
                _doorSpillLight.Enabled = openState;
                _doorSpillLight.Energy = openState ? 0.30f : 0.0f;
            }
            return;
        }

        _doorAnim?.Play(openState ? "opening" : "closing");
        TweenDoorLight(openState);
    }

    private void OnDoorAnimationFinished()
    {
        if (_doorAnim == null)
            return;
        if (_doorAnim.Animation == "opening")
            _doorAnim.Play("open");
        else if (_doorAnim.Animation == "closing")
            _doorAnim.Play("closed");
    }

    private void TweenDoorLight(bool turnOn)
    {
        if (_doorSpillLight == null)
            return;
        if (_doorLightTween != null && _doorLightTween.IsRunning())
            _doorLightTween.Kill();
        _doorLightTween = CreateTween();
        _doorLightTween.SetTrans(Tween.TransitionType.Cubic).SetEase(Tween.EaseType.Out);
        if (turnOn)
        {
            _doorSpillLight.Enabled = true;
            _doorLightTween.TweenProperty(_doorSpillLight, "energy", 0.30f, 0.30);
        }
        else
        {
            _doorLightTween.TweenProperty(_doorSpillLight, "energy", 0.0f, 0.24);
            _doorLightTween.TweenCallback(Callable.From(() =>
            {
                if (!DoorOpen)
                    _doorSpillLight.Enabled = false;
            }));
        }
    }

    private void SetupArchiveOverlay()
    {
        _archiveView = new EvidenceArchiveView
        {
            Name = "EvidenceArchiveView",
            StartOpen = false,
            DefaultTab = EvidenceArchiveView.TabKind.Timeline,
        };
        _archiveView.OverlayVisibilityChanged += OnArchiveVisibilityChanged;
        AddChild(_archiveView);

        CanvasLayer hud = GetNodeOrNull<CanvasLayer>("HudLayer");
        if (hud != null)
        {
            _hudTimelineBtn = new Button
            {
                Name = "HudTimelineBtn",
                Text = "Case Timeline  [J]",
            };
            _hudTimelineBtn.SetAnchorsPreset(Control.LayoutPreset.TopRight);
            _hudTimelineBtn.OffsetLeft = -168;
            _hudTimelineBtn.OffsetRight = -14;
            _hudTimelineBtn.OffsetTop = 12;
            _hudTimelineBtn.OffsetBottom = 38;
            var style = new StyleBoxFlat
            {
                BgColor = new Color(0.08f, 0.07f, 0.06f, 0.88f),
                BorderColor = new Color(0.84f, 0.68f, 0.36f, 0.85f),
                BorderWidthLeft = 1,
                BorderWidthRight = 1,
                BorderWidthTop = 1,
                BorderWidthBottom = 1,
                CornerRadiusTopLeft = 10,
                CornerRadiusTopRight = 10,
                CornerRadiusBottomLeft = 10,
                CornerRadiusBottomRight = 10,
            };
            _hudTimelineBtn.AddThemeStyleboxOverride("normal", style);
            _hudTimelineBtn.AddThemeStyleboxOverride("hover", style);
            _hudTimelineBtn.AddThemeColorOverride("font_color", new Color(0.96f, 0.90f, 0.76f, 1.0f));
            _hudTimelineBtn.AddThemeFontSizeOverride("font_size", 11);
            _hudTimelineBtn.Pressed += () => _archiveView?.Toggle(EvidenceArchiveView.TabKind.Timeline);
            hud.AddChild(_hudTimelineBtn);
        }
    }

    private void OnArchiveVisibilityChanged(bool isOpen)
    {
        if (_arnav != null)
        {
            _arnav.SetPhysicsProcess(!isOpen);
        _arnav.SetProcessUnhandledInput(!isOpen);
            _arnav.Velocity = Vector2.Zero;
        }
    }
}
