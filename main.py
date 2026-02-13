import time
import csv
import sys
import json
import re
import os
import pathlib
import urllib.request
import json as _json

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.actions.action_builder import ActionBuilder
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, StaleElementReferenceException

options = Options()
prefs = {"profile.managed_default_content_settings.geolocation": 2}
options.add_experimental_option("prefs", prefs)

driver = webdriver.Chrome(
    service=Service(ChromeDriverManager().install()), options=options
)


def format_phone_number(raw): #format phone number: 123-456-7890
    digits = re.sub(r'\D', '', raw)
    if len(digits) == 10:
        return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"
    else:
        return "N/A"


def hover_and_wait_popup(driver, hover_elem, popup_css_candidates, timeout=6): #GPT Function
    """Hover `hover_elem`, wait up to `timeout` seconds for a visible popup matching any selector in
    `popup_css_candidates`, and return that popup WebElement or None.

    This uses ActionChains to hover and WebDriverWait to wait for a visible popup. Use conservative
    popup selectors tuned to the target site (e.g. ['.leaflet-popup-content', '.wpsl-info']).
    """
    # perform hover
    try:
        ActionChains(driver).move_to_element(hover_elem).perform()
    except Exception:
        # if ActionChains fails, try a JS mouseover as a fallback
        try:
            driver.execute_script("arguments[0].dispatchEvent(new MouseEvent('mouseover', {bubbles:true}));", hover_elem)
        except Exception:
            pass

    wait = WebDriverWait(driver, timeout)
    try:
        popup = wait.until(lambda d: next(
            (e for sel in popup_css_candidates for e in d.find_elements(By.CSS_SELECTOR, sel) if getattr(e, 'is_displayed', lambda: False)()),
            None
        ))
        return popup
    except TimeoutException:
        return None


def extract_fields_from_popup(popup): #GPT Function
    """Extract normalized fields from a popup WebElement and return (name, address, phone, email, url).

    Each field falls back to "N/A" if missing. Phone is normalized with format_phone_number.
    Querying is done relative to the popup to avoid picking unrelated page elements.
    """
    def safe_text(el, selector):
        try:
            node = el.find_element(By.CSS_SELECTOR, selector)
            txt = node.text.strip()
            return txt if txt else "N/A"
        except (NoSuchElementException, StaleElementReferenceException):
            return "N/A"

    name = safe_text(popup, "h1, h2, h3, .title, .wpsl-location-title") #depend on website
    address = safe_text(popup, ".wpsl-location-address, .address, .loc-address")#depend on website

    phone_raw = safe_text(popup, ".phone, .wpsl-location-phone, span.phone")#depend on website
    phone = format_phone_number(phone_raw) if phone_raw != "N/A" else "N/A"

    # extract email from mailto: if present, else plain text
    email = "N/A"
    try:
        mail = popup.find_element(By.CSS_SELECTOR, "a[href^='mailto:']")
        email = mail.get_attribute('href').replace('mailto:', '') or "N/A"
    except NoSuchElementException:
        email = safe_text(popup, ".email, span.email")

    # extract first http link inside popup if present
    url = "N/A"
    try:
        link = popup.find_element(By.CSS_SELECTOR, "a[href^='http'], a.visit-link, a.url")
        url = link.get_attribute('href') or "N/A"
    except NoSuchElementException:
        url = "N/A"

    return name, address, phone, email, url


def scrape_static_page(): #no idea how this work LOL
    website = input("Enter the website (static): ").strip()
    driver.get(website)
    time.sleep(2)

    # activate & click on list-view
    driver.execute_script("window.scrollBy(0, 300);")
    time.sleep(1)
    element = driver.find_element(By.XPATH, "//*[@id='e-n-tab-title-5080136222']")
    element.click()
    time.sleep(1)

    rows = []

    # find all name elements (one per church)
    names = driver.find_elements(By.CLASS_NAME, "elementor-heading-title.elementor-size-default")

    for a in names:
        try:
            if not a.is_displayed():
                continue
        except Exception:
            continue

        name_val = a.text.strip() if a.text else "N/A"
        address_val = "N/A"
        phone_val = "N/A"
        email_val = "N/A"
        vietnamese_mass_val = "N/A"

        # Walk up ancestors from the name element to find a container that holds address/phone/link
        container = None
        node = a
        for _ in range(6):  # limit climb to avoid walking out of scope
            try:
                parent = node.find_element(By.XPATH, "..")
            except Exception:
                break
            try:
                # if this parent contains address/phone items, treat it as the container
                candidate = parent.find_elements(By.CLASS_NAME, "elementor-icon-list-text")
                if candidate:
                    container = parent
                    break
            except Exception:
                pass
            node = parent

        # If a container was found, extract fields from it
        if container is not None:
            try:
                items = container.find_elements(By.CLASS_NAME, "elementor-icon-list-text")
                # elementor-icon-list-text often alternates address / phone; handle defensively
                if len(items) >= 1 and items[0].is_displayed():
                    address_val = items[0].text.strip()
                if len(items) >= 2 and items[1].is_displayed():
                    phone_val = format_phone_number(items[1].text.strip())
            except Exception:
                pass

            try:
                # find a link button inside the container
                btn = container.find_element(By.CSS_SELECTOR, "a.elementor-button.elementor-button-link.elementor-size-sm")
                href = btn.get_attribute("href")
                if href:
                    vietnamese_mass_val = href
            except Exception:
                pass
        else:
            # fallback: look for closest following address/phone elements
            try:
                following_addr = a.find_element(By.XPATH, "following::div[contains(@class,'elementor-icon-list-text')]")
                if following_addr and following_addr.is_displayed():
                    address_val = following_addr.text.strip()
                try:
                    following_phone = a.find_element(By.XPATH, "following::div[contains(@class,'elementor-icon-list-text')][2]")
                    if following_phone and following_phone.is_displayed():
                        phone_val = format_phone_number(following_phone.text.strip())
                except Exception:
                    pass
            except Exception:
                pass

        print("Church: " + name_val)
        print("Address: " + address_val)
        print("Phone: " + phone_val)
        print("Church URL: " + vietnamese_mass_val)
        print("\n")

        rows.append([name_val, address_val, phone_val, email_val, vietnamese_mass_val])

    # persist all rows
    with open("churches_data.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
    print("Scraped data saved to churches_data.json. Run 'python main.py export' to export to CSV.")

    
def scrape_dynamic():
    website = input("Enter the website (dynamic): ").strip()
    driver.get(website)
    time.sleep(3)

    # click on all categories first
    # category_list = driver.find_elements(By.CLASS_NAME, "categoryName") #class name for the drop down menu.
    # for category in category_list:
    #     category.click()
    #     time.sleep(.5)

    # wait for elements to be visible
    # time.sleep(1)

    # check the total amount of churches - might be useless.
    # total = 0
    # found_church = False
    # names = driver.find_elements(By.CLASS_NAME, "name") #class name for the church names.
    # for each in names:
    #     if each.is_displayed():
    #         total += 1
    #         found_church = True
    # if not found_church:
    #     print("Some church are missing.")
    #     driver.quit()
    #     return

    # print("Total churches found: ", total, "\n")


    # get all the names, addresses, phones, emails
    count_name = 0
    count_address = 0
    count_phone = 0
    count_email = 0
    count_vietnamese_mass = 0
    count_website = 0
    address_found = False
    phone_found = False
    email_found = False
    found_vietnamese_mass = False
    url_found = False

    # for i in names:
    #     if i.is_displayed():
    #         church_name = i.text
    #         print("Church: " + church_name)
    #         i.click()
    #         time.sleep(1)
    #         count_name += 1

    #         # look for addresses
    #         addresses = driver.find_elements(By.CLASS_NAME, "address") #class name for the addresses
    #         address_val = "N/A"
    #         for j in addresses:
    #             if j.is_displayed():
    #                 print("Address: " + j.text)
    #                 count_address += 1
    #                 found_address = True
    #                 address_val = j.text
    #         if not found_address:
    #             print("N/A")

    #         # look for phones
    #         phones = driver.find_elements(By.CLASS_NAME, "phone") #class name for the phone numbers.
    #         phone_val = "N/A"
    #         for k in phones:
    #             if k.is_displayed():
    #                 phone_number = format_phone_number(k.text)
    #                 print("Phone: " + phone_number)
    #                 count_phone += 1
    #                 found_phone = True
    #                 phone_val = phone_number
    #         if not found_phone:
    #             print("Phone: N/A")

    #         # look for emails
    #         emails = driver.find_elements(By.CLASS_NAME, "email") #class name for the email addresses.
    #         email_val = "N/A"
    #         for l in emails:
    #             if l.is_displayed():
    #                 print("Email: " + l.text)
    #                 count_email += 1
    #                 found_email = True
    #                 email_val = l.text
    #         if not found_email:
    #             print("Email: N/A")

    #         # check if there's Vietnamese mass, if there isn't, will fetch for URL
    #         vietnamese_mass = driver.find_elements(By.CLASS_NAME, "language.VIETNAMESE") #check if website has Vietnamese class name.
    #         url_fetch = driver.find_elements(By.CLASS_NAME, "urlLink")
    #         vietnamese_mass_val = "N/A"
    #         for m in vietnamese_mass:
    #             if m.is_displayed():
    #                 print("Vietnamese Mass: Yes")
    #                 found_vietnamese_mass = True
    #                 count_vietnamese_mass += 1
    #                 vietnamese_mass_val = "Yes"
    #         if not found_vietnamese_mass:
    #             for n in url_fetch:
    #                 if n.is_displayed():
    #                     found_urlfetch = True
    #                     count_website += 1
    #                     print("Church Link: " + n.get_attribute("href"))
    #                     vietnamese_mass_val = n.get_attribute("href")
    #             if not found_urlfetch:
    #                 print("Church Link: N/A")
    #         print("\n")

                            #scroll down
    element = driver.find_element(By.CLASS_NAME, "mCSB_container")
    ActionChains(driver).move_to_element(element).perform()
    # element.click()
    time.sleep(1)

    rows = []
    hover_block = driver.find_elements(By.CLASS_NAME, "inner_box_parishes")
    for hoverable in hover_block:
        ActionChains(driver).move_to_element(hoverable).perform()
        time.sleep(0.3)

        # reset per-church values & flags
        church_val = "N/A"
        address_val = "N/A"
        phone_val = "N/A"
        email_val = "N/A"
        vietnamese_mass_val = "N/A"
        address_found = phone_found = email_found = url_found = False

        # fetch candidate elements (page-wide selectors) and pick the first visible occurrence for each field
        church_name_elems = driver.find_elements(By.XPATH, "//*[@id='mapContent']/div/div[3]/div[1]/div[2]/div/div[4]/div/div/div/div[1]/div[2]/div/div/span")
        church_address_elems = driver.find_elements(By.CLASS_NAME, "wpsl-location-address")
        church_phone_elems = driver.find_elements(By.XPATH, "//*[@id='mapContent']/div/div[3]/div[1]/div[2]/div/div[4]/div/div/div/div[1]/div[2]/div/div/div[2]/span[1]")
        church_url_elems = driver.find_elements(By.XPATH, "//*[@id='mapContent']/div/div[3]/div[1]/div[2]/div/div[4]/div/div/div/div[1]/div[2]/div/div/div[2]/a")
        church_email_elems = driver.find_elements(By.XPATH, "//*[@id='mapContent']/div/div[3]/div[1]/div[2]/div/div[4]/div/div/div/div[1]/div[2]/div/div/div[2]/span[2]")

        # name
        for e in church_name_elems:
            try:
                if e.is_displayed() and e.text.strip():
                    church_val = e.text.strip()
                    count_name += 1
                    break
            except Exception:
                continue

        # address
        for e in church_address_elems:
            try:
                if e.is_displayed() and e.text.strip():
                    address_val = e.text.strip()
                    address_found = True
                    count_address += 1
                    break
            except Exception:
                continue

        # phone
        for e in church_phone_elems:
            try:
                if e.is_displayed() and e.text.strip():
                    phone_val = format_phone_number(e.text.strip())
                    phone_found = True
                    count_phone += 1
                    break
            except Exception:
                continue

        # email
        for e in church_email_elems:
            try:
                if e.is_displayed() and e.text.strip():
                    email_val = e.text.strip()
                    email_found = True
                    count_email += 1
                    break
            except Exception:
                continue

        # url / Vietnamese mass
        for e in church_url_elems:
            try:
                if e.is_displayed():
                    href = e.get_attribute("href")
                    if href:
                        vietnamese_mass_val = href
                        url_found = True
                        count_website += 1
                        break
            except Exception:
                continue

        # print per-church results (use N/A when not found)
        print("Church: " + (church_val if church_val else "N/A"))
        print("Address: " + (address_val if address_val else "N/A"))
        print("Phone: " + (phone_val if phone_val else "N/A"))
        print("Email: " + (email_val if email_val else "N/A"))
        print("Vietnamese Mass: " + (vietnamese_mass_val if vietnamese_mass_val else "N/A"))
        print("\n")

        # append a single row per hovered item
        rows.append([
            church_val,
            address_val,
            phone_val,
            email_val,
            vietnamese_mass_val
        ])

    print("names found:", count_name)
    print("address found:", count_address)
    print("phone found:", count_phone)
    print("email found:", count_email)
    print("Vietnamese Mass found:", count_vietnamese_mass)
    print("Website found:", count_website)

    driver.quit()

    # Save rows to a file for later export
    # file name: churches_data.json
    with open("churches_data.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
    print("Scraped data saved to churches_data.json. Run 'python main.py export' to export to CSV.")


def export_to_csv(): #export to csv file.
    filename = input("Enter CSV filename (ex: churches): ").strip()
    if not filename:
        filename = "churches.csv"
    try:
        with open("churches_data.json", "r", encoding="utf-8") as f:
            rows = json.load(f)
    except FileNotFoundError:
        print("churches_data.json not found. Please run the scraper first.")
        return
    with open("Diocese/" + filename + ".csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Church", "Address", "Phone", "Email", "Vietnamese Mass"])
        writer.writerows(rows)
    print(f"Data exported to {filename}")


# PDF helper utilities
def download_file(url, dest_path, timeout=30):
    """Download `url` to `dest_path`. Uses urllib (no extra packages required).

    Returns the final path (dest_path) or raises an exception.
    """
    dest = pathlib.Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        # Prefer requests if available because it gives better control, but fall back to urllib
        try:
            import requests
            r = requests.get(url, stream=True, timeout=timeout)
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
        except Exception:
            urllib.request.urlretrieve(url, dest)
    except Exception as e:
        raise
    return str(dest)


def parse_pdf_text(pdf_path):
    """Return extracted text from PDF. Uses pdfplumber if available, otherwise PyPDF2.

    Returns a string containing concatenated page text (empty string on failure).
    """
    p = pathlib.Path(pdf_path)
    if not p.exists():
        return ""

    # Try pdfplumber first (best text and table support)
    try:
        import pdfplumber
        texts = []
        with pdfplumber.open(str(p)) as pdf:
            for page in pdf.pages:
                txt = page.extract_text()
                texts.append(txt or "")
        return "\n\n".join(texts)
    except Exception:
        pass

    # Fallback to PyPDF2 for text extraction
    try:
        from PyPDF2 import PdfReader
        reader = PdfReader(str(p))
        pages = []
        for page in reader.pages:
            try:
                pages.append(page.extract_text() or "")
            except Exception:
                pages.append("")
        return "\n\n".join(pages)
    except Exception:
        return ""


def extract_tables_from_pdf(pdf_path):
    """Try to extract tables as lists-of-rows per page. Uses pdfplumber if available.

    Returns a dict: {page_index: [table1, table2, ...]} where table is list of rows (cells).
    If table extraction not available or fails, returns {}.
    """
    p = pathlib.Path(pdf_path)
    if not p.exists():
        return {}

    try:
        import pdfplumber
        out = {}
        with pdfplumber.open(str(p)) as pdf:
            for i, page in enumerate(pdf.pages, start=1):
                try:
                    tables = page.extract_tables()
                    # normalize None to empty string in cells
                    norm_tables = []
                    for t in tables:
                        norm_tables.append([[cell or "" for cell in row] for row in t])
                    if norm_tables:
                        out[i] = norm_tables
                except Exception:
                    continue
        return out
    except Exception:
        # Could try camelot/tabula here but they require extra system deps; skip
        return {}


def fetch_and_parse_pdf_from_url(url, downloads_dir="downloads", filename=None):
    """High-level helper: download a PDF URL, extract text and tables, save outputs.

    Outputs written to downloads_dir/<filename>.pdf, .txt and _tables.json
    Returns a dict with keys: pdf_path, text_path, tables_path, text (string), tables (dict)
    """
    downloads = pathlib.Path(downloads_dir)
    downloads.mkdir(parents=True, exist_ok=True)

    if not filename:
        # derive from URL
        filename = pathlib.Path(urllib.request.urlparse(url).path).name or "downloaded.pdf"
    if not filename.lower().endswith('.pdf'):
        filename = filename + '.pdf'

    pdf_path = downloads / filename
    pdf_path = pathlib.Path(download_file(url, pdf_path))

    text = parse_pdf_text(pdf_path)
    tables = extract_tables_from_pdf(pdf_path)

    text_path = pdf_path.with_suffix('.txt')
    with open(text_path, 'w', encoding='utf-8') as f:
        f.write(text)

    tables_path = pdf_path.with_name(pdf_path.stem + '_tables.json')
    with open(tables_path, 'w', encoding='utf-8') as f:
        _json.dump(tables, f, ensure_ascii=False, indent=2)

    return {
        'pdf_path': str(pdf_path),
        'text_path': str(text_path),
        'tables_path': str(tables_path),
        'text': text,
        'tables': tables,
    }

# Notes: for reliable table extraction install pdfplumber (pip install pdfplumber).
# Tabular extraction via camelot/tabula is optional but requires system deps (Java for tabula, Ghostscript for camelot).


if __name__ == "__main__": #separate the scrape and export funtion.
    if len(sys.argv) > 1 and sys.argv[1] == "export":
        export_to_csv()
    else:
        scrape_dynamic()