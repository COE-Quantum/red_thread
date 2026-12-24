using Godot;
using Godot.Collections;
using System.Collections.Generic;

public partial class VerifyCorridor : SceneTree
{
    public override void _Initialize()
    {
        CallDeferred(nameof(RunVerification));
    }

    private async void RunVerification()
    {
        var failures = new List<string>();

        var packed = GD.Load<PackedScene>("res://scenes/corridor.tscn");
        if (packed == null)
        {
            GD.PushError("FAIL: Could not load res://scenes/corridor.tscn");
            Quit(1);
            return;
        }

        var scene = packed.Instantiate<Corridor>();
        Root.AddChild(scene);
        await ToSignal(this, SignalName.ProcessFrame);
        await ToSignal(this, SignalName.PhysicsFrame);
        await ToSignal(this, SignalName.PhysicsFrame);

        if (scene.GetNodeOrNull("HudLayer/InspectPanel") != null)
            failures.Add("InspectPanel should NOT exist in corridor.tscn");

        var spawn = scene.GetNodeOrNull<Marker2D>("SpawnFromDirector");
        var arnav = scene.GetNodeOrNull<ArnavController>("Furniture/Arnav");
        if (spawn == null || arnav == null)
        {
            failures.Add("Missing SpawnFromDirector or Furniture/Arnav");
        }
        else
        {
            if (arnav.GlobalPosition.DistanceTo(spawn.GlobalPosition) > 2.0f)
                failures.Add("Arnav did not spawn at SpawnFromDirector");
            if (arnav.TestMove(new Transform2D(0.0f, arnav.GlobalPosition), Vector2.Zero))
                failures.Add("Arnav overlaps collider at SpawnFromDirector");
        }

        OfficeInteractable r101 = scene.GetInteractable("door_evidence_r101");
        if (arnav != null && r101 != null)
        {
            List<Vector2> path = arnav.ComputeSmoothPath(arnav.GlobalPosition, r101.GetEntryPosition());
            GD.Print($"CHECK corridor_nav_waypoints={path.Count}");
            if (path.Count < 2)
                failures.Add("Expected multi-waypoint AStar path from R-104 to R-101");
        }

        var doorAnim = scene.GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorR104Hinge/DoorR104Anim");
        if (doorAnim == null || doorAnim.SpriteFrames == null)
        {
            failures.Add("Missing WallFixtures/DoorR104Hinge/DoorR104Anim");
        }
        else
        {
            if (doorAnim.SpriteFrames.GetFrameCount("opening") != 5 || doorAnim.SpriteFrames.GetFrameCount("closing") != 5)
                failures.Add("Expected 5 frames for R-104 door opening/closing");
            scene.TriggerInteractable("keypad_director");
            if (!scene.DoorR104Locked)
                failures.Add("keypad_director did not lock R-104");
            Dictionary lockedRes = scene.TriggerInteractable("door_director_office");
            if (!lockedRes.ContainsKey("blocked_by_lock") || !lockedRes["blocked_by_lock"].AsBool())
                failures.Add("Locked R-104 door failed to block entry");
            scene.TriggerInteractable("keypad_director");
            if (scene.DoorR104Locked)
                failures.Add("keypad_director did not unlock R-104");
            Dictionary openRes = scene.TriggerInteractable("door_director_office");
            bool blocked = openRes.ContainsKey("blocked_by_lock") && openRes["blocked_by_lock"].AsBool();
            bool entering = openRes.ContainsKey("entering_director_office") && openRes["entering_director_office"].AsBool();
            if (blocked || !entering)
                failures.Add("Unlocked R-104 door failed to open/enter");
        }

        if (scene.GetNodeOrNull("SpawnFromInterrogation") == null || scene.GetNodeOrNull("SpawnFromObservation") == null)
            failures.Add("Missing SpawnFromInterrogation or SpawnFromObservation");
        Dictionary r301Res = scene.TriggerInteractable("door_interrogation_r301");
        if (!r301Res.ContainsKey("entering_interrogation") || !r301Res["entering_interrogation"].AsBool())
            failures.Add("R-301 failed to initiate interrogation room entry");
        Dictionary r302Res = scene.TriggerInteractable("door_observation_r302");
        if (!r302Res.ContainsKey("entering_observation") || !r302Res["entering_observation"].AsBool())
            failures.Add("R-302 failed to initiate observation room entry");
        Dictionary lobbyRes = scene.TriggerInteractable("door_lobby_glass");
        if (!lobbyRes.ContainsKey("entering_lobby") || !lobbyRes["entering_lobby"].AsBool())
            failures.Add("door_lobby_glass failed to initiate lobby entry");

        var rt = Root.GetNodeOrNull<RoomTransition>("RoomTransition");
        if (rt == null)
        {
            failures.Add("RoomTransition autoload missing");
        }
        else
        {
            rt.NextSpawnId = "from_corridor";
            rt.CarryDossier = true;
            rt.HasCarriedDossier = true;
            if (rt.ConsumeSpawnId() != "from_corridor")
                failures.Add("RoomTransition.ConsumeSpawnId mismatch");
            if (!rt.ConsumeCarriedDossier(false))
                failures.Add("RoomTransition.ConsumeCarriedDossier mismatch");
        }

        if (arnav != null)
        {
            var corBlocked = new System.Collections.Generic.Dictionary<string, Vector2>
            {
                { "plant_aisle_left_moved", new Vector2(136, 406) },
                { "plant_aisle_right_moved", new Vector2(1912, 400) },
                { "plant_north_far_left", new Vector2(138.5f, 270) },
                { "plant_north_cib_left", new Vector2(916, 271) },
                { "plant_north_cib_right", new Vector2(1120, 271) },
                { "plant_north_far_right", new Vector2(1909, 268) },
                { "wall_south", new Vector2(1000, 422) },
                { "wall_north", new Vector2(1000, 250) },
                { "wall_west", new Vector2(40, 340) },
                { "wall_east", new Vector2(1960, 340) },
            };
            foreach (var kv in corBlocked)
            {
                if (!arnav.TestMove(new Transform2D(0.0f, kv.Value), Vector2.Zero))
                    failures.Add($"CORRIDOR collision NOT blocked at {kv.Key} {kv.Value}");
            }

            var corFree = new System.Collections.Generic.Dictionary<string, Vector2>
            {
                { "old_ghost_plant_left", new Vector2(493.5f, 403) },
                { "old_ghost_plant_right", new Vector2(1530.5f, 403) },
                { "mid_aisle_center", new Vector2(1000, 340) },
            };
            foreach (var kv in corFree)
            {
                if (arnav.TestMove(new Transform2D(0.0f, kv.Value), Vector2.Zero))
                    failures.Add($"CORRIDOR walkable spot unexpectedly BLOCKED at {kv.Key} {kv.Value}");
            }
        }

        GD.Print($"CHECK corridor_interactables={scene.GetInteractableIds().Count}");

        if (failures.Count > 0)
        {
            foreach (string f in failures)
                GD.PushError("CORRIDOR_VERIFY_FAIL: " + f);
            GD.Print($"CORRIDOR VERIFICATION FAILED with {failures.Count} error(s).");
            Quit(1);
        }
        else
        {
            GD.Print("ALL CORRIDOR CHECKS PASSED (0 errors).");
            Quit(0);
        }
    }
}
