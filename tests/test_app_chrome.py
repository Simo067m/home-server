"""The shared layout (templates/app_base.html) is used by every mini-app."""
import pytest


@pytest.mark.parametrize(
    "url, active_href",
    [
        ("/finance/investments/", "/finance/investments/"),
        ("/finance/investments/manage", "/finance/investments/manage"),
        ("/finance/memberships/", "/finance/memberships/"),
    ],
)
def test_each_app_page_marks_its_own_tab_active(client, url, active_href):
    response = client.get(url)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert f'href="{active_href}" class="active"' in html
    assert html.count('class="active"') == 1
    assert 'class="nav-back"' in html
