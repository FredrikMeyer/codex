"""Exercise the installed worker and UI locally without contacting a push provider."""

from playwright.sync_api import Page, expect

from tests.test_frontend_e2e import frontend_url as server_fixture

frontend_url = server_fixture


def test_offline_reminder_opens_original_date_once(page: Page, frontend_url):
    page.goto(frontend_url)
    page.evaluate("navigator.serviceWorker.ready.then(() => true)")
    page.context.set_offline(True)
    page.goto(frontend_url + "/?tab=work&date=2026-05-15")
    expect(page.locator("#work-dialog-title")).to_have_text("2026-05-15")
    page.fill("#work-hours-input", "3")
    page.click("#work-save")
    page.reload()
    expect(page.locator("#work-dialog")).not_to_be_visible()
    page.goto(frontend_url + "/?tab=work&date=2026-02-30")
    expect(page.locator("#work-dialog")).not_to_be_visible()
    page.goto(frontend_url + "/?tab=work&date=2026-05-15")
    expect(page.locator("#work-hours-input")).to_have_value("3")
    expect(page.locator("#work-note")).to_have_text("Hours already logged.")


def test_review_preserves_an_edit_and_handles_two_months(page: Page, frontend_url):
    page.goto(frontend_url + "/?tab=work&date=2026-07-03")
    page.fill("#work-hours-input", "5.5")
    page.evaluate("""navigator.serviceWorker.dispatchEvent(new MessageEvent('message', {
      data: {type:'notification', search:'?tab=work&review=week&date=2026-07-03'}
    }))""")
    expect(page.locator("#work-hours-input")).to_have_value("5.5")
    page.click("#work-save")
    expect(page.locator("#work-review button")).to_have_count(4)
    page.locator("#work-review button").first.click()
    expect(page.locator("#work-dialog-title")).to_have_text("2026-06-29")
    page.click("#work-vacation")
    expect(page.locator("#work-review button")).to_have_count(3)
    expect(page.locator("#work-month-label")).to_have_text("June 2026")


def sign_in(page):
    page.add_init_script("""localStorage.setItem('asthma-auth-token','demo');
      window.backendUrl=location.origin;""")
    page.route("**/code", lambda r: r.fulfill(json={"code": "ABCDEF"}))
    page.route("**/status", lambda r: r.fulfill(json={"ok": True, "problems": []}))


def test_late_reminder_checks_other_device_and_preserves_offline_edit(
    page: Page, frontend_url
):
    sign_in(page)
    event = {
        "id": "remote",
        "date": "2026-05-15",
        "timestamp": "2026-05-15T11:00:00Z",
        "kind": "worked",
        "hours": 6,
    }
    page.route("**/work-events", lambda r: r.fulfill(json={"events": [event]}))
    page.route("**/work-events/batch", lambda r: r.abort())
    page.goto(frontend_url + "/?tab=work&date=2026-05-15")
    expect(page.locator("#work-hours-input")).to_have_value("6")
    page.click("#work-cancel")
    page.evaluate("""localStorage.setItem('work-entries',JSON.stringify([{
        id:'local',date:'2026-05-15',timestamp:'2026-05-15T10:00:00Z',kind:'worked',hours:2
    }]))""")
    page.goto(frontend_url + "/?tab=work&date=2026-05-15")
    expect(page.locator("#work-hours-input")).to_have_value("2")
    expect(page.locator("#work-note")).to_contain_text("Waiting to sync")


def test_enable_save_test_and_disconnect(page: Page, frontend_url):
    sign_in(page)
    page.set_viewport_size({"width": 360, "height": 780})
    page.add_init_script("""let permission = 'default';
      window.prompts=0;
      Object.defineProperty(Notification,'permission',{get:()=>permission});
      Notification.requestPermission=async()=>{window.prompts++;return permission='granted'};
      const subscription = {
        endpoint:'https://web.push.apple.com/sample',
        toJSON(){return {endpoint:this.endpoint,keys:{auth:'sample',p256dh:'sample'}}},
        async unsubscribe(){window.stopped=true;return true}
      };
      PushManager.prototype.getSubscription=async()=>permission==='granted' && window.active ? subscription : null;
      PushManager.prototype.subscribe=async options=>{
        if(!options.userVisibleOnly || !options.applicationServerKey) throw Error('Missing options');
        window.active=true;return subscription
      };""")
    page.route("**/push/config", lambda r: r.fulfill(json={"publicKey": "sample"}))
    calls = []

    def device(route):
        calls.append(route.request.method)
        if route.request.method == "DELETE":
            route.fulfill(json={"enabled": False})
        else:
            data = route.request.post_data_json
            assert data["preferences"]["work"] == "friday"
            assert data["preferences"]["zone"] == "Europe/Oslo"
            route.fulfill(
                json={
                    "enabled": True,
                    "preferences": data["preferences"],
                    "nextCheck": "2026-05-15T14:30:00Z",
                }
            )

    page.route("**/push/devices/*", device)
    page.route("**/push/devices/*/test", lambda r: r.fulfill(json={"sent": True}))
    page.goto(frontend_url)
    page.click("#notifications > summary")
    expect(page.locator("#push-work")).to_have_value("off")
    assert page.evaluate("window.prompts") == 0
    page.select_option("#push-work", "friday")
    page.click("#push-save")
    expect(page.locator("#push-status")).to_contain_text("Next check")
    assert page.evaluate("window.prompts") == 1
    for width in [320, 360, 390]:
        page.set_viewport_size({"width": width, "height": 780})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.check("#push-month")
    page.click("#push-save")
    page.click("#push-test")
    expect(page.locator("#push-status")).to_contain_text("Test sent")
    page.click("#sync-card > summary")
    page.locator(".sync-extras-buttons").evaluate("el=>el.closest('details').open=true")
    page.on("dialog", lambda d: d.accept())
    page.click("#disconnect-sync")
    page.wait_for_function("window.stopped")
    assert calls == ["POST", "POST", "DELETE"]
    expect(page.locator("#push-state")).to_contain_text("Off")


def test_permission_denied_does_not_block_logging(page: Page, frontend_url):
    sign_in(page)
    page.add_init_script(
        "Object.defineProperty(Notification,'permission',{get:()=> 'denied'})"
    )
    page.goto(frontend_url)
    page.click("#notifications > summary")
    expect(page.locator("#push-status")).to_contain_text("blocked")
    page.click("#increment")
    expect(page.locator("#count")).to_have_text("1")


def test_revoked_permission_removes_stale_registration(page: Page, frontend_url):
    sign_in(page)
    page.add_init_script("""
      localStorage.setItem('push-device-id', 'old');
      Object.defineProperty(Notification,'permission',{get:()=> 'denied'});
      PushManager.prototype.getSubscription=async()=>null;
    """)
    page.route(
        "**/push/devices/old", lambda route: route.fulfill(json={"enabled": False})
    )
    with page.expect_request("**/push/devices/old") as removal:
        page.goto(frontend_url)
    assert removal.value.method == "DELETE"
    expect(page.locator("#push-state")).to_contain_text("Off")
    assert page.evaluate("localStorage.getItem('push-device-id')") is None


def test_stalled_local_upload_warning_clears_after_retry(page: Page, frontend_url):
    sign_in(page)
    page.add_init_script("""
      localStorage.setItem('sync-waiting-since',String(Date.now()-90000000));
      localStorage.setItem('work-entries',JSON.stringify([{
        id:'local',date:'2026-05-15',timestamp:'2026-05-15T10:00:00Z',kind:'worked',hours:2
      }]));
    """)
    page.route("**/work-events/batch", lambda r: r.abort())
    page.goto(frontend_url)
    expect(page.locator("#sync-stalled")).to_be_visible()
    page.route("**/work-events/batch", lambda r: r.fulfill(json={"saved": 1}))
    page.evaluate("window.dispatchEvent(new Event('online'))")
    expect(page.locator("#sync-stalled")).not_to_be_visible()


def test_friday_review_shows_flexitime_only_when_complete(page: Page, frontend_url):
    page.goto(frontend_url + "/?tab=work&review=week&date=2026-05-15")
    dates = page.locator("#work-review button")
    expect(dates).to_have_count(4)
    expect(page.locator("#work-review")).not_to_contain_text("Balance")
    for hours in ["8", "7.5", "7.5", "7.5"]:
        dates.first.click()
        page.fill("#work-hours-input", hours)
        page.click("#work-save")
    expect(page.locator("#work-review")).to_contain_text(
        "Week complete · Balance +0.5 h"
    )
