"""Exercise the actual browser against real Blender; inference uses the labeled fixture."""

from pathlib import Path
import shutil
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from integration import Integration


def main():
    Integration.setUpClass()
    errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, executable_path=shutil.which("chromium"), args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1440, "height": 1100}, device_scale_factor=1)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(Integration.url)
            page.wait_for_function("document.querySelector('#ai-status').textContent === 'Connected'")
            page.get_by_role("button", name="Build scene").first.click()
            page.get_by_text("Synthetic scene built. Ask for a finish, lighting or camera change.", exact=True).wait_for(timeout=30000)
            page.locator('#prompt').fill('Make it aluminum and show the front view.')
            page.get_by_title('Send request', exact=True).click()
            page.wait_for_function("!document.querySelector('#render').hidden", timeout=60000)
            page.wait_for_function("document.querySelector('#render').naturalWidth === 128")
            page.get_by_text('Applied the aluminum finish and rendered the front view. Fixture response, not a real AI model.', exact=True).wait_for(timeout=30000)
            page.get_by_role('button', name='Save .blend', exact=True).click()
            page.get_by_text('Scene saved on the laptop. The output path is in the activity feed.', exact=True).wait_for(timeout=30000)
            # Only text nodes render tool/model output; HTML cannot become active markup.
            page.locator('#prompt').fill('HTTP_FAIL <img src=x onerror=alert(1)>')
            page.get_by_title('Send request', exact=True).click()
            page.get_by_text('vLLM rejected the request (HTTP 400)', exact=False).first.wait_for(timeout=30000)
            assert page.locator('#messages img').count() == 0
            page.get_by_role('button', name='New chat', exact=True).click()
            assert page.locator('#messages .message').count() == 1
            page.on('dialog', lambda dialog: dialog.accept())
            page.get_by_role('button', name='Reset scene', exact=True).click()
            page.get_by_text('Synthetic scene built. Ask for a finish, lighting or camera change.', exact=True).wait_for(timeout=30000)
            assert page.locator('#render').is_hidden()
            page.get_by_role('button', name='Render preview ↗', exact=True).click()
            page.wait_for_function("!document.querySelector('#render').hidden", timeout=90000)
            page.get_by_text('Preview rendered in Blender.', exact=True).wait_for(timeout=30000)
            page.screenshot(path=str(Integration.output / 'browser-desktop.png'), full_page=True)
            page.set_viewport_size({'width': 390, 'height': 844})
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            page.screenshot(path=str(Integration.output / 'browser-mobile.png'), full_page=True)
            assert not errors, errors
            browser.close()
        print('PASS: real browser build/chat/render/save/error/reset workflow; responsive layout; no page JavaScript errors.')
    finally:
        Integration.tearDownClass()


if __name__ == '__main__':
    main()
