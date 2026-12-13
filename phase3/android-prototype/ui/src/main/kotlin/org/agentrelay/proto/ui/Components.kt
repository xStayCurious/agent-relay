package org.agentrelay.proto.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.ProvideTextStyle
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import org.agentrelay.proto.Support

val Ink = Color(0xFF1B1B1F)
val Muted = Color(0xFF5D5F66)
val Line = Color(0xFFD0D3DA)
val Card = Color(0xFFF7F8FB)
val Accent = Color(0xFF2F5DA8)

/** Unsupported or unknown capabilities are shown, labeled and disabled, never hidden and never faked. */
@Composable
fun SupportTag(support: Support) {
    val (bg, fg) = when (support) {
        Support.DOCUMENTED -> Color(0xFFDCE8FA) to Color(0xFF1F4A8A)
        Support.LOCALLY_VERIFIED -> Color(0xFFD6F0EA) to Color(0xFF0F5E50)
        Support.LIVE_VERIFIED -> Color(0xFFD9F2D9) to Color(0xFF1E6B1E)
        Support.UNSUPPORTED -> Color(0xFFF8DADA) to Color(0xFF8C1D1D)
        Support.UNKNOWN -> Color(0xFFFFEFC7) to Color(0xFF7A5200)
    }
    Tag(support.key.replace('_', ' '), bg, fg)
}

@Composable
fun Tag(text: String, bg: Color = Color(0xFFE8EAF0), fg: Color = Ink) {
    Surface(shape = RoundedCornerShape(50), color = bg) {
        Text(text, color = fg, fontSize = 10.sp, softWrap = false, maxLines = 1,
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp))
    }
}

/** Tags wrap onto further lines instead of being clipped on a narrow phone. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun TagFlow(content: @Composable () -> Unit) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) { content() }
}

@Composable
fun Section(title: String, content: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(title, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = Muted)
        content()
    }
}

/** A read-only selector. When disabled it states why and which evidence class applies. */
@Composable
fun SelectorField(
    label: String, value: String, enabled: Boolean = true, reason: String? = null, support: Support? = null,
    modifier: Modifier = Modifier, warning: Boolean = false,
) {
    Surface(
        modifier = modifier, shape = RoundedCornerShape(10.dp), color = if (enabled) Color.White else Card,
        border = BorderStroke(1.dp, if (warning) Color(0xFFB3261E) else Line),
    ) {
        Column(Modifier.padding(horizontal = 10.dp, vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(label, fontSize = 10.sp, color = Muted, modifier = Modifier.weight(1f, fill = false))
                if (!enabled && support != null) SupportTag(support)
            }
            Text(value, fontSize = 13.sp, color = if (enabled) Ink else Muted, fontWeight = FontWeight.Medium)
            if (!enabled && !reason.isNullOrEmpty()) Text(reason, fontSize = 10.sp, color = Muted)
        }
    }
}

@Composable
fun InfoCard(content: @Composable () -> Unit) {
    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp), color = Card, border = BorderStroke(1.dp, Line)) {
        Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) { content() }
    }
}

@Composable
fun PrimaryButton(text: String, enabled: Boolean, modifier: Modifier = Modifier) {
    Button(onClick = {}, enabled = enabled, modifier = modifier, colors = ButtonDefaults.buttonColors()) { Text(text, fontSize = 13.sp) }
}

val NAV = listOf("Chats", "Projects", "Tasks", "Approvals", "More")

/** The phone frame: top bar, scrollable area and the bottom navigation. The remaining sections live under More. */
@Composable
fun ScreenFrame(title: String, selected: String, content: @Composable () -> Unit) {
    MaterialTheme {
      // Default Material line heights are sized for body text and look loose at the small sizes used here.
      ProvideTextStyle(LocalTextStyle.current.copy(lineHeight = 1.3.em)) {
        Column(Modifier.fillMaxSize().background(Color.White)) {
            Surface(color = Accent) {
                Text(title, color = Color.White, fontSize = 17.sp, fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 12.dp))
            }
            Box(Modifier.weight(1f)) { Column { content() } }
            NavigationBar {
                NAV.forEach { name ->
                    NavigationBarItem(selected = name == selected, onClick = {}, icon = { Text(name.take(1), fontWeight = FontWeight.Bold) },
                        label = { Text(name, fontSize = 10.sp) })
                }
            }
        }
      }
    }
}

