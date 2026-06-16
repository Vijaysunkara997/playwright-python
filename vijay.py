from playwright.sync_api import Page,expect
def test_verifiability(page:Page):
    page.goto("https://testautomationpractice.blogspot.com/")
    myurl=page.url
    print("my url:"+ myurl)
    expect(page).to_have_url("https://testautomationpractice.blogspot.com/")

def test_verifytitle(page:Page):
    page.goto("https://testautomationpractice.blogspot.com/")
    mytitle=page.title
    page.wait_for_timeout(5000)
    print("mytitle:", mytitle)
    expect(page).to_have_title("Automation Testing Practice")

def test_Element(page: Page):
    page.goto("https://testautomationpractice.blogspot.com/")

    name = page.get_by_placeholder("Enter Name")


    expect(name).to_be_visible()
    expect(name).to_be_enabled()
    expect(name).to_have_attribute("maxlength", "15")
    max=name.get_attribute("maxlength")
    print("maxlength:", max)
    name.fill("sunkara vijay kumar")
    enterText=name.input_value()
    print("Name:", enterText)
    page.wait_for_timeout(7000)

    page.get_by_placeholder("Enter EMail").fill("Vijaysunkara2704@gmail.com")
    page.get_by_placeholder("Enter Phone").fill("8121362508")
    page.locator("textarea").fill("1-42 e peddamallepalli,yellanur mandal")
    page.mouse.wheel(0, 500)  # Scroll down 500 pixels
    page.wait_for_timeout(1000)

def test_radio(page: Page):
    page.goto("https://testautomationpractice.blogspot.com/")
    page.evaluate("window.scrollBy(200, 500)")
    radio=page.locator("#male")
    expect(radio).to_be_visible()
    expect(radio).to_be_enabled()
    expect(radio).not_to_be_checked()
    radio.check()
    expect(radio).to_be_checked()
    page.wait_for_timeout(2000)

def test_week(page: Page):
    page.goto("https://testautomationpractice.blogspot.com/")
    page.evaluate("window.scrollBy(200, 500)")
    sunday=page.get_by_label("Sunday")
    sunday.check()
    expect(sunday).to_be_checked()
    page.wait_for_timeout(5000)
def test_country(page: Page):
    page.goto("https://testautomationpractice.blogspot.com/")
    page.evaluate("window.scrollBy(200, 500)")
    page.wait_for_timeout(4000)

    v=page.locator("#country")
    v.select_option(label="India")

    page.wait_for_timeout(4000)
