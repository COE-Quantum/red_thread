using Godot;

[GlobalClass]
public partial class OfficeInteractable : Area2D
{
    public enum InteractionKind
    {
        Inspect = 0,
        Door = 1,
        Keypad = 2,
        Lamp = 3,
        Seat = 4,
    }

    [Signal]
    public delegate void InteractedEventHandler(OfficeInteractable interactable);

    [Signal]
    public delegate void HoveredChangedEventHandler(OfficeInteractable interactable, bool isHovered);

    [Signal]
    public delegate void OccupancyChangedEventHandler(string seatId, bool occupied);

    [Export] public string object_id { get; set; } = "";
    [Export] public string display_name { get; set; } = "";
    [Export] public InteractionKind interaction_kind { get; set; } = InteractionKind.Inspect;
    [Export] public string prompt_verb { get; set; } = "Inspect";

    // Reusable approach / seat configuration (Part F - §14)
    [Export] public Vector2 approach_point { get; set; } = Vector2.Zero;
    [Export] public Vector2 entry_point { get; set; } = Vector2.Zero;
    [Export] public Vector2 exit_point { get; set; } = Vector2.Zero;
    [Export] public string face_dir { get; set; } = "";
    [Export] public string anim_style { get; set; } = "dossier";
    [Export] public Vector2 seat_anchor { get; set; } = Vector2.Zero;
    [Export] public string seat_orientation { get; set; } = "down";
    [Export] public bool seat_default_reading { get; set; } = false;
    [Export] public bool use_desk_work_pose { get; set; } = false;
    [Export] public NodePath foreground_overlay_path { get; set; } = new NodePath();
    [Export] public NodePath target_light_path { get; set; } = new NodePath();
    [Export] public NodePath target_sprite_path { get; set; } = new NodePath();

    public bool IsHovered { get; set; } = false;
    public bool IsOccupied { get; set; } = false;
    public Node Occupant { get; set; } = null;

    public override void _Ready()
    {
        InputPickable = true;
        Monitoring = true;
        Monitorable = true;
        InputEvent += OnInputEvent;
        MouseEntered += OnMouseEntered;
        MouseExited += OnMouseExited;
    }

    private void OnMouseEntered()
    {
        IsHovered = true;
        EmitSignal(SignalName.HoveredChanged, this, true);
    }

    private void OnMouseExited()
    {
        IsHovered = false;
        EmitSignal(SignalName.HoveredChanged, this, false);
    }

    private void OnInputEvent(Node viewport, InputEvent @event, long shapeIdx)
    {
        if (@event is InputEventMouseButton mb && mb.ButtonIndex == MouseButton.Left && mb.Pressed)
        {
            Trigger();
            GetViewport().SetInputAsHandled();
        }
    }

    public void Trigger()
    {
        EmitSignal(SignalName.Interacted, this);
    }

    public Vector2 GetEntryPosition()
    {
        if (entry_point != Vector2.Zero)
            return entry_point;
        if (approach_point != Vector2.Zero)
            return approach_point;
        return GlobalPosition + new Vector2(0, 28);
    }

    public Vector2 GetExitPosition()
    {
        if (exit_point != Vector2.Zero)
            return exit_point;
        return GetEntryPosition();
    }

    public Vector2 GetApproachPosition()
    {
        return GetEntryPosition();
    }

    public bool IsSeatAvailable()
    {
        return !IsOccupied;
    }

    public bool ClaimSeat(Node who)
    {
        if (IsOccupied && Occupant != who)
            return false;
        IsOccupied = true;
        Occupant = who;
        EmitSignal(SignalName.OccupancyChanged, object_id, true);
        return true;
    }

    public void ReleaseSeat(Node who = null)
    {
        if (!IsOccupied)
            return;
        if (who != null && Occupant != who)
            return;
        IsOccupied = false;
        Occupant = null;
        EmitSignal(SignalName.OccupancyChanged, object_id, false);
    }
}
