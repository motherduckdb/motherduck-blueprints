from __future__ import annotations


from md_blueprints.template import Template


def test_template_can_escape_literal_reference_syntax() -> None:
    rendered = Template.render(r"\${var.name} deploys ${var.name}", {"var": {"name": "analytics"}})

    assert rendered == "${var.name} deploys analytics"




def test_dates_inside_nested_values_render_as_text() -> None:
    from datetime import date

    from md_blueprints.template import as_text

    assert as_text(date(2026, 1, 2)) == "2026-01-02"
    assert as_text({"since": date(2026, 1, 2)}) == '{"since": "2026-01-02"}'
