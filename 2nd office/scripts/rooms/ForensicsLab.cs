using Godot;
using System.Threading.Tasks;

// Attach to the root Node2D of forensics_lab.tscn.
public partial class ForensicsLab : Node2D
{
    [Export] public string CorridorSpawnId { get; set; } = "from_forensics";

    private ArnavController _player;
    private AnimatedSprite2D _doorAnim;
    private CollisionShape2D _doorBlocker;
    private Camera2D _camera;
    private DynamicRoomCamera _dynamicCam;
    private PanelContainer _promptPill;
    private Label _promptLabel;
    private Tween _promptTween;
    private bool _promptVisibleState;

    private Rect2 _room;
    private Vector2 _exit;
    private bool _zoomed;
    private bool _leaving;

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
        var bg = GetNodeOrNull<Sprite2D>("Background");
        if (_player == null || bg?.Texture == null)
        {
            GD.PushError("ForensicsLab needs Furniture/Arnav and Background (Sprite2D).");
            SetProcess(false);
            SetProcessUnhandledInput(false);
            return;
        }

        _room = bg.GlobalTransform * bg.GetRect();
        _player.room_size = new Vector2(1120, 850);
        _player.nav_bounds = new Rect2(56, 224, 1008, 500);

        var marker = GetNodeOrNull<Marker2D>("SpawnFromCorridor");
        _exit = marker?.GlobalPosition ?? new Vector2(546, 680);
        _player.GlobalPosition = _exit;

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
            RoomRect = _room,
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

        if (_fullRoomMode || !string.IsNullOrEmpty(_demoPose))
        {
            _demoPoseReady = false;
            CallDeferred(nameof(ApplyDemoPoseDeferred));
        }
        else if (enteringFromCorridor)
        {
            Callable.From(() => { _ = PlayEntryAnimation(); }).CallDeferred();
        }

        UpdateView();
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
            _player.GlobalPosition = _exit;
            _player.FacingDir = "up";
            _player.PlayCurrentIdle();
        }
        UpdateView();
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
        _player.GlobalPosition = new Vector2(546, 735);
        _player.FacingDir = "up";
        _player.PlayWalk("up");

        Tween tw = CreateTween();
        tw.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
        tw.TweenProperty(_player, "global_position", _exit, 0.45);
        await ToSignal(tw, Tween.SignalName.Finished);

        _player.PlayCurrentIdle();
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
            GD.PushError("DoorExitAnim node not found!");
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

        _player.FacingDir = "down";
        _player.PlayWalk("down");

        Tween tween = CreateTween();
        tween.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
        tween.TweenProperty(_player, "global_position", new Vector2(546, 735), 0.35);
        await ToSignal(tween, Tween.SignalName.Finished);

        rt.TransitionTo("res://scenes/corridor.tscn", CorridorSpawnId, _player.HoldingDossier);
    }

    private bool NearDoor() => _player != null && _player.GlobalPosition.DistanceTo(_exit) <= 58;

    private void UpdateSoftPrompt()
    {
        if (_promptPill == null || _promptLabel == null)
            return;
        bool wantShow = NearDoor() && !_leaving && string.IsNullOrEmpty(_demoPose) && !_fullRoomMode;
        if (wantShow)
            _promptLabel.Text = "Press E to Return to Corridor";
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
            _zoomed = _dynamicCam.CloseupActive;
            _dynamicCam.Update((float)delta, GetViewportRect().Size);
        }
        else
        {
            UpdateView();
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

    private void UpdateView()
    {
        if (_camera == null || _player == null)
            return;
        if (_fullRoomMode || _demoPose == "full_room_no_player")
        {
            Vector2 view = GetViewportRect().Size;
            float z = Mathf.Min(view.X / _room.Size.X, view.Y / _room.Size.Y);
            if (z > 0)
                _camera.Zoom = Vector2.One * z;
            _camera.GlobalPosition = _room.GetCenter();
            return;
        }
        if (_dynamicCam != null)
        {
            _dynamicCam.Snap(GetViewportRect().Size);
            _zoomed = _dynamicCam.CloseupActive;
        }
    }

    public override void _UnhandledInput(InputEvent e)
    {
        if (_leaving || _player == null)
            return;

        if (_dynamicCam != null && _dynamicCam.HandleZoomInput(e, GetViewportRect().Size))
        {
            GetViewport().SetInputAsHandled();
            return;
        }

        if (e.IsActionPressed("toggle_camera"))
        {
            _zoomed = !_zoomed;
            if (_dynamicCam != null)
                _dynamicCam.CloseupActive = _zoomed;
        }
        else if (e.IsActionPressed("interact") && NearDoor() && !_player.IsBusyTransition())
        {
            _ = ExitToCorridor();
        }
        else if (e is InputEventMouseButton mouse && mouse.Pressed && mouse.ButtonIndex == MouseButton.Left)
        {
            _player.WalkToPoint(GetGlobalMousePosition());
        }
        else
        {
            return;
        }

        GetViewport().SetInputAsHandled();
    }
}
