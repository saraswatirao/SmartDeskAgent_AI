"""SmartDesk's stylesheet (ticket 35), matching the approved NovaTech design.

The CSS lives in `smartdesk.css` beside this module. Maintainability rules:
- colours, corners and borders for Streamlit's own widgets come from `.streamlit/config.toml`;
- this CSS styles only our own `sd-*` classes (from `ui.components`) and the classes Streamlit
  gives keyed containers (`st.container(key="sd-…")` gets the class `st-key-sd-…`, a public
  feature), never internal test IDs or generated class names;
- the palette lives in custom properties below, so a colour changes in one place;
- every text colour meets WCAG AA contrast on its background, touch targets are 44 px, and
  layouts wrap at narrow widths.
"""

from pathlib import Path

CSS = (Path(__file__).with_name("smartdesk.css")).read_text(encoding="utf-8")
