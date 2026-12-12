# Robot reference interpretation

The two supplied images steer the assets toward smooth toy robots: oversized rounded rectangular helmets, inset dark screens, two bright rectangular eyes, short bodies and small feet/hands. Reference 1 is a quiet charcoal bot with a strongly oversized head; reference 2 is white ceramic, friendly and waving. Target is family resemblance, not an exact copy. Keep our five role colors and manager collar.

Camera: front three-quarter, orthographic/long-lens feel, full body occupying 75–85% height. Soft upper-left key, gentle fill, mint UI environment. White hull #EFEDE7, charcoal visor #19332F, lit eyes #E4FFF6, teal collar #176653, brass #DDBF70, blue background #BBDAD9. Satin hull roughness 0.35–0.5, glossy visor 0.22; no weathering.

Baseline render gaps: round heads too orb-like; crown tufts resemble hair rather than robot hardware; oval eyes too organic; missing helmet rim and side ear pieces. Fix helmet and visor with rounded boxes, remove tufts, introduce two rectangular eyes, add ear pieces and a small smiling mouth. Preserve the existing scene builder, roots, materials and output locations. Rendering locally using the existing bpy fallback because no Blender MCP is connected.
