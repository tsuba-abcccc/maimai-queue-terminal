package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Test

class ServerVersionsTest {
    @Test
    fun readsTheServerVersionAndThePublishedTerminal() {
        val raw = """
            {"format": 1, "components": [
              {"key": "terminal", "current": {"version": "1.0.1", "build": 75},
               "published": {"version": "1.0.2", "build": 76}},
              {"key": "server", "current": {"version": "1.0.2"}, "published": null},
              {"key": "website", "current": {"version": "1.0.2"}},
              {"key": "bot", "available": false, "current": null}
            ]}
        """.trimIndent()

        assertEquals(ServerVersions("1.0.2", "1.0.2（构建 76）"), parseServerVersions(raw))
    }

    @Test
    fun leavesOutWhatIsMissingOrMalformed() {
        val raw = """
            {"components": [
              {"key": "terminal", "published": {"version": "1.0.2"}},
              {"key": "server", "current": {"version": "<b>1</b>"}}
            ]}
        """.trimIndent()

        assertEquals(ServerVersions(null, "1.0.2"), parseServerVersions(raw))
    }
}
