shader_type canvas_item;

uniform vec3 ambient_tint : source_color = vec3(0.84, 0.80, 0.76);
uniform vec3 rim_color : source_color = vec3(1.0, 0.89, 0.72);
uniform float tint_strength : hint_range(0.0, 1.0) = 0.22;
uniform float top_key_boost : hint_range(0.0, 0.4) = 0.08;
uniform float foot_ground_darken : hint_range(0.0, 0.5) = 0.11;
uniform float highlight_soften : hint_range(0.0, 0.4) = 0.06;
uniform float rim_strength : hint_range(0.0, 0.5) = 0.10;

varying vec4 v_modulate;

void vertex() {
	v_modulate = COLOR;
}

void fragment() {
	vec4 tex = texture(TEXTURE, UV);
	if (tex.a <= 0.001) {
		discard;
	}

	vec3 col = tex.rgb;
	float luma = dot(col, vec3(0.299, 0.587, 0.114));

	// Softly roll off bright highlights so skin and shirt sit inside the noir room
	float hi = smoothstep(0.70, 1.0, luma);
	col *= (1.0 - hi * highlight_soften);

	// Subtle ambient color harmonization toward the active room mood
	col = mix(col, col * ambient_tint, tint_strength);

	// Vertical self-shading: soft key near head, grounded shadow near boots
	float v_grad = mix(1.0 + top_key_boost, 1.0 - foot_ground_darken, smoothstep(0.22, 0.92, UV.y));
	col *= v_grad;

	// Subtle top-silhouette rim light catching ambient room air on hair and shoulders
	float up_a = texture(TEXTURE, UV - vec2(0.0, TEXTURE_PIXEL_SIZE.y * 1.5)).a;
	float left_a = texture(TEXTURE, UV - vec2(TEXTURE_PIXEL_SIZE.x, 0.0)).a;
	float right_a = texture(TEXTURE, UV + vec2(TEXTURE_PIXEL_SIZE.x, 0.0)).a;
	float top_edge = clamp(tex.a - up_a, 0.0, 1.0);
	float side_shoulder = clamp(tex.a - min(left_a, right_a), 0.0, 1.0) * 0.25;
	float rim_mask = clamp(top_edge + side_shoulder, 0.0, 1.0) * (1.0 - smoothstep(0.55, 0.85, UV.y));
	col += rim_color * rim_strength * rim_mask;

	COLOR = vec4(clamp(col, vec3(0.0), vec3(1.0)), tex.a) * v_modulate;
}
