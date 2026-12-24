using Godot;
using Godot.Collections;
using System.Collections.Generic;

public partial class VerifyIntObs : SceneTree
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

        // 1. INTERROGATION ROOM (zero interactables, zero PromptPill, zero InspectPanel)
        var intPacked = GD.Load<PackedScene>("res://scenes/interrogation_room.tscn");
        if (intPacked == null)
        {
            failures.Add("Could not load res://scenes/interrogation_room.tscn");
        }
        else
        {
            var intScene = intPacked.Instantiate();
            Root.AddChild(intScene);
            await ToSignal(this, SignalName.ProcessFrame);
            await ToSignal(this, SignalName.PhysicsFrame);
            await ToSignal(this, SignalName.PhysicsFrame);

            int iaCount = 0;
            var stack = new Stack<Node>();
            stack.Push(intScene);
            while (stack.Count > 0)
            {
                Node n = stack.Pop();
                if (n is OfficeInteractable)
                    iaCount++;
                foreach (Node ch in n.GetChildren())
                    stack.Push(ch);
            }
            GD.Print($"CHECK interrogation_interactables={iaCount}");
            if (iaCount != 0)
                failures.Add($"Interrogation room MUST have 0 OfficeInteractable nodes, found {iaCount}");
            if (intScene.GetNodeOrNull("HudLayer/InspectPanel") != null)
                failures.Add("Interrogation room must not have InspectPanel");
            if (intScene.GetNodeOrNull("HudLayer/PromptPill") != null)
                failures.Add("Interrogation room must not have PromptPill");

            var intArnav = intScene.GetNodeOrNull<ArnavController>("Furniture/Arnav");
            if (intArnav == null)
            {
                failures.Add("Interrogation missing Arnav");
            }
            else
            {
                var intBlocked = new System.Collections.Generic.Dictionary<string, Vector2>
                {
                    { "table_wood", new Vector2(270, 424) },
                    { "chair_front", new Vector2(272, 336) },
                    { "chair_back", new Vector2(272, 488) },
                    { "mirror_wall", new Vector2(475, 340) },
                    { "cabinet_plant", new Vector2(64, 240) },
                    { "recording_rack", new Vector2(125, 210) },
                    { "pinboard_stand", new Vector2(386, 200) },
                    { "low_cabinet", new Vector2(88, 595) },
                    { "water_cooler", new Vector2(55, 532) },
                    { "waste_bin", new Vector2(450, 607) },
                    { "wall_north", new Vector2(120, 120) },
                    { "wall_south", new Vector2(271, 665) },
                    { "wall_west", new Vector2(18, 400) },
                    { "wall_east", new Vector2(528, 620) },
                };
                foreach (var kv in intBlocked)
                {
                    if (!IsBlocked(intArnav, kv.Value))
                        failures.Add($"INT collision NOT blocked at {kv.Key} {kv.Value}");
                }

                var intFree = new System.Collections.Generic.Dictionary<string, Vector2>
                {
                    { "spawn", intArnav.GlobalPosition },
                    { "north_aisle", new Vector2(271, 240) },
                    { "west_of_table", new Vector2(150, 420) },
                    { "east_of_table", new Vector2(395, 420) },
                    { "south_of_table", new Vector2(271, 565) },
                    { "se_corner_near_bin", new Vector2(390, 590) },
                };
                foreach (var kv in intFree)
                {
                    if (IsBlocked(intArnav, kv.Value))
                        failures.Add($"INT walkable spot unexpectedly BLOCKED at {kv.Key} {kv.Value}");
                }

                List<Vector2> ipath = intArnav.ComputeSmoothPath(intArnav.GlobalPosition, new Vector2(271.0f, 565.0f));
                GD.Print($"CHECK interrogation_nav_waypoints={ipath.Count}");
                if (ipath.Count < 2)
                    failures.Add("Expected multi-waypoint AStar path around table inside Interrogation room");
            }

            if (intScene.GetNodeOrNull("WallFixtures/DoorIntHinge/DoorAutoSensor") == null)
                failures.Add("Interrogation missing DoorAutoSensor");
            if (intScene.GetNodeOrNull("WallFixtures/DoorIntHinge/CorridorExitTrigger") == null)
                failures.Add("Interrogation missing CorridorExitTrigger");
            intScene.QueueFree();
            await ToSignal(this, SignalName.ProcessFrame);
        }

        // 2. OBSERVATION ROOM
        var obsPacked = GD.Load<PackedScene>("res://scenes/observation_room.tscn");
        if (obsPacked == null)
        {
            failures.Add("Could not load res://scenes/observation_room.tscn");
        }
        else
        {
            var obsScene = obsPacked.Instantiate<ObservationRoom>();
            Root.AddChild(obsScene);
            await ToSignal(this, SignalName.ProcessFrame);
            await ToSignal(this, SignalName.PhysicsFrame);
            await ToSignal(this, SignalName.PhysicsFrame);

            if (obsScene.GetNodeOrNull("HudLayer/InspectPanel") != null)
                failures.Add("Observation room must not have InspectPanel");
            var obsArnav = obsScene.GetNodeOrNull<ArnavController>("Furniture/Arnav");
            if (obsArnav == null)
            {
                failures.Add("Observation missing Arnav");
            }
            else
            {
                var obsBlocked = new System.Collections.Generic.Dictionary<string, Vector2>
                {
                    { "observation_glass", new Vector2(72, 340) },
                    { "console_top", new Vector2(140, 215) },
                    { "console_bottom", new Vector2(140, 550) },
                    { "chair_console_1", new Vector2(197, 318) },
                    { "chair_console_2", new Vector2(197, 456) },
                    { "rack_audio", new Vector2(435, 320) },
                    { "desk_monitors", new Vector2(425, 462) },
                    { "chair_desk", new Vector2(408, 517) },
                    { "cabinet_printer", new Vector2(450, 607) },
                    { "plant_obs_1", new Vector2(349, 630) },
                    { "wall_north", new Vector2(150, 120) },
                    { "wall_south", new Vector2(278, 675) },
                    { "wall_west", new Vector2(16, 400) },
                    { "wall_east", new Vector2(538, 400) },
                };
                foreach (var kv in obsBlocked)
                {
                    if (!IsBlocked(obsArnav, kv.Value))
                        failures.Add($"OBS collision NOT blocked at {kv.Key} {kv.Value}");
                }

                var obsFree = new System.Collections.Generic.Dictionary<string, Vector2>
                {
                    { "spawn", obsArnav.GlobalPosition },
                    { "aisle_upper", new Vector2(278, 260) },
                    { "aisle_mid", new Vector2(278, 420) },
                    { "aisle_lower", new Vector2(278, 565) },
                    { "sw_floor", new Vector2(140, 625) },
                    { "ne_open", new Vector2(440, 220) },
                    { "rack_desk_alley", new Vector2(430, 385) },
                };
                foreach (var kv in obsFree)
                {
                    if (IsBlocked(obsArnav, kv.Value))
                        failures.Add($"OBS walkable spot unexpectedly BLOCKED at {kv.Key} {kv.Value}");
                }

                List<Vector2> opath = obsArnav.ComputeSmoothPath(obsArnav.GlobalPosition, new Vector2(140.0f, 625.0f));
                GD.Print($"CHECK observation_nav_waypoints={opath.Count}");
                if (opath.Count < 2)
                    failures.Add("Expected multi-waypoint AStar path inside Observation room");
            }

            obsScene.TriggerInteractable("keypad_observation");
            if (!obsScene.DoorLocked)
                failures.Add("Observation keypad failed to lock door");
            obsScene.TriggerInteractable("keypad_observation");
            Dictionary exitRes = obsScene.TriggerInteractable("door_observation_exit");
            if (exitRes.ContainsKey("blocked_by_lock") && exitRes["blocked_by_lock"].AsBool())
                failures.Add("Observation unlocked door failed to open");
            obsScene.QueueFree();
            await ToSignal(this, SignalName.ProcessFrame);
        }

        if (failures.Count > 0)
        {
            foreach (string f in failures)
                GD.PushError("INT_OBS_FAIL: " + f);
            GD.Print($"INT/OBS VERIFICATION FAILED with {failures.Count} error(s).");
            Quit(1);
        }
        else
        {
            GD.Print("ALL INTERROGATION & OBSERVATION COLLISION & STATE CHECKS PASSED (0 errors).");
            Quit(0);
        }
    }
}
