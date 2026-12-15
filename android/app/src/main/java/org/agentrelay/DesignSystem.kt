package org.agentrelay

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/*
 * AgentRelay design system: layered near-black surfaces, hairline borders, one restrained indigo accent,
 * semantic status colours, and a distinct hue per agent role and provider. Compact by default.
 */

internal data class RelayPalette(
    val bg: Color, val surface: Color, val raised: Color, val overlay: Color, val border: Color, val borderStrong: Color,
    val text: Color, val muted: Color, val faint: Color, val accent: Color,
    val success: Color, val warning: Color, val danger: Color, val info: Color, val idle: Color,
    val dark: Boolean,
)

private val DarkPalette = RelayPalette(
    bg = Color(0xFF0B0C0F), surface = Color(0xFF111317), raised = Color(0xFF171A1F), overlay = Color(0xFF1E2229),
    border = Color(0xFF23272E), borderStrong = Color(0xFF30353D),
    text = Color(0xFFE7E8EB), muted = Color(0xFFB4BBC5), faint = Color(0xFFA0A8B4), accent = Color(0xFF9FA7FF),
    success = Color(0xFF4CC38A), warning = Color(0xFFE5A83B), danger = Color(0xFFEF5F5F), info = Color(0xFF59A8F8),
    idle = Color(0xFF6B717A), dark = true,
)

private val LightPalette = RelayPalette(
    bg = Color(0xFFF7F7F8), surface = Color(0xFFFFFFFF), raised = Color(0xFFF2F3F5), overlay = Color(0xFFE9EBEE),
    border = Color(0xFFE3E5E9), borderStrong = Color(0xFFD0D4DA),
    text = Color(0xFF16181C), muted = Color(0xFF5D636C), faint = Color(0xFF656D79), accent = Color(0xFF5560E8),
    success = Color(0xFF15754A), warning = Color(0xFF875612), danger = Color(0xFFB42D37), info = Color(0xFF2464A8),
    idle = Color(0xFF656D79), dark = false,
)

internal data class RelayDensity(val pad: Dp, val gap: Dp, val row: Dp, val compact: Boolean)

internal val LocalPalette = staticCompositionLocalOf { DarkPalette }
internal val LocalDensityPref = staticCompositionLocalOf { RelayDensity(10.dp, 8.dp, 6.dp, true) }

internal val palette: RelayPalette @Composable get() = LocalPalette.current
internal val dens: RelayDensity @Composable get() = LocalDensityPref.current

internal val Mono = FontFamily.Monospace

@Composable
internal fun AgentRelayTheme(dark: Boolean, density: String, content: @Composable () -> Unit) {
    val p = if (dark) DarkPalette else LightPalette
    val scheme = if (dark) darkColorScheme(
        primary = p.accent, onPrimary = p.bg, primaryContainer = Color(0xFF2A2E5C), onPrimaryContainer = p.text,
        secondary = p.muted, tertiary = p.info, background = p.bg, onBackground = p.text, surface = p.surface, onSurface = p.text,
        surfaceVariant = p.raised, onSurfaceVariant = p.muted, surfaceContainer = p.surface, surfaceContainerHigh = p.raised,
        surfaceContainerHighest = p.overlay, surfaceContainerLow = p.surface, surfaceContainerLowest = p.bg,
        outline = p.borderStrong, outlineVariant = p.border, error = p.danger, onError = Color.White,
        secondaryContainer = p.overlay, onSecondaryContainer = p.text,
    ) else lightColorScheme(
        primary = p.accent, onPrimary = Color.White, primaryContainer = Color(0xFFE3E5FD), onPrimaryContainer = p.text,
        secondary = p.muted, tertiary = p.info, background = p.bg, onBackground = p.text, surface = p.surface, onSurface = p.text,
        surfaceVariant = p.raised, onSurfaceVariant = p.muted, surfaceContainer = p.surface, surfaceContainerHigh = p.raised,
        surfaceContainerHighest = p.overlay, surfaceContainerLow = p.surface, surfaceContainerLowest = p.bg,
        outline = p.borderStrong, outlineVariant = p.border, error = p.danger, onError = Color.White,
        secondaryContainer = p.overlay, onSecondaryContainer = p.text,
    )
    val base = Typography()
    fun TextStyle.t(size: Int, weight: FontWeight, line: Int, track: Double = 0.0) =
        copy(fontSize = size.sp, fontWeight = weight, lineHeight = line.sp, letterSpacing = track.sp)
    val type = Typography(
        headlineSmall = base.headlineSmall.t(22, FontWeight.SemiBold, 28, -0.3),
        titleLarge = base.titleLarge.t(18, FontWeight.SemiBold, 24, -0.2),
        titleMedium = base.titleMedium.t(15, FontWeight.SemiBold, 20, -0.1),
        titleSmall = base.titleSmall.t(13, FontWeight.SemiBold, 18),
        bodyLarge = base.bodyLarge.t(15, FontWeight.Normal, 21),
        bodyMedium = base.bodyMedium.t(13, FontWeight.Normal, 19),
        bodySmall = base.bodySmall.t(12, FontWeight.Normal, 17),
        labelLarge = base.labelLarge.t(13, FontWeight.Medium, 18),
        labelMedium = base.labelMedium.t(12, FontWeight.Medium, 16),
        labelSmall = base.labelSmall.t(11, FontWeight.Medium, 14, 0.1),
    )
    val shapes = Shapes(
        extraSmall = RoundedCornerShape(4.dp), small = RoundedCornerShape(6.dp), medium = RoundedCornerShape(8.dp),
        large = RoundedCornerShape(10.dp), extraLarge = RoundedCornerShape(14.dp),
    )
    val d = if (density == "comfortable") RelayDensity(14.dp, 12.dp, 10.dp, false) else RelayDensity(10.dp, 8.dp, 6.dp, true)
    CompositionLocalProvider(LocalPalette provides p, LocalDensityPref provides d) {
        MaterialTheme(colorScheme = scheme, typography = type, shapes = shapes, content = content)
    }
}

// ---- semantic colours ------------------------------------------------------------------------------

internal object Roles {
    val all = listOf("manager", "worker", "troubleshooter", "reviewer")
    fun label(role: String) = when (role) {
        "manager" -> "Manager"; "worker" -> "Developer"; "troubleshooter" -> "Troubleshooter"; "reviewer" -> "Reviewer"
        "owner" -> "You"; else -> role.replaceFirstChar { it.uppercase() }
    }
    fun glyph(role: String) = when (role) {
        "manager" -> "◆"; "worker" -> "▲"; "troubleshooter" -> "✚"; "reviewer" -> "◉"; "owner" -> "●"; else -> "•"
    }
    fun color(role: String, dark: Boolean = true): Color = when (role) {
        "manager" -> if (dark) Color(0xFFB39DFA) else Color(0xFF7C5CE6)
        "worker" -> if (dark) Color(0xFF63B3FA) else Color(0xFF2B7BD6)
        "troubleshooter" -> if (dark) Color(0xFFF2A65A) else Color(0xFFC46A16)
        "reviewer" -> if (dark) Color(0xFF4FD1C5) else Color(0xFF13968A)
        "owner" -> if (dark) Color(0xFFF07EB0) else Color(0xFFC93F7E)
        else -> Color(0xFF656D79)
    }
}

internal object Providers {
    fun label(p: String) = when (p) { "codex" -> "Codex Cloud"; "claude" -> "Claude"; else -> p }
    fun color(p: String): Color = when (p) { "codex" -> Color(0xFF3FB68B); "claude" -> Color(0xFFD9825B); else -> Color(0xFF656D79) }
}

@Composable
internal fun severityColor(severity: String): Color = when (severity) {
    "error" -> palette.danger; "warning" -> palette.warning; "success" -> palette.success; else -> palette.info
}

@Composable
internal fun roleColor(role: String) = Roles.color(role, palette.dark)

// ---- building blocks -------------------------------------------------------------------------------

/** A layered surface with a hairline border: the basic container instead of elevated Material cards. */
@Composable
internal fun Panel(
    modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, accent: Color? = null, raised: Boolean = false,
    padding: Dp? = null, content: @Composable ColumnScope.() -> Unit,
) {
    val p = palette
    val shape = RoundedCornerShape(10.dp)
    Column(
        modifier
            .clip(shape)
            .background(if (raised) p.raised else p.surface)
            .border(1.dp, p.border, shape)
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .then(if (accent != null) Modifier.drawLeftRule(accent) else Modifier)
            .padding(padding ?: dens.pad),
        verticalArrangement = Arrangement.spacedBy(dens.row),
        content = content,
    )
}

private fun Modifier.drawLeftRule(color: Color) = this.drawBehind {
    drawRect(color, topLeft = Offset.Zero, size = Size(2.dp.toPx(), size.height))
}

@Composable
internal fun SectionLabel(text: String, modifier: Modifier = Modifier, trailing: (@Composable () -> Unit)? = null) {
    Row(modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(text.uppercase(), style = MaterialTheme.typography.labelSmall, color = palette.faint, letterSpacing = 0.8.sp,
            modifier = Modifier.weight(1f))
        trailing?.invoke()
    }
}

@Composable
internal fun Pill(text: String, color: Color, modifier: Modifier = Modifier, filled: Boolean = false, onClick: (() -> Unit)? = null) {
    val shape = RoundedCornerShape(50)
    Text(
        text, maxLines = 1, overflow = TextOverflow.Ellipsis,
        style = MaterialTheme.typography.labelSmall, color = if (filled) palette.bg else color,
        modifier = modifier
            .clip(shape)
            .background(if (filled) color else color.copy(alpha = 0.12f))
            .then(if (onClick != null) Modifier.clickable(onClick = onClick) else Modifier)
            .padding(horizontal = 7.dp, vertical = 2.dp),
    )
}

/** Toggle chip for filters: quiet when off, tinted when on. */
@Composable
internal fun FilterPill(text: String, selected: Boolean, color: Color = palette.accent, onClick: () -> Unit) {
    val p = palette
    val shape = RoundedCornerShape(6.dp)
    Text(
        text, style = MaterialTheme.typography.labelMedium, maxLines = 1,
        color = if (selected) color else p.muted,
        modifier = Modifier
            .clip(shape)
            .background(if (selected) color.copy(alpha = 0.14f) else Color.Transparent)
            .border(1.dp, if (selected) color.copy(alpha = 0.5f) else p.border, shape)
            .clickable(onClick = onClick)
            .padding(horizontal = 9.dp, vertical = 4.dp),
    )
}

@Composable
internal fun StatusDot(color: Color, pulsing: Boolean = false, size: Dp = 8.dp) {
    val alpha = if (pulsing) {
        val t = rememberInfiniteTransition(label = "pulse")
        t.animateFloat(0.35f, 1f, infiniteRepeatable(tween(900), RepeatMode.Reverse), label = "pulse").value
    } else 1f
    Box(Modifier.size(size).clip(CircleShape).background(color.copy(alpha = alpha)))
}

/** Thin horizontal meter. A null fraction means the value is not known and renders as a dashed hint. */
@Composable
internal fun Meter(fraction: Float?, color: Color, modifier: Modifier = Modifier, height: Dp = 4.dp) {
    val track = palette.overlay
    Canvas(modifier.fillMaxWidth().height(height)) {
        val r = CornerRadius(size.height / 2, size.height / 2)
        drawRoundRect(track, cornerRadius = r)
        if (fraction != null) {
            drawRoundRect(color, size = Size(size.width * fraction.coerceIn(0f, 1f), size.height), cornerRadius = r)
        }
    }
}

/** Progress ring with the value in the middle. */
@Composable
internal fun Ring(fraction: Float, color: Color, label: String, sub: String, size: Dp = 64.dp) {
    val track = palette.overlay
    Box(Modifier.size(size), contentAlignment = Alignment.Center) {
        Canvas(Modifier.fillMaxSize()) {
            val stroke = Stroke(width = 5.dp.toPx(), cap = StrokeCap.Round)
            val inset = 3.dp.toPx()
            val arc = Size(this.size.width - inset * 2, this.size.height - inset * 2)
            drawArc(track, 0f, 360f, false, topLeft = Offset(inset, inset), size = arc, style = stroke)
            if (fraction > 0f) drawArc(color, -90f, 360f * fraction.coerceIn(0f, 1f), false, topLeft = Offset(inset, inset), size = arc, style = stroke)
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(label, style = MaterialTheme.typography.titleSmall, color = palette.text)
            if (sub.isNotBlank()) Text(sub, style = MaterialTheme.typography.labelSmall, color = palette.faint)
        }
    }
}

/** Stacked distribution bar, e.g. tasks by state. Segments with zero count are skipped. */
@Composable
internal fun StackBar(parts: List<Pair<Int, Color>>, modifier: Modifier = Modifier, height: Dp = 6.dp) {
    val total = parts.sumOf { it.first }
    val track = palette.overlay
    Canvas(modifier.fillMaxWidth().height(height)) {
        drawRoundRect(track, cornerRadius = CornerRadius(size.height / 2))
        if (total == 0) return@Canvas
        var x = 0f
        val gap = 2.dp.toPx()
        parts.filter { it.first > 0 }.forEach { (n, c) ->
            val w = size.width * n / total
            drawRoundRect(c, topLeft = Offset(x, 0f), size = Size((w - gap).coerceAtLeast(1f), size.height),
                cornerRadius = CornerRadius(size.height / 2))
            x += w
        }
    }
}

/** Vertical bar chart for small series (per-turn tokens or seconds). */
@Composable
internal fun Bars(values: List<Float>, color: Color, modifier: Modifier = Modifier, height: Dp = 44.dp) {
    val max = values.maxOrNull()?.takeIf { it > 0f } ?: 1f
    val faint = palette.overlay
    Canvas(modifier.fillMaxWidth().height(height)) {
        if (values.isEmpty()) return@Canvas
        val slot = size.width / values.size
        val w = (slot * 0.7f).coerceAtLeast(1f)
        values.forEachIndexed { i, v ->
            val h = if (v <= 0f) 2.dp.toPx() else size.height * v / max
            drawRoundRect(if (v <= 0f) faint else color, topLeft = Offset(i * slot + (slot - w) / 2, size.height - h),
                size = Size(w, h), cornerRadius = CornerRadius(2.dp.toPx()))
        }
    }
}

/** Small labelled figure: value on top, caption below. */
@Composable
internal fun Stat(value: String, caption: String, modifier: Modifier = Modifier, color: Color = palette.text) {
    Column(modifier) {
        Text(value, style = MaterialTheme.typography.titleMedium, color = color, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(caption, style = MaterialTheme.typography.labelSmall, color = palette.faint, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
internal fun KeyValue(key: String, value: String, valueColor: Color = palette.text, mono: Boolean = false) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
        Text(key, style = MaterialTheme.typography.labelMedium, color = palette.muted, modifier = Modifier.width(112.dp))
        Text(value, style = MaterialTheme.typography.bodySmall.copy(fontFamily = if (mono) Mono else FontFamily.Default),
            color = valueColor, modifier = Modifier.weight(1f))
    }
}

/** Underlined, horizontally scrolling tab strip. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun TabStrip(tabs: List<Pair<String, String>>, selected: String, onSelect: (String) -> Unit, badges: Map<String, Int> = emptyMap()) {
    val p = palette
    Column {
        Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 4.dp)) {
            tabs.forEach { (key, label) ->
                val on = key == selected
                val requester = remember(key) { BringIntoViewRequester() }
                LaunchedEffect(on) { if (on) requester.bringIntoView() }
                Column(Modifier.bringIntoViewRequester(requester).clickable { onSelect(key) }.padding(horizontal = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Row(Modifier.padding(vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(label, style = MaterialTheme.typography.labelLarge, color = if (on) p.text else p.muted)
                        badges[key]?.takeIf { it > 0 }?.let {
                            Spacer(Modifier.width(5.dp))
                            Text("$it", style = MaterialTheme.typography.labelSmall, color = p.bg,
                                modifier = Modifier.clip(RoundedCornerShape(50)).background(p.warning).padding(horizontal = 5.dp))
                        }
                    }
                    Box(Modifier.height(2.dp).width(24.dp).background(if (on) p.accent else Color.Transparent, RoundedCornerShape(2.dp)))
                }
            }
        }
        HorizontalDivider(color = p.border)
    }
}

/** Compact action button used in headers: quiet outline, optional tint. */
@Composable
internal fun QuietButton(text: String, tint: Color = palette.text, enabled: Boolean = true, onClick: () -> Unit) {
    val p = palette
    val shape = RoundedCornerShape(6.dp)
    Text(
        text, style = MaterialTheme.typography.labelMedium, color = if (enabled) tint else p.faint, maxLines = 1,
        modifier = Modifier.clip(shape).border(1.dp, p.border, shape).background(p.raised)
            .clickable(enabled = enabled, onClick = onClick).padding(horizontal = 10.dp, vertical = 6.dp),
    )
}

@Composable
internal fun PrimaryButton(text: String, enabled: Boolean = true, onClick: () -> Unit) {
    val p = palette
    val shape = RoundedCornerShape(6.dp)
    Text(
        text, style = MaterialTheme.typography.labelLarge, color = if (!enabled) p.faint else if (p.dark) p.bg else Color.White, maxLines = 1,
        modifier = Modifier.clip(shape).background(if (enabled) p.accent else p.overlay)
            .clickable(enabled = enabled, onClick = onClick).padding(horizontal = 12.dp, vertical = 7.dp),
    )
}

/** Role avatar: a tinted rounded square with the role glyph. */
@Composable
internal fun RoleMark(role: String, size: Dp = 22.dp) {
    val c = roleColor(role)
    Box(Modifier.size(size).clip(RoundedCornerShape(6.dp)).background(c.copy(alpha = 0.16f)).border(1.dp, c.copy(alpha = 0.45f), RoundedCornerShape(6.dp)),
        contentAlignment = Alignment.Center) {
        Text(Roles.glyph(role), color = c, style = MaterialTheme.typography.labelSmall)
    }
}

internal fun compactNumber(n: Long): String = when {
    n >= 1_000_000 -> String.format("%.1fM", n / 1_000_000.0)
    n >= 10_000 -> "${n / 1000}k"
    n >= 1_000 -> String.format("%.1fk", n / 1000.0)
    else -> n.toString()
}

internal fun duration(seconds: Double): String = when {
    seconds < 60 -> "${seconds.toInt()}s"
    seconds < 3600 -> "${(seconds / 60).toInt()}m ${(seconds % 60).toInt()}s"
    else -> "${(seconds / 3600).toInt()}h ${((seconds % 3600) / 60).toInt()}m"
}
