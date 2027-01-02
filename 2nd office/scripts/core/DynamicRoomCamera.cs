using Godot;

public sealed class DynamicRoomCamera
{
    public Camera2D Camera { get; set; }
    public ArnavController Target { get; set; }
    public Rect2 RoomRect { get; set; }

    public float BaseZoom { get; set; } = 1.15f;
    public float SitZoom { get; set; } = 1.32f;
    public float CloseupZoom { get; set; } = 1.50f;

    public float ZoomStep { get; set; } = 0.14f;
    public float MaxZoom { get; set; } = 2.10f;
    public float UserZoomOffset { get; private set; } = 0.0f;

    public float LookAheadWalkDist { get; set; } = 52.0f;
    public float LookAheadIdleDist { get; set; } = 18.0f;
    public float LookAheadSitDist { get; set; } = 36.0f;
    public float VerticalBias { get; set; } = -20.0f;

    public float LookAheadSmoothWalk { get; set; } = 4.2f;
    public float LookAheadSmoothIdle { get; set; } = 2.6f;
    public float PositionSmooth { get; set; } = 5.4f;
    public float ZoomSmooth { get; set; } = 4.6f;

    public bool CloseupActive { get; set; } = false;
    public bool Paused { get; set; } = false;

    public Vector2 CurrentLookAhead => _currentLookAhead;
    private Vector2 _currentLookAhead = Vector2.Zero;

    private CanvasLayer _zoomHudLayer;
    private PanelContainer _zoomPill;
    private Button _zoomResetBtn;

    public static Vector2 FacingToVector(string dir) => dir switch
    {
        "up" => Vector2.Up,
        "down" => Vector2.Down,
        "left" => Vector2.Left,
        "right" => Vector2.Right,
        "up_left" => new Vector2(-1, -1).Normalized(),
        "up_right" => new Vector2(1, -1).Normalized(),
        "down_left" => new Vector2(-1, 1).Normalized(),
        "down_right" => new Vector2(1, 1).Normalized(),
        _ => Vector2.Zero,
    };

    public bool IsSittingState()
    {
        if (Target == null)
            return false;
        return Target.CurrentState == ArnavController.State.SITTING_DOWN
            || Target.CurrentState == ArnavController.State.SEATED_IDLE;
    }

    private float GetBaseTargetZoom()
    {
        if (CloseupActive)
            return CloseupZoom;
        if (IsSittingState())
            return SitZoom;
        return BaseZoom;
    }

    public float GetMinZoom(Vector2 viewportSize)
    {
        float cap = Mathf.Min(BaseZoom, 1.08f);
        if (RoomRect.Size.X <= 1.0f || RoomRect.Size.Y <= 1.0f || viewportSize.X <= 1.0f || viewportSize.Y <= 1.0f)
            return Mathf.Clamp(0.80f, 0.76f, cap);
        float fitAll = Mathf.Min(viewportSize.X / RoomRect.Size.X, viewportSize.Y / RoomRect.Size.Y);
        return Mathf.Clamp(fitAll, 0.76f, cap);
    }

    public float GetDesiredZoom()
    {
        return Mathf.Clamp(GetBaseTargetZoom() + UserZoomOffset, 0.76f, MaxZoom);
    }

    public float GetDesiredZoom(Vector2 viewportSize)
    {
        return Mathf.Clamp(GetBaseTargetZoom() + UserZoomOffset, GetMinZoom(viewportSize), MaxZoom);
    }

    public void ZoomBy(float delta, Vector2 viewportSize)
    {
        float baseTarget = GetBaseTargetZoom();
        float minZoom = GetMinZoom(viewportSize);
        UserZoomOffset = Mathf.Clamp(UserZoomOffset + delta, minZoom - baseTarget, MaxZoom - baseTarget);
        UpdateZoomHudLabel(viewportSize);
    }

    public void ZoomIn(Vector2 viewportSize) => ZoomBy(ZoomStep, viewportSize);

    public void ZoomOut(Vector2 viewportSize) => ZoomBy(-ZoomStep, viewportSize);

    public void ResetZoom(Vector2 viewportSize)
    {
        CloseupActive = false;
        UserZoomOffset = 0.0f;
        UpdateZoomHudLabel(viewportSize);
    }

    public bool HandleZoomInput(InputEvent @event, Vector2 viewportSize)
    {
        if (Paused || Camera == null)
            return false;

        if (@event is InputEventMouseButton mb && mb.Pressed)
        {
            if (mb.ButtonIndex == MouseButton.WheelUp)
            {
                ZoomIn(viewportSize);
                return true;
            }
            if (mb.ButtonIndex == MouseButton.WheelDown)
            {
                ZoomOut(viewportSize);
                return true;
            }
        }
        else if (@event is InputEventKey ek && ek.Pressed)
        {
            if (ek.Keycode == Key.Equal || ek.Keycode == Key.Plus || ek.Keycode == Key.KpAdd)
            {
                ZoomIn(viewportSize);
                return true;
            }
            if (ek.Keycode == Key.Minus || ek.Keycode == Key.KpSubtract)
            {
                ZoomOut(viewportSize);
                return true;
            }
            if (ek.Keycode == Key.Key0 || ek.Keycode == Key.Kp0)
            {
                ResetZoom(viewportSize);
                return true;
            }
        }

        return false;
    }

    public Vector2 GetDesiredLookAhead()
    {
        if (Target == null)
            return Vector2.Zero;
        if (IsSittingState())
            return FacingToVector(Target.FacingDir) * LookAheadSitDist;
        if (Target.Velocity.LengthSquared() > 144.0f)
            return Target.Velocity.Normalized() * LookAheadWalkDist;
        return FacingToVector(Target.FacingDir) * LookAheadIdleDist;
    }

    public Vector2 ClampToRoom(Vector2 pos, float zoom, Vector2 viewportSize)
    {
        if (zoom <= 0.001f || viewportSize.X <= 1.0f || viewportSize.Y <= 1.0f)
            return RoomRect.GetCenter();
        float halfW = (viewportSize.X * 0.5f) / zoom;
        float halfH = (viewportSize.Y * 0.5f) / zoom;
        float cx = RoomRect.Size.X > halfW * 2.0f
            ? Mathf.Clamp(pos.X, RoomRect.Position.X + halfW, RoomRect.End.X - halfW)
            : RoomRect.GetCenter().X;
        float cy = RoomRect.Size.Y > halfH * 2.0f
            ? Mathf.Clamp(pos.Y, RoomRect.Position.Y + halfH, RoomRect.End.Y - halfH)
            : RoomRect.GetCenter().Y;
        return new Vector2(cx, cy);
    }

    public void Snap(Vector2 viewportSize)
    {
        if (Camera == null || Target == null)
            return;
        EnsureZoomHud(viewportSize);
        _currentLookAhead = GetDesiredLookAhead();
        float z = GetDesiredZoom(viewportSize);
        Camera.Zoom = new Vector2(z, z);
        Vector2 rawTarget = Target.GlobalPosition + new Vector2(0.0f, VerticalBias) + _currentLookAhead;
        Camera.GlobalPosition = ClampToRoom(rawTarget, z, viewportSize);
        UpdateZoomHudLabel(viewportSize);
    }

    public void Update(float delta, Vector2 viewportSize)
    {
        EnsureZoomHud(viewportSize);
        if (_zoomHudLayer != null)
            _zoomHudLayer.Visible = !Paused && DisplayServer.GetName() != "headless";

        if (Paused || Camera == null || Target == null)
            return;
        float dt = Mathf.Clamp(delta, 0.0f, 0.1f);
        bool isWalking = !IsSittingState() && Target.Velocity.LengthSquared() > 144.0f;

        Vector2 desiredLead = GetDesiredLookAhead();
        float leadRate = isWalking ? LookAheadSmoothWalk : LookAheadSmoothIdle;
        float aLead = 1.0f - Mathf.Exp(-leadRate * dt);
        _currentLookAhead = _currentLookAhead.Lerp(desiredLead, aLead);

        float desiredZoom = GetDesiredZoom(viewportSize);
        float aZoom = 1.0f - Mathf.Exp(-ZoomSmooth * dt);
        float z = Mathf.Lerp(Camera.Zoom.X, desiredZoom, aZoom);
        Camera.Zoom = new Vector2(z, z);

        Vector2 rawTarget = Target.GlobalPosition + new Vector2(0.0f, VerticalBias) + _currentLookAhead;
        Vector2 clampedTarget = ClampToRoom(rawTarget, z, viewportSize);
        float aPos = 1.0f - Mathf.Exp(-PositionSmooth * dt);
        Vector2 nextPos = Camera.GlobalPosition.Lerp(clampedTarget, aPos);
        Camera.GlobalPosition = ClampToRoom(nextPos, z, viewportSize);
        UpdateZoomHudLabel(viewportSize);
    }

    public void SetCloseup(bool active, bool instant, Vector2 viewportSize)
    {
        CloseupActive = active;
        if (instant)
            Snap(viewportSize);
        else
            UpdateZoomHudLabel(viewportSize);
    }

    private void EnsureZoomHud(Vector2 viewportSize)
    {
        if (_zoomHudLayer != null || Camera == null || DisplayServer.GetName() == "headless")
            return;
        Node roomRoot = Camera.GetParent();
        if (roomRoot == null || !GodotObject.IsInstanceValid(roomRoot))
            return;

        _zoomHudLayer = roomRoot.GetNodeOrNull<CanvasLayer>("ZoomHudLayer");
        if (_zoomHudLayer != null)
        {
            _zoomPill = _zoomHudLayer.GetNodeOrNull<PanelContainer>("ZoomPill");
            _zoomResetBtn = _zoomHudLayer.GetNodeOrNull<Button>("ZoomPill/Margin/Row/ResetBtn");
            return;
        }

        _zoomHudLayer = new CanvasLayer
        {
            Name = "ZoomHudLayer",
            Layer = 19,
            Visible = !Paused,
        };

        var panelStyle = new StyleBoxFlat
        {
            BgColor = new Color(0.08f, 0.07f, 0.06f, 0.86f),
            BorderWidthLeft = 1,
            BorderWidthTop = 1,
            BorderWidthRight = 1,
            BorderWidthBottom = 1,
            BorderColor = new Color(0.84f, 0.68f, 0.36f, 0.78f),
            CornerRadiusTopLeft = 12,
            CornerRadiusTopRight = 12,
            CornerRadiusBottomRight = 12,
            CornerRadiusBottomLeft = 12,
        };

        _zoomPill = new PanelContainer
        {
            Name = "ZoomPill",
            AnchorLeft = 1.0f,
            AnchorTop = 1.0f,
            AnchorRight = 1.0f,
            AnchorBottom = 1.0f,
            OffsetLeft = -118.0f,
            OffsetTop = -40.0f,
            OffsetRight = -14.0f,
            OffsetBottom = -12.0f,
            GrowHorizontal = Control.GrowDirection.Begin,
            GrowVertical = Control.GrowDirection.Begin,
        };
        _zoomPill.AddThemeStyleboxOverride("panel", panelStyle);

        var margin = new MarginContainer { Name = "Margin" };
        margin.AddThemeConstantOverride("margin_left", 6);
        margin.AddThemeConstantOverride("margin_right", 6);
        margin.AddThemeConstantOverride("margin_top", 2);
        margin.AddThemeConstantOverride("margin_bottom", 2);

        var row = new HBoxContainer { Name = "Row" };
        row.AddThemeConstantOverride("separation", 2);

        Button outBtn = MakeZoomButton("OutBtn", "−", "Zoom Out (- / Scroll Down)", 22);
        outBtn.Pressed += () =>
        {
            if (Camera != null && GodotObject.IsInstanceValid(Camera))
                ZoomOut(Camera.GetViewportRect().Size);
        };

        _zoomResetBtn = MakeZoomButton("ResetBtn", "100%", "Reset Zoom (0)", 44);
        _zoomResetBtn.Pressed += () =>
        {
            if (Camera != null && GodotObject.IsInstanceValid(Camera))
                ResetZoom(Camera.GetViewportRect().Size);
        };

        Button inBtn = MakeZoomButton("InBtn", "+", "Zoom In (+ / Scroll Up)", 22);
        inBtn.Pressed += () =>
        {
            if (Camera != null && GodotObject.IsInstanceValid(Camera))
                ZoomIn(Camera.GetViewportRect().Size);
        };

        row.AddChild(outBtn);
        row.AddChild(_zoomResetBtn);
        row.AddChild(inBtn);
        margin.AddChild(row);
        _zoomPill.AddChild(margin);
        _zoomHudLayer.AddChild(_zoomPill);
        roomRoot.AddChild(_zoomHudLayer);

        UpdateZoomHudLabel(viewportSize);
    }

    private static Button MakeZoomButton(string name, string text, string tooltip, float minWidth)
    {
        var btn = new Button
        {
            Name = name,
            Text = text,
            TooltipText = tooltip,
            Flat = true,
            FocusMode = Control.FocusModeEnum.None,
            MouseDefaultCursorShape = Control.CursorShape.PointingHand,
            CustomMinimumSize = new Vector2(minWidth, 22),
        };
        btn.AddThemeColorOverride("font_color", new Color(0.96f, 0.90f, 0.76f, 1.0f));
        btn.AddThemeColorOverride("font_hover_color", new Color(1.0f, 0.86f, 0.50f, 1.0f));
        btn.AddThemeColorOverride("font_pressed_color", new Color(0.84f, 0.68f, 0.36f, 1.0f));
        btn.AddThemeFontSizeOverride("font_size", 11);
        return btn;
    }

    private void UpdateZoomHudLabel(Vector2 viewportSize)
    {
        if (_zoomResetBtn == null || !GodotObject.IsInstanceValid(_zoomResetBtn))
            return;
        float baseZ = Mathf.Max(BaseZoom, 0.01f);
        float z = GetDesiredZoom(viewportSize);
        int pct = Mathf.RoundToInt((z / baseZ) * 100.0f);
        string label = $"{pct}%";
        if (_zoomResetBtn.Text != label)
            _zoomResetBtn.Text = label;
    }
}
