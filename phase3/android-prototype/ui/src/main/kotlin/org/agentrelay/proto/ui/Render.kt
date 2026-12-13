package org.agentrelay.proto.ui

import androidx.compose.runtime.Composable
import androidx.compose.ui.ImageComposeScene
import androidx.compose.ui.unit.Density
import org.agentrelay.proto.ComposerState
import org.agentrelay.proto.Mode
import org.agentrelay.proto.Selections
import org.jetbrains.skia.EncodedImageFormat
import java.io.File

private fun render(dir: File, name: String, height: Int = 1480, content: @Composable () -> Unit) {
    val scene = ImageComposeScene(width = 720, height = height, density = Density(2f)) { content() }
    scene.render()
    val image = scene.render()
    File(dir, "$name.png").writeBytes(image.encodeToData(EncodedImageFormat.PNG)!!.bytes)
    scene.close()
}

fun main(args: Array<String>) {
    val dir = File(args[0]).apply { mkdirs() }
    val direct = ComposerState(Mode.DIRECT, "proj-demo", Selections(connectionId = "conn-codex", model = "model-standard"))
    render(dir, "01-chat-direct") { ChatScreen(direct, advancedOpen = true) }
    render(dir, "02-chat-direct-unavailable-model") {
        ChatScreen(direct.copy(sel = direct.sel.copy(model = "model-retired")), advancedOpen = false)
    }
    render(dir, "03-chat-automatic") { ChatScreen(ComposerState(Mode.AUTOMATIC, "proj-demo", Selections(profileId = "pr-lead")), false) }
    render(dir, "04-chat-existing-cross-project") {
        ChatScreen(ComposerState(Mode.EXISTING, "proj-demo", Selections(conversationId = "cv-4")), false)
    }
    render(dir, "05-plan-approval", 2000) { PlanScreen() }
    render(dir, "06-connections", 1700) { ConnectionsScreen() }
    render(dir, "07-agent-profiles", 1700) { ProfilesScreen() }
    render(dir, "08-cloud-conversations", 1800) { ConversationsScreen() }
    render(dir, "09-navigation") { NavigationScreen() }
}
