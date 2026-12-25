package com.inventoryiq.counter

import java.io.File
import javax.xml.parsers.DocumentBuilderFactory
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element

class TranslationsTest {
    private val placeholder = Regex("""%\d*\$?[sd]""")
    private val resources = File("src/main/res")

    /** Resource name to every text it holds. Plurals have several. */
    private fun texts(folder: String): Map<String, List<String>> {
        val root = DocumentBuilderFactory.newInstance().newDocumentBuilder()
            .parse(File(resources, "$folder/strings.xml")).documentElement
        return (0 until root.childNodes.length).map(root.childNodes::item).filterIsInstance<Element>()
            .filter { it.getAttribute("translatable") != "false" }
            .associate { element ->
                val items = element.getElementsByTagName("item")
                val values = (0 until items.length).map { items.item(it).textContent }
                "${element.tagName}/${element.getAttribute("name")}" to values.ifEmpty { listOf(element.textContent) }
            }
    }

    @Test fun `Spanish has the same texts and placeholders as English`() {
        val english = texts("values")
        val spanish = texts("values-es")
        assertEquals(english.keys, spanish.keys)
        english.forEach { (name, values) ->
            val expected = values.map { text -> placeholder.findAll(text).map { it.value }.toSet() }.toSet()
            val actual = spanish.getValue(name).map { text -> placeholder.findAll(text).map { it.value }.toSet() }.toSet()
            assertEquals(name, expected, actual)
            assertTrue(name, spanish.getValue(name).none { it.isBlank() })
        }
    }

    @Test fun `screens do not contain hardcoded text`() {
        val literal = Regex("""Text\(\s*"([^"$]*[A-Za-z][^"$]*)"""")
        val found = File("src/main/java").walk().filter { it.extension == "kt" }
            .flatMap { file -> literal.findAll(file.readText()).map { "${file.name}: ${it.groupValues[1]}" } }
        assertEquals(emptyList<String>(), found.toList())
    }
}
