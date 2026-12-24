using Godot;
using Godot.Collections;
using System.Collections.Generic;

public partial class VerifyScene : SceneTree
{
    public override void _Initialize()
    {
        CallDeferred(nameof(RunVerification));
    }

    private async void RunVerification()
    {
        var failures = new List<string>();

        var packed = GD.Load<PackedScene>("res://scenes/director_office.tscn");
        if (packed == null)
        {
            GD.PushError("FAIL: Could not load res://scenes/director_office.tscn");
            Quit(1);
            return;
        }

        var scene = packed.Instantiate<DirectorOffice>();
        Root.AddChild(scene);
        await ToSignal(this, SignalName.ProcessFrame);
        await ToSignal(this, SignalName.PhysicsFrame);
        await ToSignal(this, SignalName.PhysicsFrame);

        // 1. Verify EntranceSpawnMarker places Aarav cleanly inside walkable office floor
        var spawn = scene.GetNodeOrNull<Marker2D>("EntranceSpawnMarker");
        var arnav = scene.GetNodeOrNull<ArnavController>("Furniture/Arnav");
        if (spawn == null || arnav == null)
        {
            failures.Add("Missing EntranceSpawnMarker or Furniture/Arnav");
        }
        else
        {
            if (arnav.GlobalPosition.DistanceTo(spawn.GlobalPosition) > 2.0f)
                failures.Add("Arnav did not spawn at EntranceSpawnMarker");
            if (arnav.GlobalPosition.Y >= 675.0f)
                failures.Add("Arnav spawned too close to / on doorway threshold");
            if (arnav.TestMove(new Transform2D(0.0f, arnav.GlobalPosition), Vector2.Zero))
                failures.Add("Arnav overlaps a collider at EntranceSpawnMarker");
        }

        // 2. Verify all 57 animations
        var aspr = arnav?.GetNodeOrNull<AnimatedSprite2D>("AnimatedSprite2D");
        if (aspr == null || aspr.SpriteFrames == null)
        {
            failures.Add("Missing Arnav SpriteFrames");
        }
        else
        {
            GD.Print($"CHECK arnav_animations={aspr.SpriteFrames.GetAnimationNames().Length}");
            string[] reqs =
            {
                "seated_up", "seated_down", "seated_left", "seated_right", "seated_work_down",
                "sit_down_up", "sit_down_down", "sit_down_left", "sit_down_right",
                "stand_up_up", "stand_up_down", "stand_up_left", "stand_up_right",
                "walk_up", "walk_down", "walk_left", "walk_right",
                "walk_up_left", "walk_up_right", "walk_down_left", "walk_down_right",
            };
            foreach (string req in reqs)
            {
                if (!aspr.SpriteFrames.HasAnimation(req))
                    failures.Add("Missing required animation: " + req);
            }
            foreach (string card in new[] { "down", "up", "left", "right" })
            {
                if (aspr.SpriteFrames.GetFrameCount("seated_idle_" + card) != 4)
                    failures.Add("Expected 4 frames for seated_idle_" + card);
                if (aspr.SpriteFrames.GetFrameCount("sit_down_" + card) != 6)
                    failures.Add("Expected 6 frames for sit_down_" + card);
                if (aspr.SpriteFrames.GetFrameCount("stand_up_" + card) != 6)
                    failures.Add("Expected 6 frames for stand_up_" + card);
            }
        }

        // 3. Verify ALL 9 independent seats
        string[] allSeats =
        {
            "seat_reading_armchair", "seat_lounge_top", "seat_lounge_bottom",
            "seat_sofa_top", "seat_sofa_mid", "seat_sofa_bot",
            "seat_boss_chair", "seat_guest_left", "seat_guest_right",
        };
        foreach (string sid in allSeats)
        {
            OfficeInteractable seatIa = scene.GetInteractable(sid);
            if (seatIa == null)
            {
                failures.Add("Missing seat: " + sid);
                continue;
            }
            if (!seatIa.IsSeatAvailable())
                failures.Add("Seat unexpectedly occupied before test: " + sid);
            arnav.GlobalPosition = seatIa.GetEntryPosition();
            await arnav.SitInSeat(seatIa);
            if (arnav.GetStateName() != "SEATED_IDLE" || seatIa.IsSeatAvailable())
                failures.Add("Seat state/occupancy failed on sit: " + sid);
            await arnav.StandUp();
            if (arnav.GetStateName() != "IDLE" || !seatIa.IsSeatAvailable())
                failures.Add("Seat state/occupancy failed on stand: " + sid);
        }

        // 4. Verify hinged door system
        var doorAnim = scene.GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorHinge/DoorLeafAnim");
        if (doorAnim == null || doorAnim.SpriteFrames == null)
        {
            failures.Add("Missing WallFixtures/DoorHinge/DoorLeafAnim");
        }
        else
        {
            GD.Print($"CHECK door_animations={doorAnim.SpriteFrames.GetAnimationNames().Length}");
            if (doorAnim.Position != new Vector2(-18, -36))
                failures.Add($"DoorLeafAnim position expected (-18,-36), got {doorAnim.Position}");
            if (doorAnim.SpriteFrames.GetFrameCount("opening") != 5 || doorAnim.SpriteFrames.GetFrameCount("closing") != 5)
                failures.Add("Expected 5 frames for door opening/closing animations");
            if (!arnav.TestMove(new Transform2D(0.0f, new Vector2(554, 682)), new Vector2(0, 40)))
                failures.Add("Closed door failed to block doorway passage");

            scene.TriggerInteractable("door_wood");
            await ToSignal(CreateTimer(0.55), SceneTreeTimer.SignalName.Timeout);
            await ToSignal(this, SignalName.PhysicsFrame);
            if (!scene.IsDoorOpen() || doorAnim.Animation != "open")
                failures.Add("Door did not reach OPEN state after opening animation");
            if (arnav.TestMove(new Transform2D(0.0f, new Vector2(554, 682)), new Vector2(0, 60)))
                failures.Add("Open door still blocked player walking through doorway");

            arnav.GlobalPosition = new Vector2(554, 718);
            await ToSignal(this, SignalName.PhysicsFrame);
            Dictionary blockedRes = scene.TriggerInteractable("door_wood");
            bool blockedOcc = blockedRes.ContainsKey("blocked_by_occupant") && blockedRes["blocked_by_occupant"].AsBool();
            if (!blockedOcc || !scene.IsDoorOpen())
                failures.Add("Door closing safety failed — closed while player occupied swing path!");

            arnav.GlobalPosition = spawn.GlobalPosition;
            await ToSignal(this, SignalName.PhysicsFrame);
            await ToSignal(this, SignalName.PhysicsFrame);
            scene.TriggerInteractable("door_wood");
            await ToSignal(CreateTimer(0.55), SceneTreeTimer.SignalName.Timeout);
            await ToSignal(this, SignalName.PhysicsFrame);
            if (scene.IsDoorOpen() || doorAnim.Animation != "closed")
                failures.Add("Door did not return to CLOSED state");
            if (!arnav.TestMove(new Transform2D(0.0f, new Vector2(554, 682)), new Vector2(0, 40)))
                failures.Add("Re-closed door did not restore collision");
        }

        // 5. Verify keypad lock & zero InspectPanel
        if (scene.GetNodeOrNull("HudLayer/InspectPanel") != null)
            failures.Add("InspectPanel should be deleted");
        scene.TriggerInteractable("keypad");
        if (!scene.IsDoorLocked())
            failures.Add("Keypad lock failed");
        scene.TriggerInteractable("keypad");

        // 6. Verify upgraded realistic 2.5D collisions
        var dirBlocked = new System.Collections.Generic.Dictionary<string, Vector2>
        {
            { "plant_lower_left", new Vector2(106, 464) },
            { "armchair_reading", new Vector2(268, 356) },
            { "desk_director", new Vector2(675, 320) },
            { "cabinet_right_upper", new Vector2(1018, 320) },
            { "cabinet_right_lower", new Vector2(990, 480) },
            { "table_lamp_base", new Vector2(836, 545) },
            { "right_wall_frame", new Vector2(1056, 350) },
        };
        foreach (var kv in dirBlocked)
        {
            if (!arnav.TestMove(new Transform2D(0.0f, kv.Value), Vector2.Zero))
                failures.Add($"DIRECTOR collision NOT blocked at {kv.Key} {kv.Value}");
        }

        var dirFree = new System.Collections.Generic.Dictionary<string, Vector2>
        {
            { "table_lamp_shade_gap", new Vector2(836, 470) },
            { "cabinet_right_upper_left_gap", new Vector2(972, 320) },
            { "desk_front_right_corner_chamfer", new Vector2(860, 260) },
        };
        foreach (var kv in dirFree)
        {
            if (arnav.TestMove(new Transform2D(0.0f, kv.Value), Vector2.Zero))
                failures.Add($"DIRECTOR walkable spot unexpectedly BLOCKED at {kv.Key} {kv.Value}");
        }

        foreach (string sid in allSeats)
        {
            OfficeInteractable seatIa2 = scene.GetInteractable(sid);
            if (seatIa2 != null && arnav.TestMove(new Transform2D(0.0f, seatIa2.GetEntryPosition()), Vector2.Zero))
                failures.Add($"Seat entry overlaps collider: {sid} at {seatIa2.GetEntryPosition()}");
        }

        GD.Print($"CHECK total_interactables={scene.GetInteractableIds().Count}");
        GD.Print($"CHECK verified_seats={allSeats.Length}");

        if (failures.Count > 0)
        {
            foreach (string f in failures)
                GD.PushError("VERIFY_FAIL: " + f);
            GD.Print($"PHASE 4.5 VERIFICATION FAILED with {failures.Count} error(s).");
            Quit(1);
        }
        else
        {
            GD.Print("ALL PHASE 4.5 SEATING, DOOR & STATE CHECKS PASSED (0 errors).");
            Quit(0);
        }
    }
}
