using Godot;
using Godot.Collections;
using System.Collections.Generic;

public partial class VerifyLobby : SceneTree
{
    public override void _Initialize()
    {
        CallDeferred(nameof(RunVerification));
    }

    private static bool IsBlocked(ArnavController arnav, Vector2 pt)
    {
        return arnav.TestMove(new Transform2D(0.0f, pt), Vector2.Zero);
    }

    private async void RunVerification()
    {
        var failures = new List<string>();

        var packed = GD.Load<PackedScene>("res://scenes/lobby.tscn");
        if (packed == null)
        {
            GD.PushError("FAIL: Could not load res://scenes/lobby.tscn");
            Quit(1);
            return;
        }

        var scene = packed.Instantiate<Lobby>();
        Root.AddChild(scene);
        await ToSignal(this, SignalName.ProcessFrame);
        await ToSignal(this, SignalName.PhysicsFrame);
        await ToSignal(this, SignalName.PhysicsFrame);

        if (scene.GetNodeOrNull("HudLayer/InspectPanel") != null)
            failures.Add("Lobby must not have InspectPanel");

        string[] removedNodes =
        {
            "WallFixtures/BoardDirectory",
            "Furniture/BoardNotices",
            "Collisions/Col_BoardDirectory",
            "Collisions/Col_BoardNotices",
        };
        foreach (string np in removedNodes)
        {
            if (scene.GetNodeOrNull(np) != null)
                failures.Add("Expected removed node still present: " + np);
        }

        var arnav = scene.GetNodeOrNull<ArnavController>("Furniture/Arnav");
        if (arnav == null)
        {
            failures.Add("Missing Furniture/Arnav");
        }
        else
        {
            var blocked = new System.Collections.Generic.Dictionary<string, Vector2>
            {
                { "west_sealed_wall", new Vector2(36, 330) },
                { "east_sealed_wall", new Vector2(1500, 330) },
                { "south_wing_left", new Vector2(150, 770) },
                { "south_wing_right", new Vector2(1380, 770) },
                { "north_wall_frames", new Vector2(624, 170) },
                { "reception_bevel_west", new Vector2(855, 345) },
                { "reception_front", new Vector2(1130, 365) },
                { "sofa1_body", new Vector2(462, 480) },
                { "sofa1_table", new Vector2(462, 575) },
                { "sofa2_body", new Vector2(1080, 480) },
                { "sofa2_table", new Vector2(1080, 575) },
                { "desk_security_front", new Vector2(510, 730) },
                { "desk_security_chair", new Vector2(510, 670) },
                { "scanner_xray_monitor", new Vector2(930, 675) },
                { "scanner_xray_conveyor", new Vector2(1030, 740) },
                { "barrier_mid", new Vector2(632, 740) },
                { "barrier_scan", new Vector2(788, 740) },
                { "arch_left_leg", new Vector2(673, 742) },
                { "arch_right_leg", new Vector2(745, 742) },
                { "kiosk_map", new Vector2(200, 700) },
                { "rack_brochure", new Vector2(226, 470) },
                { "plant_low_left", new Vector2(85, 640) },
                { "plant_low_right", new Vector2(1431, 645) },
            };
            foreach (var kv in blocked)
            {
                if (!IsBlocked(arnav, kv.Value))
                    failures.Add($"LOBBY collision NOT blocked at {kv.Key} {kv.Value}");
            }

            var freePts = new System.Collections.Generic.Dictionary<string, Vector2>
            {
                { "spawn_from_corridor", arnav.GlobalPosition },
                { "deleted_directory_floor", new Vector2(215, 320) },
                { "deleted_notices_floor", new Vector2(1319, 560) },
                { "sofa1_rug_left", new Vector2(376, 500) },
                { "sofa1_rug_right", new Vector2(548, 500) },
                { "sofa2_rug_left", new Vector2(994, 500) },
                { "sofa2_rug_right", new Vector2(1166, 500) },
                { "center_cib", new Vector2(768, 560) },
                { "arch_walkthrough", new Vector2(709, 742) },
                { "left_security_aisle", new Vector2(280, 720) },
                { "right_security_aisle", new Vector2(1280, 700) },
            };
            foreach (var kv in freePts)
            {
                if (IsBlocked(arnav, kv.Value))
                    failures.Add($"LOBBY walkable spot unexpectedly BLOCKED at {kv.Key} {kv.Value}");
            }

            List<Vector2> pathArch = arnav.ComputeSmoothPath(arnav.GlobalPosition, new Vector2(709, 742));
            GD.Print($"CHECK lobby_nav_arch_waypoints={pathArch.Count}");
            if (pathArch.Count < 2)
                failures.Add("Expected multi-waypoint AStar path from corridor door to security arch");

            List<Vector2> pathNotices = arnav.ComputeSmoothPath(arnav.GlobalPosition, new Vector2(1319, 560));
            GD.Print($"CHECK lobby_nav_notices_waypoints={pathNotices.Count}");
            if (pathNotices.Count < 2)
                failures.Add("Expected multi-waypoint AStar path from corridor door to cleared notices area");
        }

        Dictionary res = scene.TriggerInteractable("door_corridor");
        if (!res.ContainsKey("entering_corridor") || !res["entering_corridor"].AsBool())
            failures.Add("door_corridor failed to open/enter corridor");

        if (failures.Count > 0)
        {
            foreach (string f in failures)
                GD.PushError("LOBBY_FAIL: " + f);
            GD.Print($"LOBBY VERIFICATION FAILED with {failures.Count} error(s).");
            Quit(1);
        }
        else
        {
            GD.Print("ALL LOBBY COLLISION & STATE CHECKS PASSED (0 errors).");
            Quit(0);
        }
    }
}
