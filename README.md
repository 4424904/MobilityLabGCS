# CI results

run 47306514089, commit c8482044ea23a7f6ebe13c29bea847ab95cad0b2

| case | result | checks | metrics |
|---|---|---|---|
| demo | PASS | demo_refused_with_real_vehicle, auto_demo_started, acact_takeover_on_demo, acact_release_on_demo, real_link_blocked_during_demo, real_link_allowed_after_demo, no_sitl_record_from_demo, rec_demo_created, rec_no_real_record_from_demo, rec_track_rows, rec_load_export, agl_on_ground_near_zero, voice_pack_loaded, voice_flight_events, voice_acact_event, voice_emergency_first, voice_repeat_held, voice_audio_played | {} |
| field | PASS | px4_mode_voice, px4_repeat_not_announced, ap_mode_voice, ap_repeat_not_announced, voice_mode_prompt, voice_pack_audio, map_first_fix, map_gps_loss_handled, multi_vehicle_join_leave, vehicle_reconnects, link_loss_recovered, edit_cycles, autosave_written, gcs_ran_through, memory_stable, crash_record_linux, crash_reported_next_start | {} |
| gcskill | PASS | killed_during_avoidance, offboard_failsafe, restart_no_takeover, separation, completed | {"min_horizontal_same_layer_m": 7.89, "takeovers": ["D1", "D2"], "killed_at_s": 36.4, "failsafe_after_kill": {"D1": [1.03, "HOLD"], "D2": [1.03, "HOLD"]}} |
| linkloss | PASS | link_cut_during_avoidance, gcs_marked_lost, cut_vehicle_safe, separation, completed | {"min_horizontal_same_layer_m": 9.98, "takeovers": ["D1", "D2"], "d2_failsafe": [1.33, "HOLD"], "cut_at_s": 35.1} |
| modes | PASS | bad_mission_blocked, check_warns_crossing, both_airborne, takeover, separation, returned, completed, modes_switched_in_flight, showcase_refused_with_real_vehicles, never_showcase_with_real_vehicle | {"min_horizontal_same_layer_m": 11.0, "takeovers": ["D1", "D2"]} |
| operator | PASS | operator_hold, not_retaken, resumed, separation, completed | {"min_horizontal_same_layer_m": 9.43, "takeovers": ["D1", "D2"]} |
| preflight | PASS | load_refused_without_site, heading_issue, start_blocked, never_armed | {"min_horizontal_same_layer_m": null, "takeovers": []} |
| s7duo | PASS | mission_loaded, both_airborne, advanced, takeover, separation, returned, completed | {"min_horizontal_same_layer_m": 9.92, "takeovers": ["D1", "D2"]} |
| ardupilot | PASS | speed_in_mission, altitude_in_mission, heading_in_mission, altitude_paused | {} |
| px4 | PASS | speed_in_mission, altitude_in_mission, heading_in_mission, altitude_paused | {} |
| user | PASS | bad_mission_blocked, check_warns_crossing, both_airborne, takeover, separation, returned, completed | {"min_horizontal_same_layer_m": 8.56, "takeovers": ["D1", "D2"]} |
