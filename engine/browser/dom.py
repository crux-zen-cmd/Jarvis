"""
Jarvis Browser Automation — DOM & Accessibility Tree Models
Provides structures for representing interactive elements, page observations,
and DOM parsing with selector resolution and visual/OCR fallback metadata.
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Any, Optional
from bs4 import BeautifulSoup


@dataclass
class DOMElement:
    """Represents an interactive or content element in the web page DOM / accessibility tree."""
    tag: str
    text: str = ""
    role: str = ""
    selector: str = ""
    element_id: str = ""
    name: str = ""
    href: str = ""
    element_type: str = ""
    placeholder: str = ""
    aria_label: str = ""
    is_visible: bool = True
    bounds: Optional[tuple[int, int, int, int]] = None  # (x, y, width, height)
    attributes: dict[str, str] = field(default_factory=dict)

    @property
    def display_label(self) -> str:
        """Returns the most representative human-readable label for the element."""
        return (
            self.aria_label
            or self.text.strip()
            or self.placeholder
            or self.name
            or self.element_id
            or self.selector
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "tag": self.tag,
            "text": self.text,
            "role": self.role,
            "selector": self.selector,
            "element_id": self.element_id,
            "name": self.name,
            "href": self.href,
            "type": self.element_type,
            "placeholder": self.placeholder,
            "aria_label": self.aria_label,
            "is_visible": self.is_visible,
        }


@dataclass
class PageObservation:
    """Current state observation of a web page after an action."""
    url: str
    title: str
    text_content: str
    elements: list[DOMElement] = field(default_factory=list)
    interactive_elements: list[DOMElement] = field(default_factory=list)
    screenshot_path: Optional[str] = None
    status_code: int = 200

    def find_by_text(self, text: str, exact: bool = False) -> Optional[DOMElement]:
        """Finds the first interactive element matching the given text or label."""
        clean_target = text.lower().strip()
        # Check interactive elements first
        for el in self.interactive_elements:
            candidate = el.display_label.lower().strip()
            if exact and candidate == clean_target:
                return el
            elif not exact and (clean_target in candidate or candidate in clean_target):
                return el

        # Check all elements
        for el in self.elements:
            candidate = el.display_label.lower().strip()
            if exact and candidate == clean_target:
                return el
            elif not exact and (clean_target in candidate or candidate in clean_target):
                return el

        return None

    def find_by_role_or_tag(self, role_or_tag: str) -> list[DOMElement]:
        """Returns all elements matching a specific role or tag (e.g. 'button', 'searchbox', 'input')."""
        target = role_or_tag.lower().strip()
        results: list[DOMElement] = []
        for el in self.interactive_elements:
            if el.role.lower() == target or el.tag.lower() == target:
                results.append(el)
        return results

    def find_by_selector(self, selector: str) -> Optional[DOMElement]:
        """Finds an element matching an ID or CSS selector."""
        clean_sel = selector.strip()
        for el in self.interactive_elements:
            if el.selector == clean_sel or el.element_id == clean_sel.lstrip("#"):
                return el
        for el in self.elements:
            if el.selector == clean_sel or el.element_id == clean_sel.lstrip("#"):
                return el
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "text_preview": self.text_content[:300] + "..." if len(self.text_content) > 300 else self.text_content,
            "element_count": len(self.elements),
            "interactive_count": len(self.interactive_elements),
            "status_code": self.status_code,
        }


class DOMParser:
    """Parses raw HTML into structured PageObservation and interactive DOMElements."""

    @classmethod
    def parse_html(cls, html: str, url: str = "about:blank") -> PageObservation:
        soup = BeautifulSoup(html, "html.parser")

        # Page title
        title_tag = soup.find("title")
        title = title_tag.get_text(strip=True) if title_tag else "Untitled Page"

        # Clean text content
        for script_or_style in soup(["script", "style", "noscript"]):
            script_or_style.decompose()
        text_content = soup.get_text(separator=" ", strip=True)

        all_elements: list[DOMElement] = []
        interactive: list[DOMElement] = []

        # Find inputs, textareas, selects
        for tag in soup.find_all(["input", "textarea", "select"]):
            el_type = tag.get("type", "text").lower() if tag.name == "input" else tag.name
            el_id = tag.get("id", "")
            el_name = tag.get("name", "")
            placeholder = tag.get("placeholder", "")
            aria_label = tag.get("aria-label", "") or tag.get("title", "")
            val = tag.get("value", "")

            # Role determination
            role = "textbox"
            if el_type in ["submit", "button", "reset"]:
                role = "button"
            elif el_type in ["checkbox"]:
                role = "checkbox"
            elif el_type in ["radio"]:
                role = "radio"
            elif "search" in (el_name + el_id + placeholder + aria_label).lower():
                role = "searchbox"

            # Construct clean selector
            selector = ""
            if el_id:
                selector = f"#{el_id}"
            elif el_name:
                selector = f"{tag.name}[name='{el_name}']"
            elif placeholder:
                selector = f"{tag.name}[placeholder='{placeholder}']"
            else:
                selector = tag.name

            dom_el = DOMElement(
                tag=tag.name,
                text=val,
                role=role,
                selector=selector,
                element_id=el_id,
                name=el_name,
                element_type=el_type,
                placeholder=placeholder,
                aria_label=aria_label,
            )
            all_elements.append(dom_el)
            interactive.append(dom_el)

        # Find buttons
        for btn in soup.find_all("button"):
            btn_id = btn.get("id", "")
            btn_text = btn.get_text(strip=True)
            aria_label = btn.get("aria-label", "")
            selector = f"#{btn_id}" if btn_id else f"button:contains('{btn_text}')" if btn_text else "button"

            dom_el = DOMElement(
                tag="button",
                text=btn_text,
                role="button",
                selector=selector,
                element_id=btn_id,
                aria_label=aria_label,
            )
            all_elements.append(dom_el)
            interactive.append(dom_el)

        # Find links
        for a in soup.find_all("a", href=True):
            a_id = a.get("id", "")
            a_text = a.get_text(strip=True)
            href = a.get("href", "")
            aria_label = a.get("aria-label", "")
            selector = f"#{a_id}" if a_id else f"a[href='{href}']"

            dom_el = DOMElement(
                tag="a",
                text=a_text,
                role="link",
                selector=selector,
                element_id=a_id,
                href=href,
                aria_label=aria_label,
            )
            all_elements.append(dom_el)
            if a_text or href:
                interactive.append(dom_el)

        return PageObservation(
            url=url,
            title=title,
            text_content=text_content,
            elements=all_elements,
            interactive_elements=interactive,
        )
