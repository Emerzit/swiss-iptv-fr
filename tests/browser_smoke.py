"""End-to-end UI checks against a disposable offline catalogue (CI only)."""

import subprocess
import threading

from playwright.sync_api import expect, sync_playwright

from test_workbench import ApplicationFixture, AppServer, catalogue_db, export_playlists
from swiss_iptv.verify import ffmpeg_path


def exercise(page, base):
    errors, changes = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('request', lambda req: changes.append(req.url) if req.method == 'POST' else None)
    clip = subprocess.check_output(
        [
            ffmpeg_path(),
            '-loglevel',
            'error',
            '-f',
            'lavfi',
            '-i',
            'color=s=320x180:r=20',
            '-t',
            '5',
            '-c:v',
            'libvpx',
            '-f',
            'webm',
            'pipe:1',
        ]
    )
    page.route('**/api/preview?*', lambda route: route.fulfill(content_type='video/webm', body=clip))
    page.goto(base)
    dialog = page.locator('#dialog')

    def click(action):
        page.locator(f'[data-action="{action}"]').first.click()

    def cancel():
        dialog.get_by_role('button', name='Annuler', exact=True).click()
        expect(dialog).not_to_be_visible()

    def playing():
        expect(page.locator('#video-status')).to_contain_text('Lecture du flux')

    page.locator('[data-nav="schedules"]').click()
    for action in ('new-schedule', 'edit-schedule'):
        click(action)
        page.locator('#schedule-name').fill('Ne pas enregistrer')
        cancel()
    page.goto(base + '#sources')
    click('add-source')
    page.locator('#source-url').fill('https://example.org/new.m3u')
    page.locator('#source-file').fill('new.m3u')
    cancel()
    click('import')
    page.locator('#import-origin').fill('https://example.org/test.m3u')
    page.locator('#import-text').fill('#EXTM3U\n#EXTINF:-1,A\nhttps://example.org/a.m3u8')
    cancel()
    assert not changes, changes

    page.locator('[data-nav="dashboard"]').click()
    click('preview-picker')
    dialog.locator('[data-action="preview"]').first.click()
    playing()
    page.keyboard.press('Escape')
    page.locator('[data-nav="playlist"]').click()
    rows = page.locator('#channel-table [data-action="channel-detail"]')
    expect(rows).to_have_text(['Chaîne A', 'Chaîne B'])
    rows.first.click()
    dialog.locator('[data-action="preview"]:enabled').first.click()
    playing()
    page.keyboard.press('Escape')
    click('preview')
    playing()
    old = page.locator('video').get_attribute('src')
    dialog.locator('[data-action="preview"]').click()
    expect(page.locator('video')).not_to_have_attribute('src', old)
    playing()
    page.keyboard.press('Escape')
    position = page.get_by_label('Position de Chaîne A')
    position.fill('2')
    position.press('Enter')
    expect(rows).to_have_text(['Chaîne B', 'Chaîne A'])
    click('undo-order')
    expect(rows).to_have_text(['Chaîne A', 'Chaîne B'])
    page.locator('#channel-search').fill('Chaîne B')
    expect(rows).to_have_text(['Chaîne B'])
    expect(page.locator('.position').first).to_be_disabled()
    page.locator('#channel-search').clear()
    expect(rows).to_have_count(2)
    for width in (320, 390, 768, 1366):
        page.set_viewport_size({'width': width, 'height': 844})
        assert page.locator('#channel-table').evaluate('el => el.scrollWidth <= el.clientWidth'), width
        if width == 390:
            page.locator('#menu-button').click()
            page.keyboard.press('Escape')
            expect(page.locator('#menu-button')).to_be_focused()
    # A targeted failure must be visible. Never enqueue an actual publication.
    page.route(
        '**/api/jobs', lambda route: route.fulfill(status=409, json={'error': 'Envoi suspendu pour ce test'})
    )
    click('run-publish')
    expect(page.locator('#toast')).to_contain_text('Envoi suspendu')
    toggle = page.locator('.channel-enable[data-id="A.ch"]')
    toggle.press('Space')
    expect(page.locator('#channel-table [data-name="Chaîne A"]')).to_be_disabled()
    page.locator('[data-action="filter-status"][data-value="hidden"]').click()
    expect(rows).to_have_text(['Chaîne A'])
    toggle.press('Space')
    expect(rows).to_have_count(0)
    page.locator('[data-action="filter-status"][data-value=""]').click()
    expect(rows).to_have_count(2)
    expect(toggle).to_be_checked()
    assert not errors, errors


def main():
    fixture = ApplicationFixture()
    fixture.setUp()
    try:
        with catalogue_db(fixture.root) as db:
            export_playlists(db, fixture.cfg, fixture.root / 'output/public')
        with AppServer(fixture.root, 0) as server, sync_playwright() as playwright:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = playwright.chromium.launch()
            try:
                exercise(browser.new_page(), f'http://127.0.0.1:{server.server_port}/')
            finally:
                browser.close()
                server.shutdown()
                thread.join()
    finally:
        fixture.tearDown()


if __name__ == '__main__':
    main()
