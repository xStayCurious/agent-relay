package org.agentrelay

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.ClickableText
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay

internal sealed class Block {
    class Para(val text: String) : Block()
    class Head(val level: Int, val text: String) : Block()
    class Code(val lang: String, val code: String) : Block()
    class Item(val marker: String, val text: String, val indent: Int) : Block()
    class Quote(val text: String) : Block()
    object Rule : Block()
}

private val headRe = Regex("^(#{1,6})\\s+(.*)$")
private val bulletRe = Regex("^(\\s*)([-*+])\\s+(.*)$")
private val numberRe = Regex("^(\\s*)(\\d+)[.)]\\s+(.*)$")
private val ruleRe = Regex("^\\s*([-*_])(\\s*\\1){2,}\\s*$")

internal fun parseBlocks(source: String): List<Block> {
    val lines = source.replace("\r", "").split("\n")
    val out = ArrayList<Block>()
    val para = StringBuilder()
    fun flush() {
        if (para.isNotEmpty()) out.add(Block.Para(para.toString().trimEnd()))
        para.setLength(0)
    }
    var i = 0
    while (i < lines.size) {
        val line = lines[i]
        val trimmed = line.trim()
        if (trimmed.startsWith("```")) {
            flush()
            val lang = trimmed.removePrefix("```").trim()
            val code = StringBuilder()
            i++
            while (i < lines.size && !lines[i].trim().startsWith("```")) {
                if (code.isNotEmpty()) code.append('\n')
                code.append(lines[i])
                i++
            }
            out.add(Block.Code(lang, code.toString()))
            i++
            continue
        }
        val head = headRe.matchEntire(trimmed)
        val bullet = bulletRe.matchEntire(line)
        val number = numberRe.matchEntire(line)
        when {
            trimmed.isEmpty() -> flush()
            ruleRe.matches(line) -> { flush(); out.add(Block.Rule) }
            head != null -> { flush(); out.add(Block.Head(head.groupValues[1].length, head.groupValues[2])) }
            bullet != null -> { flush(); out.add(Block.Item("•", bullet.groupValues[3], bullet.groupValues[1].length / 2)) }
            number != null -> { flush(); out.add(Block.Item(number.groupValues[2] + ".", number.groupValues[3], number.groupValues[1].length / 2)) }
            trimmed.startsWith(">") -> {
                flush()
                val text = trimmed.removePrefix(">").trim()
                val last = out.lastOrNull()
                if (last is Block.Quote) {
                    out[out.size - 1] = Block.Quote(last.text + "\n" + text)
                } else out.add(Block.Quote(text))
            }
            else -> {
                if (para.isNotEmpty()) para.append('\n')
                para.append(trimmed)
            }
        }
        i++
    }
    flush()
    return out
}

private val linkRe = Regex("^\\[([^\\]]+)]\\((https?://[^)\\s]+)\\)")

private fun AnnotatedString.Builder.link(url: String, label: String, color: Color) {
    pushStringAnnotation("URL", url)
    pushStyle(SpanStyle(color = color, textDecoration = TextDecoration.Underline))
    append(label)
    pop()
    pop()
}

internal fun AnnotatedString.Builder.inline(s: String, codeBg: Color, linkColor: Color) {
    var i = 0
    val plain = StringBuilder()
    fun flushPlain() {
        if (plain.isNotEmpty()) append(plain.toString())
        plain.setLength(0)
    }
    while (i < s.length) {
        val c = s[i]
        if (c == '`') {
            val end = s.indexOf('`', i + 1)
            if (end > i) {
                flushPlain()
                pushStyle(SpanStyle(fontFamily = FontFamily.Monospace, background = codeBg))
                append(s.substring(i + 1, end))
                pop()
                i = end + 1
                continue
            }
        }
        if (s.startsWith("**", i)) {
            val end = s.indexOf("**", i + 2)
            if (end > i + 2) {
                flushPlain()
                pushStyle(SpanStyle(fontWeight = FontWeight.Bold))
                inline(s.substring(i + 2, end), codeBg, linkColor)
                pop()
                i = end + 2
                continue
            }
        }
        if (c == '*' && i + 1 < s.length && !s[i + 1].isWhitespace() && s[i + 1] != '*') {
            val end = s.indexOf('*', i + 1)
            if (end > i + 1 && !s[end - 1].isWhitespace()) {
                flushPlain()
                pushStyle(SpanStyle(fontStyle = FontStyle.Italic))
                inline(s.substring(i + 1, end), codeBg, linkColor)
                pop()
                i = end + 1
                continue
            }
        }
        if (c == '[') {
            val m = linkRe.find(s.substring(i))
            if (m != null) {
                flushPlain()
                link(m.groupValues[2], m.groupValues[1], linkColor)
                i += m.value.length
                continue
            }
        }
        if (s.startsWith("https://", i)) {
            var end = i
            while (end < s.length && !s[end].isWhitespace() && s[end] != ')' && s[end] != '>') end++
            while (end > i && s[end - 1] in ".,;:!?") end--
            flushPlain()
            link(s.substring(i, end), s.substring(i, end), linkColor)
            i = end
            continue
        }
        plain.append(c)
        i++
    }
    flushPlain()
}

internal fun openWebLink(context: Context, url: String) {
    if (!url.startsWith("https://")) return
    runCatching {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}

@Composable
private fun MdText(text: AnnotatedString, style: TextStyle, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    if (text.getStringAnnotations("URL", 0, text.length).isEmpty()) {
        Text(text, style = style, modifier = modifier)
    } else {
        ClickableText(text, style = style.copy(color = LocalContentColor.current), modifier = modifier) { offset ->
            text.getStringAnnotations("URL", offset, offset).firstOrNull()?.let { openWebLink(context, it.item) }
        }
    }
}

@Composable
private fun rich(text: String): AnnotatedString {
    val codeBg = MaterialTheme.colorScheme.surfaceVariant
    val link = MaterialTheme.colorScheme.primary
    return remember(text, codeBg, link) {
        AnnotatedString.Builder().also { it.inline(text, codeBg, link) }.toAnnotatedString()
    }
}

@Composable
internal fun Markdown(text: String, modifier: Modifier = Modifier) {
    val blocks = remember(text) { parseBlocks(text) }
    val body = MaterialTheme.typography.bodyMedium
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (b in blocks) when (b) {
            is Block.Para -> MdText(rich(b.text), body)
            is Block.Head -> MdText(
                rich(b.text),
                when (b.level) {
                    1 -> MaterialTheme.typography.titleLarge
                    2 -> MaterialTheme.typography.titleMedium
                    else -> MaterialTheme.typography.titleSmall
                }.copy(fontWeight = FontWeight.Bold),
            )
            is Block.Code -> CodeBlock(b.lang, b.code)
            is Block.Item -> Row(Modifier.padding(start = (12 * b.indent).dp)) {
                Text(b.marker, style = body, modifier = Modifier.width(24.dp))
                MdText(rich(b.text), body, Modifier.weight(1f))
            }
            is Block.Quote -> Row(Modifier.height(IntrinsicSize.Min)) {
                Box(Modifier.width(3.dp).fillMaxHeight().background(MaterialTheme.colorScheme.outline))
                MdText(rich(b.text), body.copy(fontStyle = FontStyle.Italic), Modifier.padding(start = 10.dp))
            }
            Block.Rule -> HorizontalDivider()
        }
    }
}

@Composable
internal fun CodeBlock(lang: String, code: String) {
    val clipboard = LocalClipboardManager.current
    var copied by remember { mutableStateOf(false) }
    LaunchedEffect(copied) {
        if (copied) {
            delay(1500)
            copied = false
        }
    }
    Surface(color = MaterialTheme.colorScheme.surfaceVariant, shape = RoundedCornerShape(8.dp), modifier = Modifier.fillMaxWidth()) {
        Column {
            Row(Modifier.fillMaxWidth().padding(start = 12.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(lang.ifBlank { "code" }, style = MaterialTheme.typography.labelSmall, modifier = Modifier.weight(1f))
                TextButton(onClick = { clipboard.setText(AnnotatedString(code)); copied = true }) {
                    Text(if (copied) "Copied" else "Copy")
                }
            }
            Box(Modifier.horizontalScroll(rememberScrollState()).padding(start = 12.dp, end = 12.dp, bottom = 12.dp)) {
                Text(code, fontFamily = FontFamily.Monospace, fontSize = 13.sp, softWrap = false)
            }
        }
    }
}
